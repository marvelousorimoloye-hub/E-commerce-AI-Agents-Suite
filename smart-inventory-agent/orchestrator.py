#orchestrator.py
import os
import uuid
import sqlite3
from pathlib import Path
from datetime import datetime
from typing import TypedDict, Annotated
import operator

from langgraph.graph import StateGraph, END
from langgraph.checkpoint.sqlite import SqliteSaver
from dotenv import load_dotenv

from agents.forecast_agent import forecast_all_products
from agents.supplier_agent import process_supplier_recommendations
from agents.approval_agent import generate_approval_summary
from database import init_db, save_human_decision
from email_notifier import send_approval_email

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


class AgentState(TypedDict):
    messages: Annotated[list, operator.add]
    forecast_done: bool
    supplier_done: bool
    approval_summary: str | None
    human_approval: str | None
    decision_notes: str | None
    final_status: str | None
    error: str | None


# ==================== NODES ====================

def forecast_node(state):
    print("[1/3] Running Demand Forecast...")
    summary_df, failed = forecast_all_products(periods=30)
    if summary_df.empty:
        return {
            "forecast_done": False,
            "error": f"Forecast failed for all products: {failed}",
        }
    return {"forecast_done": True, "error": None}


def decide_after_forecast(state):
    """Previously the graph ran forecast -> supplier -> approval
    unconditionally regardless of whether forecast actually produced
    anything - each downstream step just printed its own error and
    returned, while the graph kept going anyway."""
    return "failed" if state.get("error") else "supplier"


def supplier_node(state):
    print("[2/3] Generating Purchase Orders...")
    po_list = process_supplier_recommendations()
    if po_list is None:
        return {
            "supplier_done": False,
            "error": "Supplier agent failed - no forecast report available.",
        }
    return {"supplier_done": True, "error": None}


def decide_after_supplier(state):
    return "failed" if state.get("error") else "send_approval_request"


def failed_node(state):
    print(f"Workflow stopped due to an earlier failure: {state.get('error')}")
    return {"final_status": "failed"}


def send_approval_request_node(state, config):
    """
    Generates and emails the approval summary. The graph is compiled with
    interrupt_before=['record_decision'], so execution pauses right after
    this node returns - it does NOT block waiting for a decision. A
    separate call to resume_inventory_workflow() (triggered by the
    /webhook/decision endpoint, from a completely different HTTP request)
    is what continues execution past this point.
    """
    print("[3/3] Generating Approval Summary...")
    owner_summary = generate_approval_summary()
    if owner_summary is None:
        return {"error": "Approval agent failed - no forecast report available."}

    recipient = os.getenv("RECIPIENT_EMAIL")
    thread_id = config["configurable"]["thread_id"]
    if recipient:
        send_approval_email(owner_summary, recipient, thread_id=thread_id)
    else:
        print("No RECIPIENT_EMAIL set in .env - skipping email notification.")

    return {"approval_summary": owner_summary, "error": None}


def record_decision_node(state):
    """
    Only runs after the graph has been resumed with human_approval already
    injected into state via update_state(). This replaces the old
    approval_node's input() call, which blocked the entire FastAPI process
    when triggered from a webhook instead of a real terminal.
    """
    decision = state.get("human_approval")
    notes = state.get("decision_notes")

    if not decision:
        print("record_decision_node reached with no human_approval set - treating as pending.")
        return {"final_status": "pending"}

    save_human_decision(decision, notes, total_units=0)
    print(f"Decision recorded: {decision.upper()}")
    return {"final_status": decision}


def decide_next(state):
    if state.get("human_approval") in ("approve", "reject"):
        return END
    if state.get("human_approval") == "modify":
        return "forecast"  # loop back and regenerate
    return END


# ==================== BUILD GRAPH ====================
workflow = StateGraph(AgentState)
workflow.add_node("forecast", forecast_node)
workflow.add_node("supplier", supplier_node)
workflow.add_node("send_approval_request", send_approval_request_node)
workflow.add_node("record_decision", record_decision_node)
workflow.add_node("failed", failed_node)

workflow.set_entry_point("forecast")
workflow.add_conditional_edges("forecast", decide_after_forecast, {
    "supplier": "supplier",
    "failed": "failed",
})
workflow.add_conditional_edges("supplier", decide_after_supplier, {
    "send_approval_request": "send_approval_request",
    "failed": "failed",
})
workflow.add_edge("send_approval_request", "record_decision")
workflow.add_conditional_edges("record_decision", decide_next)
workflow.add_edge("failed", END)

# Persistent checkpointer (same SqliteSaver pattern as the support agent)
# so a run can pause after send_approval_request and be resumed later -
# potentially from a completely separate process - once a human decision
# arrives, instead of the graph having to stay "open" on a blocked thread.
db_connection = sqlite3.connect(str(BASE_DIR / "inventory_checkpoint.db"), check_same_thread=False)
memory = SqliteSaver(db_connection)

app = workflow.compile(checkpointer=memory, interrupt_before=["record_decision"])


# ==================== ENTRY POINTS ====================

def start_inventory_workflow(thread_id: str = None):
    """
    Starts (or restarts) a workflow run. Runs forecast -> supplier ->
    send_approval_request, then pauses (interrupted before
    record_decision) and returns immediately - it does not wait for a
    human decision.

    Returns (thread_id, result_state). Hand thread_id back to whoever/
    whatever will eventually call resume_inventory_workflow().
    """
    init_db()
    thread_id = thread_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    print(f"\nSmart Inventory Agent Started - {datetime.now()} (thread_id={thread_id})\n")

    result = app.invoke({
        "messages": [],
        "forecast_done": False,
        "supplier_done": False,
        "approval_summary": None,
        "human_approval": None,
        "decision_notes": None,
        "final_status": None,
        "error": None,
    }, config=config)

    return thread_id, result


def resume_inventory_workflow(thread_id: str, decision: str, notes: str = None):
    """
    Resumes a previously-started run that's paused waiting on a human
    decision. Injects the decision into the checkpointed state, then
    continues execution past record_decision.

    Note on "modify": this loops back to forecast and runs the whole
    pipeline again within this same call, pausing again before the next
    record_decision - so a "modify" response may take as long as a fresh
    run before returning.
    """
    config = {"configurable": {"thread_id": thread_id}}
    app.update_state(config, {"human_approval": decision, "decision_notes": notes})
    return app.invoke(None, config=config)


# ==================== CLI (unchanged behavior for local use) ====================

def run_langgraph_workflow_cli():
    """
    Direct console entry point (python orchestrator.py). Still uses
    input() for the decision step - fine here since a real terminal is
    attached. The webhook path (webhook_server.py) uses
    start_inventory_workflow / resume_inventory_workflow instead, which
    never call input() and never block the server process.
    """
    thread_id, result = start_inventory_workflow()

    if result.get("error"):
        print(f"Workflow stopped: {result['error']}")
        return result

    print("\nApproval summary generated and (if configured) emailed.")
    print("Waiting for your decision in console...")
    print("Type: approve | reject | modify")
    decision = input("Your decision: ").strip().lower()
    notes = input("Notes (optional): ").strip()

    result = resume_inventory_workflow(thread_id, decision, notes)
    print("\nWorkflow Completed!")
    return result


if __name__ == "__main__":
    run_langgraph_workflow_cli()