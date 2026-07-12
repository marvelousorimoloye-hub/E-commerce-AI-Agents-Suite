from graph import build_graph
from day7_graph import build_day7_graph
from tools.shopify_mock import get_order_details, get_customer_history
import json
from dotenv import load_dotenv
from fastapi import FastAPI
from pydantic import BaseModel

load_dotenv()
app = FastAPI(title="FlowDryft Retention Agent")


class OrderPayload(BaseModel):
    order_id: str


@app.post("/webhook/order-fulfilled")
async def order_fulfilled(payload: OrderPayload):
    order_data = get_order_details(payload.order_id)
    customer_history = get_customer_history(order_data["email"])

    graph = build_graph()
    initial_state = {
        "order_data": order_data,
        "customer_history": customer_history
    }

    result = graph.invoke(initial_state)
    return {"status": "success", "result": result}


@app.post("/webhook/day7-followup")
async def day7_followup(payload: OrderPayload):
    """
    Called by n8n's 'Wait 7 Days' -> this node in the retention workflow.
    Reuses the same order/customer lookups as the initial flow, but runs
    the separate day7 graph (review request / win-back framing) instead of
    the thank-you/upsell one.
    """
    order_data = get_order_details(payload.order_id)
    customer_history = get_customer_history(order_data["email"])

    graph = build_day7_graph()
    initial_state = {
        "order_data": order_data,
        "customer_history": customer_history
    }

    result = graph.invoke(initial_state)
    return {"status": "success", "result": result}


def run_demo(order_id="ORD-12345"):
    order_data = get_order_details(order_id)
    customer_history = get_customer_history(order_data["email"])

    graph = build_graph()

    initial_state = {
        "order_data": order_data,
        "customer_history": customer_history,
        "analysis": "",
        "strategy": "",
        "email_content": "",
        "execution_status": ""
    }

    result = graph.invoke(initial_state)
    print("\n=== DEMO RESULT (Initial: Thank You + Upsell) ===")
    print(json.dumps(result, indent=2))


def run_day7_demo(order_id="ORD-12345"):
    order_data = get_order_details(order_id)
    customer_history = get_customer_history(order_data["email"])

    graph = build_day7_graph()

    initial_state = {
        "order_data": order_data,
        "customer_history": customer_history,
    }

    result = graph.invoke(initial_state)
    print("\n=== DEMO RESULT (Day 7: Review + Re-engagement) ===")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    run_demo()
    run_day7_demo()