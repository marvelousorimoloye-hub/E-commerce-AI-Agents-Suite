# Smart Inventory Agent — Documentation

## Architecture

```
forecast ──(fail?)──► failed ──► END
   │
   ▼ (success)
supplier ──(fail?)──► failed ──► END
   │
   ▼ (success)
send_approval_request
   │
   ▼  [[ GRAPH PAUSES HERE — interrupt_before=["record_decision"] ]]
   │
record_decision  ◄── resumed by a SEPARATE HTTP request, potentially
   │                  a different process entirely, once a decision exists
   ▼
decide_next ──(approve/reject)──► END
   │
   └──(modify)──► loops back to forecast
```

State is checkpointed via `SqliteSaver` (`inventory_checkpoint.db`), keyed by a `thread_id` (UUID, generated per run). This is the mechanism that makes the pause genuinely asynchronous rather than a blocked thread — the FastAPI process can (and does) fully return a response and move on to other requests while a run sits paused, sometimes for hours, waiting on a human.

## The human-in-the-loop redesign (why this exists)

**Original design flaw:** the approval step called Python's `input()` directly inside what was meant to be a webhook-triggered workflow. This works when you run `python orchestrator.py` by hand in a terminal — it does not work when n8n triggers the same code path via HTTP, because a webhook request has no attached console. Depending on the exact runtime, this either raised `EOFError` immediately or hung the entire process indefinitely waiting on stdin nothing would ever write to — and because the call was synchronous inside an `async def` FastAPI route, that hang froze the *whole event loop*, including unrelated requests like `/health`.

**Fix:** split the old single `approval_node` into two nodes:
- **`send_approval_request_node`** — generates the summary, emails it, returns. No blocking call anywhere in it.
- **`record_decision_node`** — reads `state["human_approval"]`, which only has a value because it was injected via `update_state()` by a *later, separate* call to `resume_inventory_workflow()`.

The graph is compiled with `interrupt_before=["record_decision"]`, so `app.invoke(...)` naturally stops right before that node and returns control — no thread is blocked waiting for anything. Two entry points handle the two halves:

```python
start_inventory_workflow(thread_id=None)
# forecast -> supplier -> send_approval_request -> [paused], returns (thread_id, state)

resume_inventory_workflow(thread_id, decision, notes)
# update_state(...) then app.invoke(None, config) -> continues past record_decision
```

`webhook_server.py` wraps both in `run_in_threadpool(...)`, since Prophet fitting and LLM calls are blocking/CPU-bound — without this, even the non-input-blocking version would still stall the async event loop during the actual forecast/LLM work.

## Node-by-node

- **`forecast_node`** — calls `forecast_all_products()`. Sets `state["error"]` if every product failed to forecast (rather than silently proceeding, which the original design did).
- **`decide_after_forecast`** — routes to `failed` if `state["error"]` is set, otherwise `supplier`.
- **`supplier_node`** — calls `process_supplier_recommendations()`. Same error-checking pattern.
- **`decide_after_supplier`** — same routing logic.
- **`failed_node`** — terminal node for any upstream failure; sets `final_status: "failed"`.
- **`send_approval_request_node`** — generates the owner summary, emails it (with a `thread_id` embedded in the links), returns. Graph pauses immediately after this.
- **`record_decision_node`** — only meaningful once resumed with `human_approval` already in state. Saves the decision to the DB.
- **`decide_next`** — `approve`/`reject` → `END`. `modify` → loops back to `forecast` (re-running the whole pipeline and pausing again before the *next* decision).

## Forecasting logic (`forecast_agent.py`)

Per product: groups sales history by date, fits a Prophet model (yearly + weekly seasonality), forecasts `periods` days ahead, computes:
- `reorder_point = avg_daily_demand × lead_time_days + safety_stock` (safety stock = `2× avg_daily_demand`)
- `recommended_order_qty = max(0, reorder_point × 2 − current_inventory)`
- Risk level: `CRITICAL` (projected inventory goes negative) / `HIGH` / `MEDIUM` / `LOW`

Each product's Prophet fit/predict is wrapped in its own `try/except` — one product with too little history (or any other Prophet failure) no longer aborts forecasting for every other product; it's recorded in `failed_products` and skipped.

## Forecast accuracy tracking

Every run stores each day's Prophet prediction (`ForecastPrediction` table: product, forecast_date, predicted_value). On every *subsequent* run, `evaluate_forecast_accuracy()` checks whether any previously-predicted dates have since passed, looks up the actual sales figure for that date from the sales CSV, and computes percent error. Aggregated as MAPE (mean absolute percentage error), both overall and per-product.

**Important:** a single forecast run has nothing to compare against yet — accuracy numbers only become meaningful after multiple runs across real elapsed time (or against a CSV that already contains dates "in the past" relative to when a run executes).

Query via `GET /metrics?lookback_days=30` or `database.get_forecast_accuracy_report(lookback_days=90)` directly.

## Cost savings from avoided lost sales

`tools/cost_savings.py`'s `estimate_avoided_lost_sales()` takes the projected shortfall (negative projected inventory = units that would go unsold without reordering) and multiplies by a per-product price from `config/pricing.py`. This is a **directional estimate**, not real financial modeling (no margin/COGS awareness) — and the prices themselves are placeholders (`$20` flat) until replaced with real catalog data.

## Langfuse tracing

Added during this build — previously this agent had **zero** Langfuse instrumentation, unlike the other two. Centralized in `agents/llm_utils.py`'s `invoke_with_fallback()`, since both the Supplier Agent and Approval Agent route their LLM calls through it. Each call is tagged with a `run_name` (e.g. `supplier_po_Product A`, `approval_summary`) so traces are distinguishable in the Langfuse dashboard rather than all appearing as identical unnamed generations.

## API endpoints

### `POST /webhook/inventory`
Starts a run. Body: `{}` or `{"thread_id": "..."}` (to resume a specific thread's forecast cycle, rare). Returns immediately with `thread_id` and the generated `approval_summary` — does not wait for a decision.

### `POST /webhook/decision`
```json
{"thread_id": "...", "decision": "approve", "notes": "optional"}
```
`decision` must be one of `approve`, `reject`, `modify` — anything else returns `400` before touching the graph.

### `GET /metrics?lookback_days=30`
```json
{
  "forecast_accuracy": {"lookback_days": 30, "evaluated_predictions": 12, "overall_mape": 8.4, "per_product_mape": {...}},
  "avoided_lost_sales": {"lookback_days": 30, "total_estimated_avoided_lost_sales_usd": 1240.50}
}
```

## n8n workflow

Two lanes, same file (`n8n/inventory-workflow.json`):
- **Trigger lane:** Schedule Trigger (daily) + a low-stock alert Webhook, both feeding into an HTTP Request node calling `/webhook/inventory`, then an IF node branching to Slack (on failure) or a log placeholder (on success).
- **Decision lane:** a `GET` Webhook (`inventory-decision`, `responseMode: lastNode`) that the approval email's buttons link to (`?thread_id=...&decision=approve`), forwarding to `/webhook/decision` and returning its response directly to whoever clicked.

## Bugs found and fixed during development

| Issue | Fix |
|---|---|
| `input()` called inside a webhook-triggered code path — hangs the entire server when triggered by a real webhook | Split approval into `send_approval_request` + `record_decision`, paused via `interrupt_before` + `SqliteSaver` checkpointer, resumed via a separate `/webhook/decision` call |
| `avg_daily_demand = forecast['yhat'].tail(30).mean()` — hardcoded `30` regardless of the actual `periods` argument | Changed to `.tail(periods).mean()` |
| `current_row = df[...].iloc[-1]` assumed the CSV was already sorted by date | Added explicit `.sort_values('date')` before `.iloc[-1]` |
| One product's Prophet failure aborted forecasting for every product in the run | Wrapped each product's fit/predict in its own try/except; failures are collected and reported, not fatal |
| `supplier_node`/`approval_node` printed an error and returned on failure, but the graph proceeded anyway | Added explicit error-checking (`decide_after_forecast`/`decide_after_supplier`) that routes to a `failed` terminal node |
| Relative file paths (`data/...`, `forecasts/...`) assumed a specific working directory | Anchored to `Path(__file__).resolve().parent...` so behavior doesn't depend on where the process is launched from |
| `raw_data` column declared on `ForecastRecord` but never populated | Now populated via `json.dumps(row.to_dict(), default=str)` |
| Groq→Gemini fallback had no retry/backoff on either leg | Added `@retry` with exponential backoff on both `_invoke_groq` and `_invoke_gemini` |
| Error responses included full stack traces unconditionally | Gated behind a `DEBUG_MODE` env flag, off by default |
| SMTP send failing with `WinError 10060` (connection timeout) | Confirmed as a network/firewall issue, not a code bug (`Test-NetConnection` diagnostic); added an automatic fallback from port 587 to port 465 (SSL) in case one is blocked but not the other |

## Known limitations

- **No real email-reply parsing.** Decisions are submitted via clickable links (routed through n8n) or direct API calls to `/webhook/decision` — not by replying to the approval email itself. Documented as a TODO in `orchestrator.py`.
- **Cost-savings figures are placeholder-priced.** `config/pricing.py` ships with flat `$20` defaults; the resulting dollar figures aren't meaningful until real catalog prices are entered.
- **Forecast accuracy needs elapsed time to be useful** — see above.
- **"Modify" notes can't easily be attached via the email links**, since GET query strings don't comfortably carry freeform text. A small web form (rather than a bare link) would be needed to support that.
- **No auth on `/webhook/inventory` or `/webhook/decision`.** Anyone who can reach the endpoint can start a run or submit a decision for any `thread_id` they can guess/obtain.
- **SMTP is genuinely network-dependent.** The port 587→465 fallback helps, but if outbound SMTP is blocked entirely on a given network (common on corporate/public Wi-Fi), no code change fixes that.