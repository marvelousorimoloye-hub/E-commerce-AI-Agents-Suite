#agents/day7_strategist.py
from langchain_groq import ChatGroq
from utils.day7_prompts import DAY7_STRATEGIST_PROMPT
from dotenv import load_dotenv
from langfuse.langchain import CallbackHandler
from tenacity import retry, stop_after_attempt, wait_exponential
from tools.discounts import generate_winback_discount
import os

load_dotenv()

llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.2)

langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY")
)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def day7_strategist_node(state):
    prompt = (
        f"{DAY7_STRATEGIST_PROMPT}\n\n"
        f"Analysis: {state['analysis']}\n"
        f"Already reviewed: {state.get('reviewed', False)}"
    )
    response = llm.invoke(prompt, config={"callbacks": [langfuse_handler]})

    strategy_text = response.content
    discount = None
    # Only attach a win-back incentive if the strategy explicitly calls for
    # one - a plain review request shouldn't always carry a discount.
    if any(term in strategy_text.lower() for term in ["win-back", "winback", "discount offer"]):
        discount = generate_winback_discount(
            state["order_data"]["email"],
            state["order_data"]["total"]
        )

    return {"strategy": strategy_text, "discount": discount}