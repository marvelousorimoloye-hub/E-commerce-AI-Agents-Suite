#agents/strategist.py
from langchain_groq import ChatGroq
from utils.prompts import STRATEGIST_PROMPT
from dotenv import load_dotenv
from langfuse.langchain import CallbackHandler
from tenacity import retry, stop_after_attempt, wait_exponential
from tools.discounts import generate_discount
import os

load_dotenv()

llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.2)

langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY")
)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def strategist_node(state):
    """
    llm.invoke() runs outside any try/except so a real failure propagates
    and @retry gets a chance to retry it, instead of being swallowed and
    silently replaced with a fallback on the first attempt.
    """
    prompt = f"{STRATEGIST_PROMPT}\n\nAnalysis: {state['analysis']}"
    response = llm.invoke(prompt, config={"callbacks": [langfuse_handler]})

    strategy_text = response.content
    discount = None
    if any(word in strategy_text.lower() for word in ["upsell", "loyalty", "discount", "offer"]):
        discount = generate_discount(
            state["order_data"]["email"],
            state["order_data"]["total"]
        )

    return {"strategy": strategy_text, "discount": discount}