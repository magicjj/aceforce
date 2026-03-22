"""
ShipBob destination API implementation (EU Warehouse).

Routes orders with EU-prefixed SKUs to ShipBob for fulfillment.
Uses the ShipBob REST API to create orders.

Documentation references:
- Create Order: https://developer.shipbob.com/api/orders/create-order
- OpenAPI Spec: https://marketplaceapi.shipbob.com/docs/2026-01.json
- Get Channels: https://developer.shipbob.com/api/channels/get-channels

Endpoint: POST {SHIPBOB_API_URL}/order
Authentication: Bearer token via Authorization header + shipbob_channel_id header.

Example request (from ShipBob docs):
  curl -X POST https://api.shipbob.com/2026-01/order
       -H "shipbob_channel_id: <channel_id>"
       -H "Authorization: Bearer <token>"
       -H "Content-Type: application/json"
       -d '{
         "products": [{"name": "Medium Blue T-Shirt", "quantity": 1, "reference_id": "TShirtBlueM"}],
         "recipient": {
           "address": {"address1": "100 Nowhere Blvd", "city": "Gotham City", "country": "US", "state": "NJ", "zip_code": "07093"},
           "name": "John Doe", "email": "john@example.com"
         },
         "reference_id": "unique-order-ref",
         "shipping_method": "Standard",
         "type": "DTC",
         "order_number": "1001",
         "purchase_date": "2019-08-24T14:15:22Z"
       }'
"""

import logging
import re

import requests

from api.destination_api import DestinationApi
from config import ShipBobConfig
from models.order import Order

logger = logging.getLogger(__name__)

# Regex pattern to match EU-prefixed SKUs.
# This drives the routing logic: any SKU matching this pattern will be
# sent to ShipBob for fulfillment.
EU_SKU_PATTERN = re.compile(r"^EU-", re.IGNORECASE)


class ShipBob(DestinationApi):
    """
    ShipBob API client for EU warehouse fulfillment.

    Implements the DestinationApi interface to create orders in ShipBob.
    Routes orders containing SKUs that begin with 'EU-'.
    """

    def __init__(self, config: ShipBobConfig):
        self._config = config
        self._order_url = f"{config.api_url}/order"

    def _apply_auth(self, headers: dict) -> dict:
        """
        Apply ShipBob authentication headers.

        Adds:
        - Authorization header (Bearer token) parsed from the SHIPBOB_AUTH_HEADER env var.
        - shipbob_channel_id header for channel scoping.

        Reference: https://developer.shipbob.com/api/orders/create-order
        """
        # Parse "Authorization: Bearer <token>" format from the env var
        header_name, header_value = self._config.auth_header.split(": ", 1)
        headers[header_name] = header_value
        headers["shipbob_channel_id"] = self._config.channel_id
        return headers

    def can_process_skus(self, order: Order) -> list[str]:
        """
        Return SKUs from the order that match the EU- prefix pattern.

        Args:
            order: The order to evaluate.

        Returns:
            List of SKU strings that start with 'EU-'.
        """
        return [product.sku for product in order.products if EU_SKU_PATTERN.match(product.sku)]

    def create_order(self, order: Order) -> dict:
        """
        Create an order in ShipBob.

        Maps the internal Order model to the ShipBob Create Order payload format.
        Reference: https://developer.shipbob.com/api/orders/create-order

        Args:
            order: The order to create, containing only EU-prefixed products.

        Returns:
            The ShipBob API response as a dict.

        Raises:
            requests.exceptions.RequestException: On HTTP/network errors.
        """
        headers = self._apply_auth({"Content-Type": "application/json"})

        # Map internal Order model to ShipBob's expected payload structure.
        # Reference: https://developer.shipbob.com/api/orders/create-order
        payload = {
            "products": [
                {
                    "name": product.name,
                    "quantity": product.quantity,
                    "reference_id": product.sku,
                }
                for product in order.products
            ],
            "recipient": {
                "address": {
                    "address1": order.shipping_address.address1,
                    "address2": order.shipping_address.address2 or "",
                    "city": order.shipping_address.city,
                    "company_name": order.shipping_address.company or "",
                    "country": order.shipping_address.country,
                    "state": order.shipping_address.state,
                    "zip_code": order.shipping_address.zip_code,
                },
                "name": order.customer_name,
                "email": order.customer_email or "",
                "phone_number": order.customer_phone or "",
            },
            "reference_id": order.id,
            "shipping_method": order.shipping_method or "Standard",
            "type": "DTC",
            "financials": {
                "total_price": order.total_price,
            },
            "order_number": order.order_number,
            "purchase_date": order.created_at.isoformat(),
        }

        logger.info(
            "Creating order in ShipBob: order_number=%s, products=%d",
            order.order_number,
            len(order.products),
        )
        logger.debug("ShipBob payload: %s", payload)

        response = requests.post(self._order_url, json=payload, headers=headers, timeout=30)
        response.raise_for_status()

        result = response.json()
        logger.info("ShipBob order created successfully: order_number=%s", order.order_number)
        return result
