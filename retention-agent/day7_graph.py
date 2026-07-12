#day7_graph.py
from typing import Optional, TypedDict

from agents.day7_analyzer import day7_analyzer_node
from agents.day7_strategist import day7_strategist_node
from agents.day7_content_generator import day7_content_generator_node
from agents.executor import executor_node  # reused as-is - sending the email works the same regardless of which flow generated it
from dotenv import load_dotenv
import os
from langgraph.graph import StateGraph, END
from langfuse.langchain import CallbackHandler

load_dotenv()

langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
)


class Day7AgentState(TypedDict, total=False):
    order_data: dict
    customer_history: dict
    reviewed: Optional[bool]
    analysis: str
    strategy: str
    discount: dict
    email_content: str
    execution_status: str
    error: Optional[str]


def safe_node(node_func, state):
    """
    Same failure-boundary pattern as graph.py's safe_node: catches a node's
    fully-retried failure and lets the graph degrade gracefully instead of
    crashing. Not wrapped in @retry itself, for the same reason noted in
    graph.py - it swallows exceptions internally, so a retry decorator here
    would never actually fire.
    """
    try:
        return node_func(state)
    except Exception as e:
        print(f"Day7 node error: {e}")
        state["error"] = str(e)
        return state


def build_day7_graph():
    workflow = StateGraph(Day7AgentState)

    workflow.add_node("day7_analyzer", lambda s: safe_node(day7_analyzer_node, s))
    workflow.add_node("day7_strategist", lambda s: safe_node(day7_strategist_node, s))
    workflow.add_node("day7_content_generator", lambda s: safe_node(day7_content_generator_node, s))
    workflow.add_node("executor", lambda s: safe_node(executor_node, s))

    workflow.set_entry_point("day7_analyzer")
    workflow.add_edge("day7_analyzer", "day7_strategist")
    workflow.add_edge("day7_strategist", "day7_content_generator")
    workflow.add_edge("day7_content_generator", "executor")
    workflow.add_edge("executor", END)

    return workflow.compile()


if __name__ == "__main__":
    graph = build_day7_graph()
    print("✅ Day 7 retention graph ready")