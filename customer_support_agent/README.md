# Customer Support + Returns Agent

An AI agent that triages incoming support tickets, checks them against return policy (via RAG over a Pinecone-backed knowledge base), and either auto-resolves the ticket (refund, return label, exchange) or escalates it to a human — all orchestrated through LangGraph and triggered via n8n.

See [`DOCUMENTATION.md`](./DOCUMENTATION.md) for the architecture deep-dive.

## What it does

1. A ticket comes in (from Gorgias/Zendesk/Shopify Inbox, via n8n webhook).
2. **Classifier** categorizes it, extracts sentiment/urgency.
3. Non-return/refund/exchange tickets go to a **knowledge/FAQ agent** (RAG-backed).
4. Return/refund/exchange tickets go to a **Policy Decision Agent**, which checks policy via RAG and decides: auto-approve, generate a return label, exchange, deny, or escalate.
5. A **Response Generator** drafts the reply.
6. n8n sends the reply email, and if escalated, notifies the team via Slack and logs to Google Sheets.

## Tech stack

FastAPI · LangGraph · Groq (Llama 3.3 70B) · Pinecone · Langfuse · n8n · SQLite (LangGraph checkpointing) · Streamlit (dashboards)

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in real keys
```

Required in `.env`:
```
GROQ_API_KEY=...
PINECONE_API_KEY=...
PINECONE_INDEX_NAME=customer-support
LANGFUSE_PUBLIC_KEY=...
LANGFUSE_SECRET_KEY=...
INGEST_WEBHOOK_TOKEN=<any random secret you generate>
```

**Build the Pinecone knowledge base once, before first run:**
```bash
python ingest_policy_kb.py
```
This is a separate, on-demand step — the app itself only *queries* the index, it never re-embeds on startup. Re-run this script (or trigger the `/ingest` webhook, see below) whenever the policy/FAQ content changes.

**Run the API:**
```bash
uvicorn main:app --reload --port 8000
```

## Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /process_ticket` | Main entry point — n8n calls this per incoming ticket |
| `POST /ingest` | Rebuilds the Pinecone KB. Requires header `X-Ingest-Token: <INGEST_WEBHOOK_TOKEN>`. Optional body `{"reset": true}` |

## n8n workflow

Import `n8n/ai-support-workflow.json`. Two independent lanes:
- **Ticket handling:** Webhook → Call AI Agent → Send Reply Email → (if escalated) Slack notify + log to Google Sheets.
- **KB rebuild:** Manual Trigger → HTTP Request to `/ingest`. Requires an n8n **Header Auth credential** (header `X-Ingest-Token`, value = your `INGEST_WEBHOOK_TOKEN`) — set this up in n8n's Credentials manager before the workflow will publish.

## Dashboards

Two Streamlit apps, both optional:
- `demo_dashboard.py` — live single-ticket demo UI, hits `/process_ticket` directly.
- `monitoring_dashboard.py` — aggregate metrics (resolution rate, escalation rate, decision breakdown) read from a Google Sheet that n8n logs to.

```bash
streamlit run demo_dashboard.py
```

## Known limitations

See [`DOCUMENTATION.md`](./DOCUMENTATION.md#known-limitations) for the full list — most notably, order/customer data lookup (`fetch_order_data`) is currently fully mocked and does not call a real Shopify API.