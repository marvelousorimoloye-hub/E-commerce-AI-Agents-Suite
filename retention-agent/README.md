# Post-Purchase Retention & Personalization Agent

An AI agent that runs a two-stage retention sequence after every fulfilled order: an immediate thank-you + upsell email, followed by a Day 7 review-request or win-back follow-up — each stage analyzing the customer and deciding its own strategy rather than sending a static template.

See [`DOCUMENTATION.md`](./DOCUMENTATION.md) for the architecture deep-dive.

## What it does

**Immediate (Day 0) flow**, triggered on Shopify's "Order Fulfilled" event:
1. **Analyzer** — reviews the order, customer history, and complementary products (Pinecone similarity search over an inventory index), and flags if recommendations look irrelevant (drift detection).
2. **Strategist** — decides the retention angle (upsell, loyalty, discount, etc.) and generates a discount code if warranted.
3. **Content Generator** — drafts the email.
4. **Executor** — sends it (currently mocked, no real Klaviyo/Omnisend call yet).

**Day 7 flow**, triggered after a wait period:
1. **Day7 Analyzer** — checks (mocked) review status and engagement signals.
2. **Day7 Strategist** — decides: request a review, send a win-back offer, or do nothing.
3. **Day7 Content Generator** — drafts the follow-up.
4. **Executor** — reused unchanged from the Day 0 flow.

## Tech stack

FastAPI · LangGraph · Groq (Llama 3.3 70B) · Pinecone · Langfuse · n8n

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
```

Required in `.env`:
```
GROQ_API_KEY=...
PINECONE_API_KEY=...
LANGFUSE_PUBLIC_KEY=...
LANGFUSE_SECRET_KEY=...
```

**Build the inventory recommendation index once**, before first run (this project has the same "ingest vs. query" split as the support agent — the app never re-embeds on its own):
```bash
python index.py
```

**Run the API:**
```bash
uvicorn main:app --reload --port 8000
```

## Endpoints

| Endpoint | Purpose |
|---|---|
| `POST /webhook/order-fulfilled` | Day 0 flow — n8n calls this right after order fulfillment |
| `POST /webhook/day7-followup` | Day 7 flow — n8n calls this after its `Wait 7 Days` node |

Both expect `{"order_id": "..."}`.

## n8n workflow

Import `n8n/retention-workflow.json`: Shopify "Order Fulfilled" trigger → call the Day 0 endpoint → `Wait 7 Days` node → call the Day 7 endpoint → log completion.

**Important if you're editing this workflow:** the Day 7 HTTP Request node references the original Shopify trigger node explicitly (`$node["Shopify Order Fulfilled"].json...`) rather than `$json`, because the Day 0 call's response overwrites `$json` for anything downstream. See `DOCUMENTATION.md` for why this matters.

## Observability

Langfuse only — no custom dashboard for this agent (a deliberate choice to keep it lighter than the support agent's Streamlit+Sheets setup). Every LLM call traces through Langfuse; the Analyzer additionally attaches a `recommendation_relevance` score to its trace as a lightweight drift-detection signal.

## Known limitations

See [`DOCUMENTATION.md`](./DOCUMENTATION.md#known-limitations) — most notably, the Day 0 discount code generator produces predictable/guessable codes; the Day 7 win-back path got a randomness fix, the Day 0 one didn't (yet).