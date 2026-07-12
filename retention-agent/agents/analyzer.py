#agents/analyzer.py
from langchain_groq import ChatGroq
from utils.prompts import ANALYZER_PROMPT
from tools.inventory import get_complementary_products
from tools.drift_detection import check_drift
from dotenv import load_dotenv
from langfuse import Langfuse
from langfuse.langchain import CallbackHandler
from tenacity import retry, stop_after_attempt, wait_exponential
import os

load_dotenv()

llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.3)

langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY")
)

# Separate client (not the CallbackHandler) used specifically to attach a
# custom score to the trace after the LLM call completes.
langfuse_client = Langfuse(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY")
)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=10))
def analyzer_node(state):
    order = state["order_data"]
    history = state["customer_history"]
    bought = order.get("products", [])
    complements = get_complementary_products(bought)

    drifted, relevance_score, drift_reason = check_drift(bought, complements)
    if drifted:
        print(f"WARNING: Recommendation drift detected: {drift_reason}")

    prompt = ANALYZER_PROMPT.format(
        order=order,
        history=history,
        complements=complements
    )

    response = llm.invoke(prompt, config={"callbacks": [langfuse_handler]})

    # Attach the relevance score to this call's Langfuse trace so it's
    # visible in the dashboard next to the generation itself, not just in
    # server logs. Wrapped defensively: the exact method for retrieving the
    # active trace id can vary across langfuse-sdk versions - if this
    # fails, the score just isn't logged; it never blocks the real response.
    try:
        trace_id = langfuse_handler.get_trace_id()
        if trace_id:
            langfuse_client.score(
                trace_id=trace_id,
                name="recommendation_relevance",
                value=relevance_score,
                comment=drift_reason,
            )
    except Exception as e:
        print(f"Langfuse scoring skipped: {e}")

    return {
        "analysis": response.content,
        "drift_detected": drifted,
        "relevance_score": relevance_score,
    }