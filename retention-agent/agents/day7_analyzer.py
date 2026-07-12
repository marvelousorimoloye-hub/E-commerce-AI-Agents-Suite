#agents/day7_analyzer.py
from langchain_groq import ChatGroq
from utils.day7_prompts import DAY7_ANALYZER_PROMPT
from tools.reviews_mock import has_left_review
from dotenv import load_dotenv
from langfuse.langchain import CallbackHandler
from tenacity import retry, stop_after_attempt, wait_exponential
import os

load_dotenv()

llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.3)

langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY")
)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=10))
def day7_analyzer_node(state):
    order = state["order_data"]
    history = state["customer_history"]
    reviewed = has_left_review(order.get("order_id"))

    prompt = DAY7_ANALYZER_PROMPT.format(
        order=order,
        history=history,
        reviewed=reviewed
    )

    response = llm.invoke(prompt, config={"callbacks": [langfuse_handler]})
    return {"analysis": response.content, "reviewed": reviewed}