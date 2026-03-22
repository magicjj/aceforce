# Shopify Order Routing Integration

A Python integration that retrieves orders from Shopify's Admin GraphQL API and routes them to different warehouse systems based on SKU prefix rules.

## Architecture

The project follows a clean layered architecture with interface segregation:

```
main.py                          # Entry point (OS CRON execution)
config.py                        # Environment configuration (pydantic)
models/
  order.py                       # Internal Order model
  product.py                     # Internal Product/line-item model
api/
  source_api.py                  # ABC for order sources
  destination_api.py             # ABC for warehouse destinations
  sources/
    shopify_graphql.py           # Shopify Admin GraphQL implementation
  destinations/
    shipbob.py                   # ShipBob API (EU warehouse)
    dcl.py                       # DCL API (US warehouse)
services/
  processor.py                   # Order routing orchestrator
  state.py                       # State persistence between runs
```

### Why this structure?

- **Interface segregation**: `SourceApi` and `DestinationApi` abstract base classes define clear contracts. Adding a new warehouse or order source requires only implementing the interface — no changes to routing logic.
- **Destination-driven routing**: Each `DestinationApi` implementation owns its own SKU matching logic via `can_process_skus()`. The processor is completely agnostic of routing rules.
- **Split fulfillment**: Orders containing SKUs for multiple warehouses are automatically split into separate destination calls, each receiving only their relevant products.
- **Separation of concerns**: Models are source-agnostic. Source implementations map external data into internal models. Destination implementations map internal models into their required payload format.

## Routing Rules

| SKU Prefix | Destination       | Warehouse |
|------------|-------------------|-----------|
| `EU-*`     | ShipBob           | EU        |
| `US-*`     | DCL               | US        |
| Other      | Logged (skipped)  | N/A       |

**Edge cases:**
- **Mixed orders** (both `EU-` and `US-` SKUs): The order is split — EU products go to ShipBob, US products go to DCL.
- **Unroutable SKUs** (no prefix match): Logged with a warning. In production, these would be pushed to a Dead Letter Queue for manual review.
- **API failures**: Logged with error details. In production, failed submissions would be retried with exponential backoff and ultimately queued for manual processing.

## Setup

1. Clone the repository and install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

2. Copy `.env.example` to `.env` and fill in your credentials:
   ```bash
   cp .env.example .env
   ```

3. Run manually:
   ```bash
   python main.py
   ```

4. Set up CRON (every 5 minutes):
   ```bash
   */5 * * * * cd /path/to/aceforce && python main.py >> /var/log/aceforce.log 2>&1
   ```

## API Documentation References

### Shopify Admin GraphQL API
- **Orders query**: https://shopify.dev/docs/api/admin-graphql/latest/queries/orders
- **Order object**: https://shopify.dev/docs/api/admin-graphql/latest/objects/Order
- **Authentication**: https://shopify.dev/docs/api/admin-graphql#authentication
- **GraphQL pagination**: https://shopify.dev/docs/api/usage/pagination-graphql

### ShipBob API (EU Warehouse)
- **Create Order**: https://developer.shipbob.com/api/orders/create-order
- **Get Channels**: https://developer.shipbob.com/api/channels/get-channels
- **OpenAPI Spec**: https://marketplaceapi.shipbob.com/docs/2026-01.json

### DCL API (US Warehouse)
- **Batch Order Submit**: https://api.dclcorp.com/Help/Api/POST-api-v1-batches
- **API Root**: https://api.dclcorp.com/

## Scaling Considerations

For production deployment, the following improvements would be warranted:

1. **Dead Letter Queue (DLQ)**: Failed orders and unroutable SKUs should be pushed to a persistent queue (e.g. SQS, RabbitMQ) for manual review and reprocessing.
2. **State persistence**: Replace file-based state with a database or distributed cache (e.g. Redis) to support multi-instance deployments.
3. **DCL batching**: Aggregate multiple orders into a single DCL batch call (up to 1000 per batch) to reduce API calls and prevent rate limiting.
4. **Retry policies**: Implement exponential backoff with jitter for transient API failures.
5. **Idempotency**: Use idempotency keys (e.g. Shopify order ID as `reference_id`) to prevent duplicate order creation if the process is interrupted.
6. **Monitoring**: Integrate alerting (e.g. PagerDuty, Datadog) for source/destination API failures and unroutable SKU volumes.
7. **Async processing**: For high order volumes, switch to async HTTP (httpx + asyncio) and process orders concurrently.

## Assumptions & Tradeoffs

- **Shopify order ID comparison**: We use string comparison on Shopify GIDs (`gid://shopify/Order/12345`) for the `id:>{numeric_id}` filter. This works because Shopify GIDs are monotonically increasing.
- **Single-order DCL batches**: We wrap each order in a single-item batch for simplicity. Production should aggregate.
- **Shipping defaults**: DCL orders default to `FEDEX / GROUND` as the carrier/service. In production, this should be mapped from the Shopify shipping method.
- **First run bootstrap**: On the very first execution (no state file), the script fetches recent orders without an ID filter, processes them, and establishes the baseline state.
