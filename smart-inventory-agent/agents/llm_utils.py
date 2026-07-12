#agents/llm_utils.py
import os
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langchain_google_genai import ChatGoogleGenerativeAI
from langfuse.langchain import CallbackHandler
from tenacity import retry, stop_after_attempt, wait_exponential

load_dotenv()

# This agent previously had zero Langfuse instrumentation, unlike the
# support and retention agents - both LLM call sites (supplier PO
# drafting, approval summaries) were completely untraced.
langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY"),
)


def get_llm(model="groq"):
    if model == "groq":
        return ChatGroq(
            model="openai/gpt-oss-120b",   # OpenAI's high-capability open-weight flagship model on Groq
            temperature=0.1,
            max_tokens=2048,
        )
    else:  # Gemini 2.5 Flash as fallback
        return ChatGoogleGenerativeAI(
            model="gemini-2.5-flash",
            temperature=0.1,
            max_tokens=2048,
        )


@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=2, max=8))
def _invoke_groq(messages, run_name=None):
    config = {"callbacks": [langfuse_handler]}
    if run_name:
        config["run_name"] = run_name
    return get_llm("groq").invoke(messages, config=config).content


@retry(stop=stop_after_attempt(2), wait=wait_exponential(multiplier=1, min=2, max=8))
def _invoke_gemini(messages, run_name=None):
    config = {"callbacks": [langfuse_handler]}
    if run_name:
        config["run_name"] = run_name
    return get_llm("gemini").invoke(messages, config=config).content


def invoke_with_fallback(prompt: str, system_prompt: str = "", run_name: str = None):
    """
    Tries Groq (retried) first, then Gemini (also retried) on failure.
    run_name (optional) labels the resulting Langfuse trace so supplier
    POs and approval summaries are distinguishable in the dashboard,
    instead of appearing as identical unnamed generations.
    """
    messages = [
        ("system", system_prompt),
        ("human", prompt)
    ]

    try:
        return _invoke_groq(messages, run_name=run_name)
    except Exception as e:
        print(f"Groq failed after retries: {e}. Using Gemini fallback...")
        try:
            return _invoke_gemini(messages, run_name=run_name)
        except Exception as e2:
            return f"Both LLMs failed: {str(e2)}"