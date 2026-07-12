#main.py
from orchestrator import run_langgraph_workflow_cli

def run_full_inventory_workflow():
    print("Using LangGraph Orchestrator (CLI mode - blocks on console input for the decision step, same as before).")
    print("For webhook-driven runs (no blocking), use webhook_server.py instead.")
    run_langgraph_workflow_cli()

if __name__ == "__main__":
    run_full_inventory_workflow()