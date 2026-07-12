#graph.py
from typing import Optional, TypedDict

from agents.analyzer import analyzer_node
from agents.strategist import strategist_node
from agents.content_generator import content_generator_node
from agents.executor import executor_node
from dotenv import load_dotenv
import os
from langgraph.graph import StateGraph, END
from langfuse.langchain import CallbackHandler


load_dotenv()

# Langfuse for tracing
langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
)


# total=False makes every key optional, since state is filled in
# progressively as it moves through the graph. TypedDict does not support
# default values in the class body (e.g. `error: str = None`) - that raises
# a TypeError at import time, not at runtime, so it was breaking before the
# graph could even be built.
class AgentState(TypedDict, total=False):
    order_data: dict
    customer_history: dict
    analysis: str
    drift_detected: Optional[bool]
    relevance_score: Optional[float]
    strategy: str
    discount: dict
    email_content: str
    execution_status: str
    error: Optional[str]


def safe_node(node_func, state):
    """
    Single failure boundary for each node, run after that node's own
    @retry has already been exhausted. NOTE: this function itself is not
    wrapped in @retry - it catches exceptions internally and returns state
    rather than re-raising, so a retry decorator here would never actually
    fire (tenacity only retries on a raised exception). Retry logic lives
    in the individual node functions (analyzer_node, strategist_node, etc.)
    where the LLM call happens.
    """
    try:
        return node_func(state)
    except Exception as e:
        print(f"Node error: {e}")
        state["error"] = str(e)
        return state


def build_graph():
    workflow = StateGraph(AgentState)

    workflow.add_node("analyzer", lambda s: safe_node(analyzer_node, s))
    workflow.add_node("strategist", lambda s: safe_node(strategist_node, s))
    workflow.add_node("content_generator", lambda s: safe_node(content_generator_node, s))
    workflow.add_node("executor", lambda s: safe_node(executor_node, s))

    workflow.set_entry_point("analyzer")
    workflow.add_edge("analyzer", "strategist")
    workflow.add_edge("strategist", "content_generator")
    workflow.add_edge("content_generator", "executor")
    workflow.add_edge("executor", END)

    return workflow.compile()


if __name__ == "__main__":
    graph = build_graph()
    print("✅ Resilient LangGraph with Langfuse tracing ready")