"""
Shopify Admin GraphQL API source implementation.

Retrieves orders from Shopify using the Admin GraphQL API with:
- ID-based filtering to prevent re-processing orders across CRON runs
- Cursor-based pagination to page through results within a single run

Documentation references:
- Orders query: https://shopify.dev/docs/api/admin-graphql/latest/queries/orders
- Order object:  https://shopify.dev/docs/api/admin-graphql/latest/objects/Order
- GraphQL pagination: https://shopify.dev/docs/api/usage/pagination-graphql
- Authentication: https://shopify.dev/docs/api/admin-graphql#authentication

Query structure based on the official Shopify GraphQL Admin examples:
  curl -X POST https://your-store.myshopify.com/admin/api/2026-01/graphql.json
       -H 'Content-Type: application/json'
       -H 'X-Shopify-Access-Token: {access_token}'
       -d '{ "query": "query { orders(first: 10) { edges { cursor node { id } } pageInfo { hasNextPage endCursor } } }" }'
"""

import logging
from typing import Optional

import requests

from api.source_api import GetOrdersResult, SourceApi
from config import ShopifyConfig
from models.order import Address, Order
from models.product import Product

logger = logging.getLogger(__name__)

# GraphQL query to fetch orders with line item and shipping details.
# Uses the `query` argument with `id:>{last_id}` to filter out already-processed orders.
# Uses `after` cursor for pagination within a single CRON run.
# Reference: https://shopify.dev/docs/api/admin-graphql/latest/queries/orders
ORDERS_QUERY = """
query GetOrders($first: Int!, $query: String, $after: String) {
  orders(first: $first, query: $query, after: $after, sortKey: ID) {
    edges {
      cursor
      node {
        id
        name
        createdAt
        totalPriceSet {
          shopMoney {
            amount
          }
        }
        shippingLine {
          title
        }
        displayAddress {
          address1
          address2
          city
          provinceCode
          zip
          countryCodeV2
          company
        }
        customer {
          displayName
          email
          phone
        }
        lineItems(first: 50) {
          edges {
            node {
              sku
              name
              quantity
              originalUnitPriceSet {
                shopMoney {
                  amount
                }
              }
            }
          }
        }
      }
    }
    pageInfo {
      hasNextPage
      endCursor
    }
  }
}
"""


class ShopifyGraphQlAdmin(SourceApi):
    """
    Shopify Admin GraphQL API client.

    Implements the SourceApi interface to fetch orders from a Shopify store
    using the GraphQL Admin API with cursor-based pagination.

    Authentication:
        Uses the X-Shopify-Access-Token header with a Shopify Admin API access token.
        Reference: https://shopify.dev/docs/api/admin-graphql#authentication
    """

    def __init__(self, config: ShopifyConfig):
        self._config = config
        self._graphql_url = f"{config.api_url}/graphql.json"

    def _apply_auth(self, headers: dict) -> dict:
        """
        Apply Shopify authentication by adding the X-Shopify-Access-Token header.

        Reference: https://shopify.dev/docs/api/admin-graphql#authentication
        """
        headers["X-Shopify-Access-Token"] = self._config.access_token
        return headers

    def get_orders(
        self,
        last_processed_order_id: Optional[str] = None,
        next_page_cursor: Optional[str] = None,
    ) -> GetOrdersResult:
        """
        Fetch a page of orders from Shopify.

        Filtering:
            If last_processed_order_id is provided, the GraphQL query uses
            `query: "id:>{last_processed_order_id}"` to only return orders
            created after the last successfully processed order.

        Pagination:
            If next_page_cursor is provided, it is passed as the `after`
            argument to fetch the next page within the current run.

        First Run Bootstrap:
            If last_processed_order_id is None (first run), fetches the most
            recent orders without an ID filter. The caller (processor) will
            use the highest ID from the results to establish the baseline.

        Args:
            last_processed_order_id: Shopify GID of the last processed order.
            next_page_cursor: Cursor for fetching the next page.

        Returns:
            GetOrdersResult with parsed orders and optional next page cursor.

        Raises:
            requests.exceptions.RequestException: On HTTP/network errors.
            ValueError: If the Shopify API returns GraphQL errors.
        """
        headers = self._apply_auth({"Content-Type": "application/json"})

        # Build the query filter string
        # Reference: https://shopify.dev/docs/api/admin-graphql/latest/queries/orders#arguments-query
        query_filter = None
        if last_processed_order_id:
            # Extract the numeric ID from Shopify's GID format (e.g. "gid://shopify/Order/12345" -> "12345")
            numeric_id = last_processed_order_id.split("/")[-1] if "/" in last_processed_order_id else last_processed_order_id
            query_filter = f"id:>{numeric_id}"

        variables = {
            "first": self._config.order_pagination_limit,
            "query": query_filter,
            "after": next_page_cursor,
        }

        payload = {"query": ORDERS_QUERY, "variables": variables}

        logger.info(
            "Fetching orders from Shopify (filter=%s, cursor=%s, limit=%d)",
            query_filter,
            next_page_cursor,
            self._config.order_pagination_limit,
        )

        response = requests.post(self._graphql_url, json=payload, headers=headers, timeout=30)
        response.raise_for_status()
        data = response.json()

        # Handle GraphQL-level errors (these return HTTP 200 but contain error details)
        if "errors" in data:
            error_messages = [e.get("message", str(e)) for e in data["errors"]]
            raise ValueError(f"Shopify GraphQL errors: {'; '.join(error_messages)}")

        orders_data = data.get("data", {}).get("orders", {})
        edges = orders_data.get("edges", [])
        page_info = orders_data.get("pageInfo", {})

        # Parse orders from GraphQL response into internal Order models
        orders = []
        for edge in edges:
            node = edge["node"]
            order = self._parse_order(node)
            if order:
                orders.append(order)

        # Determine pagination state
        has_next_page = page_info.get("hasNextPage", False)
        end_cursor = page_info.get("endCursor") if has_next_page else None

        logger.info("Retrieved %d orders (has_next_page=%s)", len(orders), has_next_page)

        return GetOrdersResult(orders=orders, next_page_cursor=end_cursor)

    def _parse_order(self, node: dict) -> Optional[Order]:
        """
        Parse a Shopify GraphQL Order node into the internal Order model.

        Maps Shopify-specific field names to our source-agnostic model.
        Reference: https://shopify.dev/docs/api/admin-graphql/latest/objects/Order

        Args:
            node: Raw order node from the GraphQL response.

        Returns:
            Parsed Order model, or None if the order data is invalid.
        """
        try:
            # Parse shipping address
            addr_data = node.get("displayAddress") or {}
            shipping_address = Address(
                address1=addr_data.get("address1", ""),
                address2=addr_data.get("address2"),
                city=addr_data.get("city", ""),
                state=addr_data.get("provinceCode", ""),
                zip_code=addr_data.get("zip", ""),
                country=addr_data.get("countryCodeV2", ""),
                company=addr_data.get("company"),
            )

            # Parse customer info
            customer = node.get("customer") or {}
            customer_name = customer.get("displayName", "Unknown")
            customer_email = customer.get("email")
            customer_phone = customer.get("phone")

            # Parse line items
            products = []
            line_item_edges = node.get("lineItems", {}).get("edges", [])
            for li_edge in line_item_edges:
                li_node = li_edge["node"]
                sku = li_node.get("sku")

                # Skip line items without a SKU — these can't be routed
                if not sku:
                    logger.warning(
                        "Skipping line item '%s' in order %s: no SKU assigned",
                        li_node.get("name", "unknown"),
                        node.get("id"),
                    )
                    continue

                unit_price = float(
                    li_node.get("originalUnitPriceSet", {}).get("shopMoney", {}).get("amount", 0)
                )
                products.append(
                    Product(
                        sku=sku,
                        name=li_node.get("name", ""),
                        quantity=li_node.get("quantity", 1),
                        price=unit_price,
                    )
                )

            # Parse total price
            total_price = float(
                node.get("totalPriceSet", {}).get("shopMoney", {}).get("amount", 0)
            )

            # Parse shipping method
            shipping_line = node.get("shippingLine") or {}
            shipping_method = shipping_line.get("title", "Standard")

            return Order(
                id=node["id"],
                order_number=node.get("name", ""),
                created_at=node["createdAt"],
                customer_name=customer_name,
                customer_email=customer_email,
                customer_phone=customer_phone,
                shipping_address=shipping_address,
                products=products,
                total_price=total_price,
                shipping_method=shipping_method,
            )

        except Exception as e:
            logger.error("Failed to parse Shopify order node %s: %s", node.get("id", "unknown"), e)
            # NOTE: In production, unparseable orders should be pushed to a Dead Letter Queue (DLQ)
            # for manual inspection and reprocessing, rather than silently dropped.
            return None
