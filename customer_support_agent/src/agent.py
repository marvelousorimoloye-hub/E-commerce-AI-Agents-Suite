#agent.py
import json
import logging
import os
from datetime import datetime
from typing import Optional, TypedDict
import sqlite3
from langgraph.checkpoint.sqlite import SqliteSaver

import httpx
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from langfuse import Langfuse, observe
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, StateGraph
from tenacity import retry, stop_after_attempt, wait_exponential

# RAG import
try:
    from rag_policy import query_knowledge_base
except ImportError:
    def query_knowledge_base(query: str) -> str:
        return "Standard e-commerce return window is 30 days. Damaged items receive full refunds."

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

load_dotenv()
langfuse = Langfuse()
llm = ChatGroq(model="llama-3.3-70b-versatile", temperature=0.1)


class AgentState(TypedDict):
    ticket_id: str
    message: str
    order_id: Optional[str]
    customer_email: Optional[str]
    order_data: Optional[dict]
    category: str
    sentiment: str
    urgency: str
    decision: str
    reason: str
    response: str
    escalate: bool
    label_url: Optional[str]
    customer_history: Optional[list]
    conversation_history: list   # Multi-turn memory


# ==================== CONFIG ====================
USE_REAL_SHIPPO = os.getenv("USE_REAL_SHIPPO", "false").lower() == "true"


def fetch_order_data(state: AgentState):
    """Preserve all input fields - FIXED"""
    ticket_id = state.get("ticket_id") or "UNKNOWN"
    order_id = state.get("order_id")

    print(f"🔍 [fetch_order_data] INPUT  → Ticket: {ticket_id}, Order: {order_id}")

    return {
        "ticket_id": ticket_id,
        "order_data": {"total_price": "129.99"},
        "customer_email": "blaiseflammeur1@gmail.com",
    }


# ==================== CUSTOMER MEMORY (Long-term) ====================
def get_customer_memory(state: AgentState):
    """Load or create long-term customer profile memory"""
    customer_email = state.get("customer_email")
    if not customer_email:
        return state

    print(f"📋 [Customer Memory] Loading profile for: {customer_email}")

    if "customer_history" not in state or state["customer_history"] is None:
        state["customer_history"] = []

    state["customer_history"].append({
        "ticket_id": state.get("ticket_id"),
        "order_id": state.get("order_id"),
        "timestamp": datetime.now().isoformat()
    })

    if len(state["customer_history"]) > 5:
        state["customer_history"] = state["customer_history"][-5:]

    return state


# ==================== CONVERSATION HISTORY ====================
def update_conversation_history(state: AgentState):
    """Maintain conversation history for multi-turn support"""
    if "conversation_history" not in state:
        state["conversation_history"] = []
    
    state["conversation_history"].append({
        "role": "user",
        "content": state["message"],
        "timestamp": datetime.now().isoformat()
    })
    
    if len(state["conversation_history"]) > 10:
        state["conversation_history"] = state["conversation_history"][-10:]
    
    return state


# ==================== CLASSIFIER ====================
@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
@observe()
def classifier(state: AgentState):
    logger.info(f"CLASSIFIER - Processing ticket {state.get('ticket_id')}")
    logger.info(f"Message: {state.get('message', '')[:200]}...")

    prompt = f"""You are an expert customer support triaging assistant. 

Message: {state['message']}

Return ONLY valid JSON:
{{"category": "return|refund|exchange|complaint|other", "sentiment": "positive|neutral|negative|angry", "urgency": "low|medium|high"}}"""

    result = llm.invoke(prompt)
    try:
        content = result.content.strip()
        if content.startswith("```json"):
            content = content.split("```json")[1].split("```")[0].strip()
        data = json.loads(content)
        return {
            "category": data.get("category", "return"),
            "sentiment": data.get("sentiment", "negative"),
            "urgency": data.get("urgency", "medium"),
        }
    except Exception as e:
        logger.error(f"Classifier parse error: {e}")
        return {"category": "return", "sentiment": "negative", "urgency": "medium"}


# ==================== KNOWLEDGE / FAQ RESPONSE ====================
@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
@observe()
def knowledge_response(state: AgentState):
    """Dedicated agent for FAQs and general inquiries"""
    logger.info(f"KNOWLEDGE_RESPONSE - Processing ticket {state.get('ticket_id')}")

    history_text = "\n".join([f"User: {msg['content']}" for msg in state.get("conversation_history", [])[-5:]])

    rag_context = query_knowledge_base(state['message'])

    prompt = f"""You are a friendly and knowledgeable customer support agent.

Previous Conversation:
{history_text}

Relevant Knowledge:
{rag_context}

Customer Question: {state['message']}

Give a helpful, accurate, and natural response. Keep it under 160 words."""

    result = llm.invoke(prompt)
    state['response'] = result.content.strip()
    state['decision'] = "faq_answered"
    return state


# ==================== POLICY DECISION ====================
@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
@observe()
def policy_decision(state: AgentState):
    logger.info(f"POLICY_DECISION - Processing ticket {state.get('ticket_id')}")

    order_value = state.get("order_data", {}).get("total_price", "unknown")
    history_text = "\n".join([f"User: {msg['content']}" for msg in state.get("conversation_history", [])[:-1]])

    rag_context = query_knowledge_base(f"""
    Customer message: {state['message']}
    Category: {state.get('category')}
    Sentiment: {state.get('sentiment')}
    Urgency: {state.get('urgency')}
    Order Value: ${order_value}
    Previous messages: {history_text}
    """)

    prompt = f"""You are a strict but fair e-commerce returns agent.

Order Value: ${order_value}
Current Message: {state['message']}
Category: {state.get('category')}
Sentiment: {state.get('sentiment')}
Urgency: {state.get('urgency')}

Relevant Policy Context:
{rag_context}

Conversation History:
{history_text}

Decide exactly one:
- auto_approve
- generate_label
- exchange
- deny
- escalate

Return ONLY valid JSON:
{{"decision": "...", "reason": "short clear reason"}}

Output:"""

    result = llm.invoke(prompt)
    try:
        content = result.content.strip()
        if content.startswith("```json"):
            content = content.split("```json")[1].split("```")[0].strip()
        data = json.loads(content)

        decision = data.get("decision", "escalate")
        reason = data.get("reason", "Policy evaluation completed")
        return {"decision": decision, "reason": reason, "escalate": decision == "escalate"}
    except Exception as e:
        logger.error(f"Policy decision parse error: {e}")
        return {
            "decision": "escalate",
            "reason": "System error - escalated for safety",
            "escalate": True,
        }


# ==================== LABEL GENERATION ====================
@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
def generate_label(state: AgentState):
    logger.info(f"GENERATE_LABEL - Processing ticket {state.get('ticket_id')}")

    if state.get("decision") != "generate_label":
        return {"label_url": None}

    if USE_REAL_SHIPPO:
        label_url = "https://shippo-real-label.example.com/demo.pdf"
    else:
        label_url = f"https://demo.returnlabels.com/{state.get('ticket_id')}-return-label.pdf"

    current_reason = state.get("reason", "")
    new_reason = f"{current_reason} | Prepaid return label generated".strip(" | ")

    return {"label_url": label_url, "reason": new_reason}


# ==================== RESPONSE GENERATOR ====================
@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
@observe()
def response_generator(state: AgentState):
    logger.info(f"RESPONSE_GENERATOR - Processing ticket {state.get('ticket_id')}")

    history_text = "\n".join([f"User: {msg['content']}" for msg in state.get("conversation_history", [])])
    label_url = state.get("label_url")
    label_text = f"\n\n📦 **Your prepaid return shipping label is ready!**\nDownload here: {label_url}" if label_url else ""

    prompt = f"""You are a helpful, professional, and empathetic customer support specialist.

Previous Conversation:
{history_text}

Decision: {state.get('decision')}
Reason: {state.get('reason')}

Customer Message: {state['message']}

{label_text}

Write a natural, warm and clear reply. Keep it under 160 words."""

    result = llm.invoke(prompt)
    state['response'] = result.content.strip()
    return {"response": state['response']}


# ==================== ROUTING LOGIC ====================
def route_after_classifier(state: AgentState):
    """Route based on category"""
    category = state.get("category", "other").lower()
    if category in ["return", "refund", "exchange"]:
        return "policy_decision"
    else:
        return "knowledge_response"


def decide_after_policy(state: AgentState):
    if state.get("decision") == "generate_label":
        return "generate_label"
    return "response_generator"


# ==================== BUILD GRAPH ====================
workflow = StateGraph(AgentState)

workflow.add_node("fetch_order_data", fetch_order_data)
workflow.add_node("get_customer_memory", get_customer_memory)
workflow.add_node("update_conversation_history", update_conversation_history)
workflow.add_node("classifier", classifier)
workflow.add_node("policy_decision", policy_decision)
workflow.add_node("knowledge_response", knowledge_response)
workflow.add_node("generate_label", generate_label)
workflow.add_node("response_generator", response_generator)

workflow.set_entry_point("fetch_order_data")
workflow.add_edge("fetch_order_data", "get_customer_memory")
workflow.add_edge("get_customer_memory", "update_conversation_history")
workflow.add_edge("update_conversation_history", "classifier")

# Main routing after classification
workflow.add_conditional_edges(
    "classifier",
    route_after_classifier,
    {
        "policy_decision": "policy_decision",
        "knowledge_response": "knowledge_response"
    }
)

workflow.add_conditional_edges(
    "policy_decision",
    decide_after_policy,
    {
        "generate_label": "generate_label",
        "response_generator": "response_generator"
    }
)

workflow.add_edge("knowledge_response", "response_generator")
workflow.add_edge("generate_label", "response_generator")
workflow.add_edge("response_generator", END)


# ==================== PRODUCTION CHECKPOINTER ====================
db_connection = sqlite3.connect("tickets_checkpoint.db", check_same_thread=False)
memory = SqliteSaver(db_connection)

agent = workflow.compile(checkpointer=memory)