# Project Overview

## The point of this project

E-commerce operations teams spend a disproportionate amount of time on work that's repetitive but still requires judgment: answering the same category of support ticket, deciding whether *this* customer gets a discount, drafting *this* purchase order. That's exactly the zone where AI agents are useful and workflow automation tools like n8n are useful — but the two are rarely combined thoughtfully. Most examples online are either a chatbot wrapped around a single prompt, or an n8n workflow with no real decision-making in it.

This repo is an attempt to build that combination properly, across three genuinely different operational problems:

1. **Customer Support + Returns** — a ticket comes in, gets classified, checked against policy, and either resolved automatically or escalated to a human.
2. **Post-Purchase Retention** — a fulfilled order triggers a sequenced, personalized follow-up campaign (immediate + day-7), instead of a generic "thanks for your order" blast.
3. **Smart Inventory & Supplier Coordination** — sales history feeds a demand forecast, which feeds a purchase-order draft, which a human still has to approve before money moves.

The common thread: **the AI agent does the reasoning and drafting; the workflow layer (n8n) handles triggers, sequencing, and cross-service glue; and a human stays in the loop wherever real money or customer trust is on the line.** None of these are "fully autonomous" by design — that's a deliberate choice, not a limitation to apologize for.

## Why three separate agents, not one big system

Each of these problems has a different risk profile and a different rhythm:
- Support tickets need to resolve in seconds.
- Retention emails run on a multi-day schedule.
- Inventory decisions involve real money and can wait hours for a human sign-off.

Building them as three loosely-coupled systems (each with its own LangGraph, its own FastAPI app, its own n8n workflow) instead of one monolith meant each could be designed around its actual constraints instead of forcing a one-size-fits-all architecture. The tradeoff is some duplicated scaffolding (three retry patterns, three FastAPI apps) — a conscious tradeoff explained more in "Consistency debt" below.

## Challenges encountered

A few things that came up repeatedly enough to be worth naming honestly, since they're the kind of thing that separates a demo from something closer to real engineering:

- **Retry decorators that didn't actually retry.** In multiple agents, `@retry` was wrapping a function that caught its own exceptions internally and returned a fallback — meaning the exception `tenacity` needed to see in order to retry never propagated. This is an easy trap: it *looks* resilient (there's a decorator! there's a try/except!) while doing almost nothing. Found and fixed in the retention agent's node functions and the inventory agent's `safe_node`/`invoke_with_fallback`.
- **Human-in-the-loop inside a webhook.** The inventory agent's original design called Python's `input()` from inside a FastAPI route — which works fine run manually from a terminal, and hangs the entire server the moment it's triggered by a real webhook with no attached console. Fixing this properly meant restructuring the LangGraph to pause via `interrupt_before` and resume via a checkpointer (`SqliteSaver`) across two *separate* HTTP requests, rather than trying to keep one request alive while waiting on a human.
- **Vector index re-embedding on every restart.** Both the support agent's Pinecone-backed policy RAG and the retention agent's product-recommendation lookup initially called `.from_documents()` (which embeds *and* upserts) at import time — meaning every app restart silently duplicated the entire knowledge base in the vector index. Fixing this meant splitting "build the index" (a deliberate, on-demand step) from "query the index" (what actually runs on every request) in both agents.
- **Data loss across async boundaries in n8n.** In the retention workflow, an HTTP Request node's response replaces the working `$json` for everything downstream — so a value like `order_id`, captured at the start of a workflow, can silently disappear by the time a `Wait 7 Days` node's *next* step needs it, because the node in between overwrote it. The fix (referencing the original trigger node explicitly via `$node["..."]`) is simple, but the way it fails silently if you don't know to look for it made it worth calling out.
- **Windows/PowerShell tooling friction.** Testing webhooks from PowerShell instead of bash meant `curl` aliasing to `Invoke-WebRequest` with an entirely different flag syntax, and JSON-quoting escaping rules that broke `curl.exe` invocations in confusing ways. Not a code problem, but a real time sink during testing — documented in each agent's README so it doesn't have to be re-discovered.

## Limitations (honest list)

- **No automated test suite.** None of the three agents currently have unit or integration tests. Everything has been verified manually (curl/PowerShell walkthroughs, console runs). This is the single biggest gap for anyone trying to build on this seriously.
- **Mocked external integrations throughout.** Shopify order/customer data, Klaviyo email sending, review-platform status checks, and supplier APIs are all stubbed with mock functions returning fixed or fake data. This is appropriate for a portfolio demo but means none of the three agents talk to a real store today.
- **Inconsistent observability depth across agents, on purpose but still worth flagging.** The support agent has a Streamlit dashboard backed by Google Sheets *and* Langfuse tracing. The retention agent is Langfuse-only, by choice, to keep it lighter. The inventory agent has Langfuse tracing plus a plain `/metrics` JSON endpoint (forecast accuracy, cost savings), no dashboard. This was a deliberate "match the observability to what the project needs" decision, but it does mean the three READMEs won't feel identical, and a reviewer expecting uniformity should know it's intentional.
- **Placeholder financial data.** The retention agent's discount-code generation for its original (Day 0) path is still predictable/guessable (email prefix + truncated order total, no random component) — the Day 7 win-back path got a fix (`secrets.token_hex`), but the original wasn't retrofitted. The inventory agent's "avoided lost sales" dollar figures depend entirely on a placeholder pricing config (`config/pricing.py`) that needs real catalog prices before those numbers mean anything.
- **No authentication on most webhooks.** Several FastAPI endpoints (`/process_ticket`, `/webhook/order-fulfilled`, `/webhook/inventory`) accept any request with no header/token validation. The support agent's `/ingest` endpoint is the one exception, protected by a shared-secret header. This is fine for local/demo use, not fine for anything internet-facing.
- **No real email-reply parsing.** The inventory agent's approval flow sends clickable Approve/Reject/Modify links (routed through n8n), rather than parsing an actual email reply — a decision documented as a TODO in `orchestrator.py` rather than something silently missing.
- **Forecast accuracy tracking needs time to be useful.** The inventory agent's accuracy metric compares a stored prediction against real sales *after* that date has passed — so a single forecast run has nothing to evaluate yet. It becomes meaningful only after multiple runs across real elapsed time.
- **Consistency debt across the three projects.** Different retry conventions, different Langfuse instrumentation styles (`@observe()` + global client vs. `CallbackHandler` passed per-call), and different file/folder layouts evolved somewhat independently as each agent was built. Functional, but a reviewer reading all three back to back will notice the seams.

## Future direction

Roughly in priority order:

1. **Automated tests.** Even a modest `pytest` suite per agent (mocking the LLM calls) would be the highest-leverage next step — right now, regressions are only caught by manual re-testing.
2. **Real integrations.** Swap the Shopify/Klaviyo/supplier/review-platform mocks for real API calls, gated behind feature flags so the mocked versions stay available for local dev/demo.
3. **Consistent auth.** Apply the shared-secret header pattern (already used for the support agent's `/ingest`) across all inbound webhooks.
4. **Close the known security gaps.** Fix the guessable discount code in the retention agent's original (non-day7) path; add real pricing data to the inventory agent's cost-savings estimate.
5. **Unify observability conventions.** Pick one Langfuse instrumentation pattern and apply it everywhere, rather than three variations that happened to evolve independently.
6. **Real email-reply parsing** for the inventory approval flow, replacing the current link-click approach.
7. **CI pipeline** (lint + test) via GitHub Actions, so the "portfolio repo" claim is backed by something that actually runs on every push.
8. **Containerization** — a `Dockerfile` per agent, so the whole portfolio can be spun up with `docker compose` rather than three separately-managed virtualenvs.