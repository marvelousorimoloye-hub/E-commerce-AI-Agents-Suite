# E-commerce AI Agents

A portfolio of three independent AI agent systems, each targeting a specific operational pain point in running an e-commerce business. Built to demonstrate a practical, production-minded approach to combining **LLM agents**, **workflow automation (n8n)**, and **observability (Langfuse)** — not just prompt-and-print demos, but systems with retry logic, human-in-the-loop approval gates, failure isolation, and (where it matters) real async execution.

See [`PROJECT_OVERVIEW.md`](./PROJECT_OVERVIEW.md) for the thesis behind this repo, the challenges hit along the way, current limitations, and where this goes next.

## The three agents

| Agent | Pain point it addresses | Folder |
|---|---|---|
| **Customer Support + Returns Agent** | High ticket volume, slow returns, refund abuse, inconsistent CSAT | [`customer-support-agent/`](./customer-support-agent) |
| **Post-Purchase Retention Agent** | Low repeat-purchase rate, missed upsell opportunities | [`retention-agent/`](./retention-agent) |
| **Smart Inventory & Supplier Coordination Agent** | Stockouts, over-ordering, manual supplier coordination | [`smart-inventory-agent/`](./smart-inventory-agent) |

Each has its own `README.md` (setup/usage) and `DOCUMENTATION.md` (architecture deep-dive).

## Shared architecture patterns

All three agents are built on the same underlying stack, applied slightly differently depending on what each one actually needs:

- **LangGraph** for agent orchestration — explicit state machines rather than free-form agent loops, so decision points (escalate? auto-approve? human sign-off?) are visible in the graph, not buried in prompts.
- **n8n** as the integration/trigger layer — webhooks, scheduling, and cross-service glue (Shopify, Slack, email, Google Sheets) live in n8n, not in Python.
- **Langfuse** for LLM observability — every agent traces its LLM calls; depth varies by agent (see below).
- **FastAPI** as the HTTP interface between n8n and each agent's LangGraph.
- **Retry + fallback logic** (`tenacity`, and in one case a Groq→Gemini LLM fallback) — real API calls fail sometimes, and this repo treats that as a first-class concern rather than an afterthought.

Where the three agents *diverge* is deliberate, not accidental — see `PROJECT_OVERVIEW.md` for why.

## Repo structure

```
ecommerce-ai-agents/
├── README.md                      <- you are here
├── PROJECT_OVERVIEW.md            <- the thesis, challenges, limitations, roadmap
├── .gitignore                     <- top-level; covers .env, __pycache__, *.db, etc.
│
├── customer-support-agent/
│   ├── README.md
│   ├── DOCUMENTATION.md
│   ├── .env.example
│   ├── src/agent.py
│   ├── main.py
│   ├── rag_policy.py
│   ├── ingest_policy_kb.py
│   ├── demo_dashboard.py
│   ├── monitoring_dashboard.py
│   ├── n8n/ai-support-workflow.json
│   └── requirements.txt
│
├── retention-agent/
│   ├── README.md
│   ├── DOCUMENTATION.md
│   ├── .env.example
│   ├── agents/ (analyzer, strategist, content_generator, executor, day7_*)
│   ├── tools/ (inventory, discounts, drift_detection, reviews_mock)
│   ├── utils/ (prompts, day7_prompts)
│   ├── graph.py / day7_graph.py
│   ├── main.py
│   ├── n8n/retention-workflow.json
│   └── requirements.txt
│
└── smart-inventory-agent/
    ├── README.md
    ├── DOCUMENTATION.md
    ├── .env.example
    ├── agents/ (forecast_agent, supplier_agent, approval_agent, llm_utils)
    ├── config/pricing.py
    ├── tools/cost_savings.py
    ├── prompts/agent_prompts.py
    ├── database.py
    ├── orchestrator.py
    ├── webhook_server.py
    ├── email_notifier.py
    ├── n8n/inventory-workflow.json
    └── requirements.txt
```

## Quick start

Each project is independently runnable — clone the whole repo, but `cd` into whichever agent you want and follow that project's own `README.md`. They each have their own `.env`, dependencies, and n8n workflow file.

General shape, for all three:
1. `pip install -r requirements.txt` (with a virtualenv, ideally)
2. Copy `.env.example` → `.env`, fill in real API keys
3. Run the FastAPI server (`uvicorn main:app --reload` or the project's specific entry point — check its README)
4. Import that project's `n8n/*.json` into n8n, wire up credentials, activate

## Status

This is a portfolio/demo project, not a production deployment. Several integrations are intentionally mocked (Shopify, Klaviyo, supplier APIs, review platforms) and some numbers (product pricing, discount logic) use placeholder values flagged clearly in code. See `PROJECT_OVERVIEW.md` → **Limitations** for the honest list.