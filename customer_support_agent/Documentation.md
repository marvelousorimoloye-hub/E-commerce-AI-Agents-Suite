# Customer Support + Returns Agent — Documentation

## Architecture

```
Webhook (n8n) → FastAPI /process_ticket → LangGraph:

  fetch_order_data
        │
  get_customer_memory
        │
  update_conversation_history
        │
     classifier ──────────────┐
        │                     │
   (return/refund/exchange)   (other)
        │                     │
  policy_decision      knowledge_response
        │                     │
   ┌────┴────┐                │
   │         │                │
generate_label  (skip)        │
   │         │                │
   └────┬────┘                │
        │                     │
        └────► response_generator ◄────┘
                     │
                    END
```

State is checkpointed via `SqliteSaver` (`tickets_checkpoint.db`), keyed by `ticket_id` as the LangGraph `thread_id` — this is what enables multi-turn conversation memory per ticket.

## Node-by-node

- **`fetch_order_data`** — currently a mock that returns a hardcoded order total (`$129.99`) and email regardless of input. Flagged as the top thing to replace with a real Shopify API call before this touches real traffic.
- **`get_customer_memory`** / **`update_conversation_history`** — maintain rolling history (last 5 / last 10 entries) in state, for multi-turn context.
- **`classifier`** — LLM call (Groq, `llama-3.3-70b-versatile`), returns category/sentiment/urgency as JSON.
- **`policy_decision`** — RAG query against the Pinecone-backed policy KB (`rag_policy.py`), then an LLM call to decide: `auto_approve`, `generate_label`, `exchange`, `deny`, or `escalate`.
- **`knowledge_response`** — for non-return tickets; RAG + LLM answer to general questions.
- **`generate_label`** — conditionally generates a (currently mocked) prepaid return label URL, only if `decision == "generate_label"`.
- **`response_generator`** — final customer-facing reply, LLM-drafted, incorporating the decision/reason/label if present.

## RAG / knowledge base architecture

**This was a real bug that got fixed:** `rag_policy.py` originally called `PineconeVectorStore.from_documents(...)` at *import time* — meaning every FastAPI restart re-embedded the entire policy document set and upserted it again, silently duplicating vectors in the index on every deploy/restart.

Fixed by splitting into two files:
- **`ingest_policy_kb.py`** — the only place that calls `.from_documents()`. Run manually (`python ingest_policy_kb.py`), via CI, or via the `/ingest` webhook. Supports `reset=True` (default) to clear the namespace before re-upserting, so repeated runs don't accumulate duplicates.
- **`rag_policy.py`** — only ever *connects* to the existing index (`PineconeVectorStore(index_name=..., embedding=...)`) and queries it. Never writes.

## API endpoints

### `POST /process_ticket`
```json
{"ticket_id": "T-123", "message": "...", "order_id": "ORD-1", "customer_email": "..."}
```
Returns the full LangGraph result state (decision, reason, response, escalate, label_url, etc.).

### `POST /ingest`
Header: `X-Ingest-Token: <shared secret>`
Body (optional): `{"reset": true}`
Triggers `ingest_policy_kb.build_index()`. This is the one endpoint in the whole portfolio with actual auth on it — a shared-secret header check, not full OAuth, but real validation nonetheless.

## Bugs found and fixed during development

| Issue | Fix |
|---|---|
| Pinecone re-embedding on every import | Split into `ingest_policy_kb.py` (write) vs. `rag_policy.py` (read-only) |
| `return {...}, 500` in FastAPI (Flask-style, doesn't work) | Replaced with `JSONResponse(status_code=500, content={...})` |
| JSON parsing only stripped ` ```json ` fences | Left as a known low-priority gap — retry + fallback already mitigate it |
| Hardcoded personal email address in mock data / n8n workflow | Sanitized to `example.com` placeholders before this was written up for the repo |
| n8n `/ingest` HTTP Request node referenced a non-existent credential, blocking publish | Switched to n8n's Header Auth credential type; documented setup steps |

## Known limitations

- **`fetch_order_data` is fully mocked.** Every ticket resolves against a hardcoded `$129.99` order and a fixed email, regardless of the actual `order_id`. This is the single biggest gap before this could handle real orders.
- **Single shared SQLite connection** (`check_same_thread=False`) for the LangGraph checkpointer. Fine for demo/single-user load; likely to hit `database is locked` errors under real concurrent traffic. Consider WAL mode or a Postgres checkpointer before scaling past pilot volume.
- **Synchronous LLM calls inside an async FastAPI route.** `llm.invoke(...)` blocks the event loop rather than yielding — under load this stalls other requests. Not yet fixed (unlike the inventory agent, which does use `run_in_threadpool` for its blocking calls).
- **No authentication on `/process_ticket`.** Anyone who can reach the endpoint can submit tickets; only `/ingest` has a token check.
- **JSON parsing in `classifier`/`policy_decision`** only handles ` ```json ` fences specifically — a model returning plain ` ``` ` fences or prose before the JSON would fall through to the fallback response. Retry + fallback already in place, so this degrades gracefully rather than crashing, but it's a source of silent escalations.