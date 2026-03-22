"""
State persistence for tracking the last processed order.

Between CRON runs, we need to remember the ID of the last order we successfully
processed so the next run only fetches new orders from Shopify.

This module provides simple file-based state persistence. The state is stored
as a plain text file containing the Shopify order GID.

In production, this could be replaced with a database or distributed cache
(e.g. Redis) for multi-instance deployments.
"""

import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_STATE_FILE = ".sync_state"


def load_last_processed_order_id(state_file: str = DEFAULT_STATE_FILE) -> Optional[str]:
    """
    Load the last processed order ID from the state file.

    Args:
        state_file: Path to the state file.

    Returns:
        The last processed Shopify order GID, or None if no state exists
        (indicating a first run).
    """
    if not os.path.exists(state_file):
        logger.info("No state file found at '%s' — this appears to be the first run", state_file)
        return None

    try:
        with open(state_file, "r", encoding="utf-8") as f:
            order_id = f.read().strip()

        if not order_id:
            logger.warning("State file '%s' is empty — treating as first run", state_file)
            return None

        logger.info("Loaded last processed order ID: %s", order_id)
        return order_id

    except IOError as e:
        logger.error("Failed to read state file '%s': %s", state_file, e)
        # NOTE: In production, a state read failure should trigger an alert
        # and the process should fail safely rather than risking duplicate
        # order processing.
        raise


def save_last_processed_order_id(order_id: str, state_file: str = DEFAULT_STATE_FILE) -> None:
    """
    Save the last processed order ID to the state file.

    Args:
        order_id: The Shopify order GID to persist.
        state_file: Path to the state file.
    """
    try:
        with open(state_file, "w", encoding="utf-8") as f:
            f.write(order_id)

        logger.info("Saved last processed order ID: %s", order_id)

    except IOError as e:
        logger.error("Failed to write state file '%s': %s", state_file, e)
        # NOTE: In production, a state write failure should trigger an alert.
        # If the state is not persisted, the next CRON run may re-process
        # orders. Consider implementing idempotency keys on destination APIs
        # to guard against duplicate submissions.
        raise
