# Smart Inventory & Supplier Coordination Agent

An AI agent that forecasts demand (via Prophet), drafts purchase orders for at-risk products, and routes the recommendation to a human for approval — with a genuinely asynchronous human-in-the-loop mechanism, not a blocking console prompt disguised as one.

See [`DOCUMENTATION.md`](./DOCUMENTATION.md) for the architecture deep-dive — this is the most architecturally involved of the three agents, primarily because of the pause/resume approval flow.

## What it does

1. **Forecast Agent** — runs Prophet on historical sales data per product, computes a reorder point and recommended order quantity, flags risk level, and estimates the dollar value of stockouts avoided by reordering.
2. **Supplier Agent** — drafts a purchase order per at-risk product (LLM, with a Groq→Gemini fallback).
3. **Approval Agent** — summarizes everything for the business owner (including forecast accuracy and cost-savings figures) and emails it, with clickable Approve/Reject/Modify links.
4. **The graph pauses here** — genuinely, not by blocking a thread — until a decision arrives via a separate webhook call.
5. Once a decision comes in, it's recorded and the graph either ends (approve/reject) or loops back to step 1 (modify).

## Tech stack

FastAPI · LangGraph (with `interrupt_before` + `SqliteSaver` checkpointing) · Prophet · Groq/Gemini (LLM fallback) · Langfuse · SQLAlchemy · n8n

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

Required in `.env`:
```
GROQ_API_KEY=...
GOOGLE_API_KEY=...            # Gemini fallback
LANGFUSE_PUBLIC_KEY=...
LANGFUSE_SECRET_KEY=...
SENDER_EMAIL=...
SENDER_PASSWORD=...            # Gmail App Password if 2FA is on
RECIPIENT_EMAIL=...
N8N_WEBHOOK_BASE_URL=http://localhost:5678   # for clickable decision links in the approval email
DEBUG_MODE=false                # set true only for local debugging - exposes stack traces in error responses
```

You'll also need `data/mock_sales_inventory.csv` (columns: `date`, `product`, `sales`, `inventory`, `lead_time_days`) and real per-product prices in `config/pricing.py` (ships with placeholder $20 values — see limitations).

**Run the API:**
```bash
uvicorn webhook_server:app --reload --port 8000
```

**Or run it directly from the console** (blocks on `input()` for the decision — fine for local testing, not for the webhook path):
```bash
python main.py
```

## Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /webhook/inventory` | Starts a run: forecast → supplier → approval-request, then **returns immediately** with a `thread_id` |
| `POST /webhook/decision` | Resumes a paused run: `{"thread_id": "...", "decision": "approve"\|"reject"\|"modify", "notes": "..."}` |
| `GET /metrics` | Forecast accuracy (MAPE) + estimated avoided-lost-sales, over a configurable lookback window |
| `GET /health` | Health check |

## Testing it manually (PowerShell)

```powershell
# Start a run
$response = Invoke-RestMethod -Uri "http://localhost:8000/webhook/inventory" -Method Post -ContentType "application/json" -Body "{}"
$response

# Submit a decision using the thread_id from the response above
$decisionBody = @{ thread_id = $response.thread_id; decision = "approve"; notes = "looks good" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://localhost:8000/webhook/decision" -Method Post -ContentType "application/json" -Body $decisionBody
```

If you're on bash/curl instead: see `DOCUMENTATION.md` for the equivalent `curl` commands.

## n8n workflow

Import `n8n/inventory-workflow.json`. Two lanes:
- **Trigger lane:** Schedule (daily) or a low-stock webhook → calls `/webhook/inventory` → logs/alerts on failure.
- **Decision lane:** a `GET` webhook (`inventory-decision`) that the approval email's Approve/Reject/Modify buttons link to → forwards to `/webhook/decision`.

## Known limitations

See [`DOCUMENTATION.md`](./DOCUMENTATION.md#known-limitations) — most notably, decision submission is via clickable link, not real email-reply parsing (documented as a TODO in `orchestrator.py`), and cost-savings figures depend on placeholder pricing until `config/pricing.py` is filled in with real numbers.