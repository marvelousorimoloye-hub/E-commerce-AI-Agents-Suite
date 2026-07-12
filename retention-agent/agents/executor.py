#agents.executor.py
from tools.klaviyo_mock import send_email
from langfuse.langchain import CallbackHandler
from dotenv import load_dotenv
import os

load_dotenv()

langfuse_handler = CallbackHandler(
    public_key=os.getenv("LANGFUSE_PUBLIC_KEY"),
    secret_key=os.getenv("LANGFUSE_SECRET_KEY")
)

def executor_node(state):
    try:
        email_data = {
            "email": state["order_data"]["email"],
            "subject": "Thank you for your order!",
            "content": state["email_content"],
            "discount": state.get("discount")
        }
        
        result = send_email(email_data)
        return {
            "execution_status": result["status"],
            "discount_applied": bool(state.get("discount"))
        }
    except Exception as e:
        print(f"Executor Error: {e}")
        return {"execution_status": "failed", "error": str(e)}