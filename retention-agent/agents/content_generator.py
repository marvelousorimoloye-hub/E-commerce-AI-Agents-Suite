#agents/content_generator.py
from langchain_groq import ChatGroq
from utils.prompts import CONTENT_PROMPT
from tools.inventory import get_complementary_products
from dotenv import load_dotenv
from langfuse.langchain import CallbackHandler
from tenacity import retry, stop_after_attempt, wait_exponential
import os

load_dotenv()

llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.65)

# Langfuse tracing
langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY")
)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def content_generator_node(state):
    """
    llm.invoke() runs outside any try/except so @retry can actually catch
    and retry a real failure, rather than the exception being swallowed
    and a fallback returned immediately on the first attempt.
    """
    bought = state["order_data"].get("products", [])
    complements = get_complementary_products(bought)
    discount = state.get("discount")  # From strategist

    prompt = f"""{CONTENT_PROMPT}

Strategy: {state.get('strategy', 'No strategy')}
Bought: {bought}
Recommendations: {complements}
Discount Info: {discount if discount else 'No discount this time'}"""

    response = llm.invoke(
        prompt,
        config={"callbacks": [langfuse_handler]}
    )

    return {"email_content": response.content}