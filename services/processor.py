"""
Order processing orchestrator.

Coordinates the full order processing pipeline:
1. Fetch new orders from the source API (Shopify)
2. For each order, determine which destinations can handle which SKUs
3. Split orders as needed and dispatch to the correct warehouse
4. Track the highest processed order ID for state persistence

The routing logic is fully driven by each DestinationApi's can_process_skus
method, making it easy to add new warehouses without modifying this module.
"""

import logging
from copy import deepcopy

from api.destination_api import DestinationApi
from api.source_api import SourceApi
from models.order import Order

logger = logging.getLogger(__name__)


class OrderProcessor:
    """
    Orchestrates fetching orders from a source and dispatching them to destinations.

    The processor is destination-agnostic: it iterates over all registered
    destinations, asks each one which SKUs it can process, and creates
    appropriately filtered order copies for each.
    """

    def __init__(self, source: SourceApi, destinations: list[DestinationApi]):
        """
        Args:
            source: The source API to fetch orders from.
            destinations: List of destination APIs to route orders to.
        """
        self._source = source
        self._destinations = destinations

    def process_orders(self, last_processed_order_id: str | None = None) -> str | None:
        """
        Fetch and process all new orders since the last processed order ID.

        Paginates through the source API until all new orders are consumed,
        then routes each order to the appropriate destination(s).

        Args:
            last_processed_order_id: The Shopify GID of the last order
                that was successfully processed. None on first run.

        Returns:
            The highest order ID processed in this run, or None if no
            orders were processed. This value should be persisted for
            the next CRON run.
        """
        highest_order_id = last_processed_order_id
        next_page_cursor = None
        total_orders_processed = 0

        logger.info(
            "Starting order processing (last_processed_id=%s)",
            last_processed_order_id or "None (first run)",
        )

        while True:
            try:
                result = self._source.get_orders(
                    last_processed_order_id=last_processed_order_id,
                    next_page_cursor=next_page_cursor,
                )
            except Exception as e:
                logger.error("Failed to fetch orders from source: %s", e)
                # NOTE: In production, source API failures should be retried with
                # exponential backoff. After max retries, the failure should be
                # reported to a monitoring system and the process should exit
                # gracefully, preserving the last known good state so the next
                # CRON run can retry from the same position.
                break

            if not result.orders:
                logger.info("No more orders to process")
                break

            for order in result.orders:
                self._route_order(order)
                total_orders_processed += 1

                # Track the highest order ID seen for state persistence
                if highest_order_id is None or order.id > highest_order_id:
                    highest_order_id = order.id

            # Continue to next page if available
            next_page_cursor = result.next_page_cursor
            if not next_page_cursor:
                break

        logger.info("Order processing complete: %d orders processed", total_orders_processed)
        return highest_order_id

    def _route_order(self, order: Order) -> None:
        """
        Route a single order to the appropriate destination(s).

        For each registered destination, calls can_process_skus to determine
        which products belong there. If a destination claims any SKUs,
        a filtered copy of the order is created and dispatched.

        Edge cases handled:
        - Mixed orders (EU + US SKUs): Split into separate destination calls
        - Unroutable SKUs: Logged with a warning for manual review

        Args:
            order: The order to route.
        """
        all_skus = {product.sku for product in order.products}
        claimed_skus: set[str] = set()

        for destination in self._destinations:
            processable_skus = destination.can_process_skus(order)

            if not processable_skus:
                continue

            claimed_skus.update(processable_skus)

            # Create a filtered copy of the order containing only the products
            # that this destination is responsible for
            filtered_order = self._filter_order_by_skus(order, set(processable_skus))

            try:
                destination.create_order(filtered_order)
                logger.info(
                    "Order %s routed to %s with SKUs: %s",
                    order.order_number,
                    destination.__class__.__name__,
                    processable_skus,
                )
            except Exception as e:
                logger.error(
                    "Failed to create order %s in %s: %s",
                    order.order_number,
                    destination.__class__.__name__,
                    e,
                )
                # NOTE: In production, failed order submissions should be pushed
                # to a Dead Letter Queue (DLQ) or retry queue for manual processing.
                # This ensures no orders are silently lost. The DLQ would store the
                # full order payload along with the destination identifier and error
                # details, allowing operations to investigate and resubmit.

        # Identify any SKUs that no destination claimed
        unclaimed_skus = all_skus - claimed_skus
        if unclaimed_skus:
            logger.warning(
                "Order %s contains unroutable SKUs that no destination can process: %s. "
                "These SKUs do not match any configured warehouse prefix pattern.",
                order.order_number,
                unclaimed_skus,
            )
            # NOTE: In production, orders with unroutable SKUs should be pushed to
            # a Dead Letter Queue (DLQ) for manual review. A retry policy could
            # attempt reprocessing after new warehouse configurations are added.
            # Ultimately, persistently unroutable orders should be escalated to
            # operations for manual fulfillment or customer communication.

    @staticmethod
    def _filter_order_by_skus(order: Order, skus: set[str]) -> Order:
        """
        Create a copy of the order containing only products with the given SKUs.

        The order metadata (addresses, customer info, etc.) is preserved;
        only the products list is filtered.

        Args:
            order: The original order.
            skus: Set of SKU strings to keep.

        Returns:
            A new Order instance with filtered products.
        """
        filtered_order = deepcopy(order)
        filtered_order.products = [p for p in filtered_order.products if p.sku in skus]
        return filtered_order
