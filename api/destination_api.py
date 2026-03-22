"""
Abstract base class for destination APIs.

Defines the contract that all warehouse/fulfillment integrations
(e.g. ShipBob, DCL) must implement. This allows the processor to
route orders to any destination without knowing implementation details.
"""

from abc import ABC, abstractmethod

from models.order import Order


class DestinationApi(ABC):
    """
    Abstract interface for order destination / warehouse systems.

    Implementations must provide:
    - SKU capability detection via can_process_skus
    - Order creation via create_order
    - Authentication via _apply_auth
    """

    @abstractmethod
    def can_process_skus(self, order: Order) -> list[str]:
        """
        Determine which SKUs in the given order this destination can process.

        Each destination implementation defines its own matching logic
        (e.g. regex on SKU prefix). This drives the routing decision
        in the processor without hardcoding business rules centrally.

        Args:
            order: The order to evaluate.

        Returns:
            A list of SKU strings from the order that this destination
            is responsible for. Empty list if none match.
        """
        pass

    @abstractmethod
    def create_order(self, order: Order) -> dict:
        """
        Send the order to the destination warehouse for fulfillment.

        The order passed in will already be filtered to contain only the
        products that this destination is responsible for (as determined
        by can_process_skus).

        Args:
            order: The order to create, containing only relevant products.

        Returns:
            The response payload from the destination API.

        Raises:
            requests.exceptions.RequestException: On HTTP/network errors.
        """
        pass

    @abstractmethod
    def _apply_auth(self, headers: dict) -> dict:
        """
        Apply destination-specific authentication to request headers.

        Args:
            headers: Existing request headers dict.

        Returns:
            Updated headers dict with auth credentials applied.
        """
        pass
