#webhook_server.py
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel
from typing import Optional
import uvicorn
import os
from datetime import datetime
from orchestrator import start_inventory_workflow, resume_inventory_workflow
from database import get_forecast_accuracy_report, get_total_avoided_lost_sales
import traceback

app = FastAPI(
    title="Smart Inventory & Supplier Coordination Agent",
    description="n8n webhook endpoints for the daily inventory workflow"
)

# Set DEBUG_MODE=true in .env only for local debugging - error responses
# include a truncated stack trace when this is on. Leave it off (default)
# anywhere the webhook might be reachable outside your own machine, since
# stack traces can leak internal file paths.
DEBUG_MODE = os.getenv("DEBUG_MODE", "false").lower() == "true"


class DecisionPayload(BaseModel):
    thread_id: str
    decision: str  # approve | reject | modify
    notes: Optional[str] = None


@app.post("/webhook/inventory")
async def inventory_webhook(request: Request):
    """
    Triggered by n8n (daily schedule or low-stock alert). Runs forecast ->
    supplier -> approval-request, then returns immediately once the
    approval summary has been generated and emailed - it does NOT wait for
    a human decision anymore (the old version called input() here, which
    would hang indefinitely since a webhook request has no attached
    terminal). The response includes a thread_id; call /webhook/decision
    with that thread_id once approve/reject/modify is known.
    """
    try:
        payload = await request.json()
        print(f"[{datetime.now()}] Webhook received from n8n")
        print(f"Payload: {payload}")

        requested_thread_id = payload.get("thread_id")

        # Prophet fitting + LLM calls are blocking/CPU-bound. Running them
        # in a threadpool keeps the async event loop free for other
        # requests (like /health) instead of the whole server stalling on
        # this one call, which is what happened with the previous
        # synchronous call inside an async route.
        thread_id, result = await run_in_threadpool(start_inventory_workflow, requested_thread_id)

        if result.get("error"):
            return JSONResponse({
                "status": "error",
                "thread_id": thread_id,
                "message": result["error"],
                "timestamp": str(datetime.now()),
            }, status_code=500)

        return JSONResponse({
            "status": "awaiting_approval",
            "thread_id": thread_id,
            "message": "Forecast and approval summary generated. Awaiting human decision.",
            "approval_summary": result.get("approval_summary"),
            "timestamp": str(datetime.now()),
        })

    except Exception as e:
        error_trace = traceback.format_exc()
        print(f"Webhook Error: {e}")
        body = {"status": "error", "message": str(e)}
        if DEBUG_MODE:
            body["trace"] = error_trace[:500]
        return JSONResponse(body, status_code=500)


@app.post("/webhook/decision")
async def decision_webhook(payload: DecisionPayload):
    """
    Resumes a paused workflow run with a human decision. This is the piece
    that replaces console input() - a decision now arrives as its own
    request, whenever it's actually made (e.g. from a button in an email,
    a Slack action, or a simple form), instead of the server hanging until
    someone types into a terminal no webhook call ever has access to.
    """
    try:
        if payload.decision not in ("approve", "reject", "modify"):
            return JSONResponse(
                {"status": "error", "message": "decision must be one of: approve, reject, modify"},
                status_code=400,
            )

        result = await run_in_threadpool(
            resume_inventory_workflow, payload.thread_id, payload.decision, payload.notes
        )

        # "modify" loops back through forecast/supplier/approval and
        # pauses again before the next decision; approve/reject reach END.
        status = (
            "awaiting_approval"
            if result.get("human_approval") is None and result.get("approval_summary")
            else "completed"
        )

        return JSONResponse({
            "status": status,
            "thread_id": payload.thread_id,
            "final_status": result.get("final_status"),
            "approval_summary": result.get("approval_summary"),
            "timestamp": str(datetime.now()),
        })

    except Exception as e:
        error_trace = traceback.format_exc()
        print(f"Decision webhook error: {e}")
        body = {"status": "error", "message": str(e)}
        if DEBUG_MODE:
            body["trace"] = error_trace[:500]
        return JSONResponse(body, status_code=500)


@app.get("/metrics")
async def metrics(lookback_days: int = 30):
    """
    Lightweight observability endpoint - forecast accuracy (MAPE) and
    estimated avoided-lost-sales $ over the given lookback window. Kept as
    a plain JSON endpoint rather than a full dashboard, consistent with
    how observability was scoped for the retention agent (Langfuse for
    trace-level detail, no separate UI built specifically for this).
    """
    return {
        "forecast_accuracy": get_forecast_accuracy_report(lookback_days=lookback_days),
        "avoided_lost_sales": get_total_avoided_lost_sales(lookback_days=lookback_days),
    }


@app.get("/health")
async def health_check():
    """Simple health check for n8n / monitoring"""
    return {
        "status": "healthy",
        "service": "smart-inventory-agent",
        "timestamp": str(datetime.now())
    }


if __name__ == "__main__":
    print("Starting Smart Inventory Webhook Server...")
    print("Inventory webhook : http://localhost:8000/webhook/inventory")
    print("Decision webhook  : http://localhost:8000/webhook/decision")
    print("Health URL        : http://localhost:8000/health")
    uvicorn.run(app, host="0.0.0.0", port=8000)