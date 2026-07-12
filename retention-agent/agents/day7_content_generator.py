#agents/day7_content_generator.py
from langchain_groq import ChatGroq
from utils.day7_prompts import DAY7_CONTENT_PROMPT
from dotenv import load_dotenv
from langfuse.langchain import CallbackHandler
from tenacity import retry, stop_after_attempt, wait_exponential
import os

load_dotenv()

llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.65)

langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY")
)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def day7_content_generator_node(state):
    discount = state.get("discount")

    prompt = f"""{DAY7_CONTENT_PROMPT}

Strategy: {state.get('strategy', 'No strategy')}
Already reviewed: {state.get('reviewed', False)}
Discount Info: {discount if discount else 'No discount this time'}"""

    response = llm.invoke(prompt, config={"callbacks": [langfuse_handler]})
    return {"email_content": response.content}