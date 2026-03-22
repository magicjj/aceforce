"""
Abstract base class for source APIs.

Defines the contract that all order source integrations (e.g. Shopify)
must implement. This allows the processor to work with any source
without knowing the implementation details.
"""

from abc import ABC, abstractmethod
from typing import Optional

from models.order import Order


class GetOrdersResult:
    """
    Return type for get_orders.

    Attributes:
        orders: List of orders retrieved from the source.
        next_page_cursor: Cursor string for fetching the next page of results.
                          None if there are no more pages.
    """

    def __init__(self, orders: list[Order], next_page_cursor: Optional[str] = None):
        self.orders = orders
        self.next_page_cursor = next_page_cursor


class SourceApi(ABC):
    """
    Abstract interface for order source systems.

    Implementations must provide:
    - Authentication via _apply_auth
    - Order retrieval with support for:
      - Filtering by last_processed_order_id to prevent re-processing
      - Cursor-based pagination within a single execution run
    """

    @abstractmethod
    def get_orders(
        self,
        last_processed_order_id: Optional[str] = None,
        next_page_cursor: Optional[str] = None,
    ) -> GetOrdersResult:
        """
        Retrieve a page of orders from the source system.

        Args:
            last_processed_order_id: The ID of the last order that was successfully
                processed. Only orders created after this ID will be returned.
                If None (first run), the implementation should bootstrap by
                returning the most recent order to establish a baseline.
            next_page_cursor: Opaque cursor string for fetching the next page
                of results within a single run. None for the first page.

        Returns:
            GetOrdersResult containing the list of orders and an optional
            cursor for the next page.

        Raises:
            requests.exceptions.RequestException: On HTTP/network errors.
        """
        pass

    @abstractmethod
    def _apply_auth(self, headers: dict) -> dict:
        """
        Apply source-specific authentication to request headers.

        Args:
            headers: Existing request headers dict.

        Returns:
            Updated headers dict with auth credentials applied.
        """
        pass
