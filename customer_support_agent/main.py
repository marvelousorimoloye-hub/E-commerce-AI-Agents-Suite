from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from src.agent import agent
from ingest_policy_kb import build_index
import uvicorn
import os
import traceback

app = FastAPI(title="AI Customer Support Agent")

# Simple shared-secret guard for the ingestion webhook. Set this in your
# .env / n8n credential and pass it as a header: X-Ingest-Token
INGEST_TOKEN = os.getenv("INGEST_WEBHOOK_TOKEN")


@app.post("/process_ticket")
async def process_ticket(request: Request):
    initial_state = {}
    try:
        data = await request.json()
        payload = data.get("body", data)

        initial_state = {
            "ticket_id": payload.get("ticket_id") or "UNKNOWN",
            "message": payload.get("message", ""),
            "order_id": payload.get("order_id"),
            "customer_email": payload.get("customer_email")
        }

        print(f"DEBUG: Initial State = {initial_state}")

        config = {"configurable": {"thread_id": initial_state["ticket_id"]}}

        result = agent.invoke(initial_state, config=config)
        return result

    except Exception as e:
        error_trace = traceback.format_exc()
        print("=== FULL ERROR TRACE ===")
        print(error_trace)
        print("========================")
        return JSONResponse(
            status_code=500,
            content={
                "error": "Internal processing error",
                "message": "Our system encountered an issue. The ticket has been escalated to a human agent.",
                "ticket_id": initial_state.get("ticket_id", "UNKNOWN"),
                "escalate": True,
            },
        )


@app.post("/ingest")
async def ingest_knowledge_base(request: Request):
    """
    Webhook endpoint for n8n (or a CI job) to trigger a re-ingestion of the
    Pinecone policy knowledge base - e.g. wired to "on KB doc updated" in
    your automation flow, keeping the whole repo's workflow-automation
    theme consistent even for internal maintenance tasks.

    Expects header: X-Ingest-Token: <INGEST_WEBHOOK_TOKEN>
    Optional JSON body: {"reset": true}  (defaults to true - clears the
    namespace before re-upserting so repeated triggers don't duplicate data)
    """
    token = request.headers.get("X-Ingest-Token")
    if not INGEST_TOKEN or token != INGEST_TOKEN:
        return JSONResponse(status_code=401, content={"error": "Unauthorized"})

    try:
        body = await request.json() if await request.body() else {}
    except Exception:
        body = {}

    reset = body.get("reset", True)

    try:
        summary = build_index(reset=reset)
        return summary
    except Exception as e:
        error_trace = traceback.format_exc()
        print("=== INGESTION ERROR ===")
        print(error_trace)
        print("========================")
        return JSONResponse(
            status_code=500,
            content={"error": "Ingestion failed", "detail": str(e)},
        )


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)