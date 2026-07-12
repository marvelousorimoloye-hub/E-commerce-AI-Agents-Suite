# Retention Agent — Documentation

## Architecture

Two separate LangGraphs, sharing an `executor_node` implementation but otherwise independent — because a review-request email and an upsell email need genuinely different analysis/strategy logic, not just different prompt text bolted onto one flow.

**Day 0 graph (`graph.py`):**
```
analyzer → strategist → content_generator → executor → END
```

**Day 7 graph (`day7_graph.py`):**
```
day7_analyzer → day7_strategist → day7_content_generator → executor → END
```

Both use a `safe_node()` wrapper as the single failure boundary — catches a node's exception (after that node's own `@retry` is exhausted) and lets the graph degrade gracefully rather than crash. `safe_node` itself is **not** wrapped in `@retry` — see "Bugs found and fixed" below for why that matters.

## Node-by-node (Day 0)

- **`analyzer_node`** — pulls complementary products via `tools/inventory.py` (Pinecone similarity search over a small hardcoded `INVENTORY` list), runs `tools/drift_detection.py`'s category/tag-overlap check against what was actually bought, then an LLM call synthesizes an analysis. The relevance score is logged to Langfuse as a trace-level score (`recommendation_relevance`).
- **`strategist_node`** — LLM call decides the retention angle; if the response mentions upsell/loyalty/discount/offer (simple keyword match — see limitations), calls `tools/discounts.py`'s `generate_discount()`.
- **`content_generator_node`** — drafts the email using the strategy + any discount info.
- **`executor_node`** — calls `tools/klaviyo_mock.py`'s `send_email()` (mocked, no real API call).

## Node-by-node (Day 7)

- **`day7_analyzer_node`** — checks (mocked) review status via `tools/reviews_mock.py`, produces an engagement assessment.
- **`day7_strategist_node`** — decides: request a review, send a win-back offer, or no action. Only calls `generate_winback_discount()` if the strategy text explicitly signals a win-back/discount decision.
- **`day7_content_generator_node`** — drafts accordingly (review ask, win-back pitch, or a plain check-in).
- **`executor_node`** — reused unchanged from Day 0; sending an email works identically regardless of which flow produced it.

## Drift detection

`tools/drift_detection.py` computes a 0.0–1.0 relevance score: the fraction of recommended products that share at least one category/tag with something the customer actually bought. Deliberately simple (category/tag overlap, not embedding-distance) so it's cheap to run on every request. Below a 0.5 threshold, it's flagged as potential drift, logged both to server output and as a Langfuse trace score — a lightweight guardrail, not a full MLOps monitoring pipeline.

## API endpoints

### `POST /webhook/order-fulfilled`
Runs the Day 0 graph. Body: `{"order_id": "..."}`.

### `POST /webhook/day7-followup`
Runs the Day 7 graph. Same body shape. Called by n8n's workflow after its `Wait 7 Days` node.

## n8n workflow data-flow gotcha

A real bug, worth documenting so it isn't rediscovered: in n8n, each HTTP Request node's output *replaces* the working `$json` for everything downstream. So by the time execution reaches the Day 7 HTTP Request node (after the Day 0 call and the 7-day wait), `$json` holds whatever the **Day 0 call's response** was — not the original Shopify order data. `order_id` can silently be gone.

**Fix applied:** the Day 7 node's body references the original trigger node explicitly:
```
{{ $node["Shopify Order Fulfilled"].json.id || $node["Shopify Order Fulfilled"].json.order_number }}
```
rather than `$json.order_id`. This pattern is worth remembering for any future n8n workflow with a similar multi-step call → wait → call shape.

## Bugs found and fixed during development

| Issue | Fix |
|---|---|
| `get_complementary_products()` instantiated `PineconeVectorStore` with no `embedding=` arg — would raise on every call | Added the embedding function; also moved instantiation to module level so it's built once, not per-call (this function fires at least twice per Day 0 email) |
| `TypedDict` with a default value (`error: str = None`) — raises `TypeError` at import, before the graph can even build | Switched to `TypedDict, total=False` + `Optional[str]` |
| `@retry` on `analyzer_node`/`strategist_node`/`content_generator_node` was dead code — `llm.invoke()` sat inside a try/except that swallowed the exception before `tenacity` ever saw a failure to retry | Moved `llm.invoke()` outside the try/except in each node; `safe_node` in `graph.py` is now the single place that catches a fully-retried failure |
| `safe_node` itself had the same dead-`@retry` bug (wrapped in retry, but catches its own exceptions internally) | Removed the redundant `@retry` from `safe_node` |
| Discount codes: `f"LOYAL-{base}-{int(order_total)}"` — fully derivable from a customer's email + rough order total, no randomness | Fixed for the new Day 7 win-back function (`secrets.token_hex`); **not** retrofitted to the original Day 0 `generate_discount()` — see limitations |

## Known limitations

- **`generate_discount()` (Day 0) still produces guessable codes.** Only `generate_winback_discount()` (Day 7) got the randomness fix. Anyone who knows/guesses a customer's email and rough order total can predict a Day 0 discount code.
- **`has_left_review()` always returns `False`.** A demo stub — no real review-platform (Judge.me/Loox/Yotpo) integration exists yet, so the Day 7 flow always behaves as if no review has been left.
- **Strategist's discount trigger is a keyword match**, not structured output — a strategy that says "we recommend *against* an offer" would still trigger a discount because the word "offer" appears. Worth moving to structured JSON output (like the support agent's Policy Decision Agent) instead of string-sniffing.
- **`INVENTORY` in `tools/inventory.py` is a small hardcoded list**, not a live Shopify catalog — complementary-product recommendations are only as good as this manually maintained list.
- **`executor_node`'s email sending is fully mocked** (`tools/klaviyo_mock.py`) — no real Klaviyo/Omnisend API call happens.