"""
DCL destination API implementation (US Warehouse).

Routes orders with US-prefixed SKUs to DCL for fulfillment.
Uses the DCL Batch Order Submit API to create orders.

Documentation references:
- Batch Order Submit: https://api.dclcorp.com/Help/Api/POST-api-v1-batches
- DCL API Root: https://api.dclcorp.com/

Endpoint: POST {DCL_API_URL}/batches
Authentication: Basic auth via Authorization header.

NOTE: The DCL API accepts batch submissions of up to 1000 orders.
Currently we submit one order at a time for simplicity. In production,
orders could be aggregated into batches to reduce the number of API
calls and avoid rate limiting.

Example request (from DCL docs):
  POST https://api.dclcorp.com/api/v1/batches
  {
    "allow_partial": true,
    "orders": [{
      "order_number": "TESTAPI001",
      "ordered_date": "2015-01-07",
      "shipping_carrier": "FEDEX",
      "shipping_service": "GROUND",
      "shipping_address": {
        "company": "DCL Corp",
        "attention": "Walter P.",
        "address1": "48641 Milmont drive",
        "city": "Fremont",
        "state_province": "CA",
        "postal_code": "94538",
        "country_code": "US"
      },
      "lines": [{"line_number": 1, "item_number": "SKU-001", "description": "Product", "quantity": 1}]
    }]
  }

Example response (from DCL docs):
  {
    "error_code": 0,
    "error_message": "",
    "order_statuses": [
      {"error_code": 0, "error_message": "", "order_number": "TESTAPI001"}
    ]
  }
"""

import logging
import re

import requests

from api.destination_api import DestinationApi
from config import DclConfig
from models.order import Order

logger = logging.getLogger(__name__)

# Regex pattern to match US-prefixed SKUs.
# This drives the routing logic: any SKU matching this pattern will be
# sent to DCL for fulfillment.
US_SKU_PATTERN = re.compile(r"^US-", re.IGNORECASE)


class Dcl(DestinationApi):
    """
    DCL API client for US warehouse fulfillment.

    Implements the DestinationApi interface to create orders in DCL
    via their Batch Order Submit endpoint.
    Routes orders containing SKUs that begin with 'US-'.
    """

    def __init__(self, config: DclConfig):
        self._config = config
        self._batches_url = f"{config.api_url}/batches"

    def _apply_auth(self, headers: dict) -> dict:
        """
        Apply DCL authentication headers.

        Parses the full header string from the DCL_AUTH_HEADER env var
        (e.g. "Authorization: Basic <token>") and adds it to the request.
        """
        header_name, header_value = self._config.auth_header.split(": ", 1)
        headers[header_name] = header_value
        return headers

    def can_process_skus(self, order: Order) -> list[str]:
        """
        Return SKUs from the order that match the US- prefix pattern.

        Args:
            order: The order to evaluate.

        Returns:
            List of SKU strings that start with 'US-'.
        """
        return [product.sku for product in order.products if US_SKU_PATTERN.match(product.sku)]

    def create_order(self, order: Order) -> dict:
        """
        Create an order in DCL using the Batch Order Submit API.

        Maps the internal Order model to the DCL batch payload format.
        Wraps the single order in the batch structure as required by the API.
        Reference: https://api.dclcorp.com/Help/Api/POST-api-v1-batches

        NOTE: We submit one order per batch for simplicity. In production,
        we could aggregate multiple orders into a single batch call (up to
        1000 per batch as per DCL docs) to reduce API calls and prevent
        rate limiting.

        Args:
            order: The order to create, containing only US-prefixed products.

        Returns:
            The DCL API response as a dict.

        Raises:
            requests.exceptions.RequestException: On HTTP/network errors.
            ValueError: If DCL returns an error for the order.
        """
        headers = self._apply_auth({"Content-Type": "application/json"})

        # Map internal Order model to DCL's expected batch payload structure.
        # Reference: https://api.dclcorp.com/Help/Api/POST-api-v1-batches
        dcl_order = {
            "order_number": order.order_number,
            "ordered_date": order.created_at.strftime("%Y-%m-%d"),
            "shipping_carrier": "FEDEX",
            "shipping_service": "GROUND",
            "shipping_address": {
                "company": order.shipping_address.company or "",
                "attention": order.customer_name,
                "address1": order.shipping_address.address1,
                "city": order.shipping_address.city,
                "state_province": order.shipping_address.state,
                "postal_code": order.shipping_address.zip_code,
                "country_code": order.shipping_address.country,
            },
            "lines": [
                {
                    "line_number": idx + 1,
                    "item_number": product.sku,
                    "description": product.name,
                    "quantity": product.quantity,
                    "price": product.price,
                }
                for idx, product in enumerate(order.products)
            ],
        }

        payload = {
            "allow_partial": True,
            "orders": [dcl_order],
        }

        logger.info(
            "Creating order in DCL: order_number=%s, products=%d",
            order.order_number,
            len(order.products),
        )
        logger.debug("DCL payload: %s", payload)

        response = requests.post(self._batches_url, json=payload, headers=headers, timeout=30)
        response.raise_for_status()

        result = response.json()

        # Check for order-level errors in the DCL batch response
        order_statuses = result.get("order_statuses", [])
        if order_statuses:
            status = order_statuses[0]
            if status.get("error_code", 0) != 0:
                error_msg = status.get("error_message", "Unknown DCL error")
                raise ValueError(
                    f"DCL rejected order {order.order_number}: {error_msg}"
                )

        logger.info("DCL order created successfully: order_number=%s", order.order_number)
        return result
