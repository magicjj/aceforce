"""
Order model representing a customer order.

This is the internal, source-agnostic representation of an order.
Source APIs (e.g. Shopify) map their response data into this model,
and destination APIs (e.g. ShipBob, DCL) map from this model into their
required payload format.
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field

from models.product import Product


class Address(BaseModel):
    """Shipping or billing address."""

    address1: str = Field(description="Primary street address")
    address2: Optional[str] = Field(default=None, description="Secondary address line (apt, suite, etc.)")
    city: str = Field(description="City name")
    state: str = Field(description="State or province code (e.g. 'NJ', 'CA')")
    zip_code: str = Field(description="Postal / ZIP code")
    country: str = Field(description="Country code (e.g. 'US', 'GB')")
    company: Optional[str] = Field(default=None, description="Company or organization name")


class Order(BaseModel):
    """
    Internal order representation.

    Fields are mapped from the Shopify GraphQL Order object:
    https://shopify.dev/docs/api/admin-graphql/latest/objects/Order
    """

    id: str = Field(description="Unique order identifier (Shopify GID)")
    order_number: str = Field(description="Human-readable order number (e.g. '#1001')")
    created_at: datetime = Field(description="Order creation timestamp")
    customer_name: str = Field(description="Full name of the customer")
    customer_email: Optional[str] = Field(default=None, description="Customer email address")
    customer_phone: Optional[str] = Field(default=None, description="Customer phone number")
    shipping_address: Address = Field(description="Shipping destination address")
    products: list[Product] = Field(description="Line items in the order")
    total_price: float = Field(default=0.0, ge=0, description="Total order price")
    shipping_method: Optional[str] = Field(default="Standard", description="Selected shipping method")
