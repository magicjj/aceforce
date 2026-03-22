"""
Product model representing a line item in an order.

This is the internal, source-agnostic representation of a product/line item.
Source APIs (e.g. Shopify) map their response data into this model,
and destination APIs (e.g. ShipBob, DCL) map from this model into their
required payload format.
"""

from pydantic import BaseModel, Field


class Product(BaseModel):
    """A single line item / product within an order."""

    sku: str = Field(description="Stock Keeping Unit identifier (e.g. 'EU-TSHIRT-BLU-M', 'US-HOODIE-RED-L')")
    name: str = Field(description="Human-readable product name")
    quantity: int = Field(ge=1, description="Quantity ordered")
    price: float = Field(default=0.0, ge=0, description="Unit price of the product")
