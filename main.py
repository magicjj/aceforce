"""
Shopify Order Routing Integration — Entry Point

Designed to be executed on a schedule by an OS-level CRON daemon.
Each execution:
1. Loads configuration from environment variables
2. Reads the last processed order ID from the state file
3. Fetches new orders from Shopify
4. Routes each order to the appropriate warehouse (ShipBob / DCL)
5. Persists the new state for the next run

CRON setup example (every 5 minutes):
    */5 * * * * cd /path/to/aceforce && python main.py >> /var/log/aceforce.log 2>&1

For the PROCESS_ORDERS_CRON_PATTERN env var, see .env.example.
"""

import logging
import sys

from api.destinations.dcl import Dcl
from api.destinations.shipbob import ShipBob
from api.sources.shopify_graphql import ShopifyGraphQlAdmin
from config import load_config
from services.processor import OrderProcessor
from services.state import load_last_processed_order_id, save_last_processed_order_id


def setup_logging() -> None:
    """Configure application-wide logging."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


def main() -> None:
    """
    Main entry point for the order processing pipeline.

    Orchestrates the full lifecycle:
    - Config loading & validation
    - State restoration
    - Order fetching & routing
    - State persistence
    """
    setup_logging()
    logger = logging.getLogger(__name__)
    logger.info("=== Shopify Order Routing Integration Started ===")

    try:
        # Load and validate configuration
        config = load_config()
        logger.info("Configuration loaded successfully")

        # Initialize source API (Shopify)
        source = ShopifyGraphQlAdmin(config.shopify)

        # Initialize destination APIs (warehouses)
        destinations = [
            ShipBob(config.shipbob),  # EU Warehouse — handles EU-* SKUs
            Dcl(config.dcl),          # US Warehouse — handles US-* SKUs
        ]

        # Load state from previous run
        last_processed_order_id = load_last_processed_order_id()

        # Process orders
        processor = OrderProcessor(source=source, destinations=destinations)
        new_last_processed_order_id = processor.process_orders(
            last_processed_order_id=last_processed_order_id,
        )

        # Persist state for next run
        if new_last_processed_order_id and new_last_processed_order_id != last_processed_order_id:
            save_last_processed_order_id(new_last_processed_order_id)
        else:
            logger.info("No new orders processed — state unchanged")

    except ValueError as e:
        logger.error("Configuration error: %s", e)
        sys.exit(1)
    except Exception as e:
        logger.error("Unexpected error during order processing: %s", e, exc_info=True)
        # NOTE: In production, unexpected failures should trigger alerts via
        # a monitoring system (e.g. PagerDuty, Datadog) and failed orders
        # should be pushed to a Dead Letter Queue for manual processing.
        sys.exit(1)

    logger.info("=== Shopify Order Routing Integration Completed ===")


if __name__ == "__main__":
    main()
