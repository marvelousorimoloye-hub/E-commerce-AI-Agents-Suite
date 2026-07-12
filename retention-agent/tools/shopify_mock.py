#tools.shopify_mock.py
def get_order_details(order_id):
    return {
        "order_id": order_id,
        "customer_name": "Alex Rivera",
        "email": "alex@example.com",
        "products": ["Wireless Headphones", "Charging Case"],
        "total": 129.99,
        "fulfilled": True
    }

def get_customer_history(email):
    return {"ltv": 450, "orders": 3, "segment": "high_value"}