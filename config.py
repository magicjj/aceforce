"""
Application configuration.

Loads and validates environment variables required by the integration.
Uses pydantic for type-safe access to configuration values.
"""

import os
from pydantic import BaseModel, Field
from dotenv import load_dotenv


load_dotenv()


class ShopifyConfig(BaseModel):
    """Configuration for the Shopify Admin GraphQL API."""

    access_token: str = Field(description="Shopify Admin API access token")
    api_url: str = Field(description="Shopify Admin API base URL (e.g. https://store.myshopify.com/admin/api/2026-01)")
    order_pagination_limit: int = Field(default=50, description="Number of orders to fetch per GraphQL page")


class ShipBobConfig(BaseModel):
    """Configuration for the ShipBob API (EU Warehouse)."""

    auth_header: str = Field(description="Full Authorization header value (e.g. 'Authorization: Bearer <token>')")
    channel_id: str = Field(description="ShipBob channel ID with write scopes")
    api_url: str = Field(description="ShipBob API base URL (e.g. https://api.shipbob.com/2026-01)")


class DclConfig(BaseModel):
    """Configuration for the DCL API (US Warehouse)."""

    auth_header: str = Field(description="Full Authorization header value (e.g. 'Authorization: Basic <token>')")
    api_url: str = Field(description="DCL API base URL (e.g. https://api.dclcorp.com/api/v1)")


class AppConfig(BaseModel):
    """Root application configuration aggregating all sub-configs."""

    shopify: ShopifyConfig
    shipbob: ShipBobConfig
    dcl: DclConfig


def load_config() -> AppConfig:
    """
    Load configuration from environment variables.

    Raises:
        ValueError: If any required environment variable is missing.
    """
    def _require_env(key: str) -> str:
        value = os.getenv(key)
        if not value:
            raise ValueError(f"Missing required environment variable: {key}")
        return value

    return AppConfig(
        shopify=ShopifyConfig(
            access_token=_require_env("SHOPIFY_ACCESS_TOKEN"),
            api_url=_require_env("SHOPIFY_API_URL"),
            order_pagination_limit=int(os.getenv("SHOPIFY_ORDER_PAGINATION_LIMIT", "50")),
        ),
        shipbob=ShipBobConfig(
            auth_header=_require_env("SHIPBOB_AUTH_HEADER"),
            channel_id=_require_env("SHIPBOB_CHANNEL_ID"),
            api_url=_require_env("SHIPBOB_API_URL"),
        ),
        dcl=DclConfig(
            auth_header=_require_env("DCL_AUTH_HEADER"),
            api_url=_require_env("DCL_API_URL"),
        ),
    )
