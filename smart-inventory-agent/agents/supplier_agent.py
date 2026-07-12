#agents/supplier_agent.py
import pandas as pd
from pathlib import Path
from prompts.agent_prompts import SUPPLIER_SYSTEM_PROMPT
from .llm_utils import invoke_with_fallback

BASE_DIR = Path(__file__).resolve().parent.parent
FORECAST_PATH = BASE_DIR / "forecasts" / "inventory_summary_report.csv"
PO_DIR = BASE_DIR / "pos"


def process_supplier_recommendations():
    """Returns the list of generated PO texts, or None if there was
    nothing to work from - callers should treat None as a failure signal
    rather than assuming the step succeeded."""
    print("SUPPLIER AGENT (LLM + Langfuse) ACTIVATED\n")

    try:
        summary = pd.read_csv(FORECAST_PATH)
    except FileNotFoundError:
        print("Run forecast_agent first - no forecast report found.")
        return None

    if summary.empty:
        print("Forecast report is empty - nothing to order.")
        return None

    po_list = []
    PO_DIR.mkdir(exist_ok=True)

    for _, row in summary.iterrows():
        if row['recommended_order_qty'] > 0:
            prompt = f"""
            Product: {row['product']}
            Current Inventory: {row['current_inventory']}
            30-day Forecast: {row['forecast_30d']}
            Recommended Order: {row['recommended_order_qty']} units
            Lead Time: {row['lead_time_days']} days
            Risk: {row['risk_level']}

            Draft a professional, concise Purchase Order.
            """

            po_text = invoke_with_fallback(prompt, SUPPLIER_SYSTEM_PROMPT, run_name=f"supplier_po_{row['product']}")
            po_list.append(po_text)

            print(f"{row['product']}: Order {int(row['recommended_order_qty'])} units -> Generated PO")

            safe_name = str(row['product']).replace('/', '-').replace(' ', '_')
            with open(PO_DIR / f"PO_{safe_name}.txt", 'w', encoding='utf-8') as f:
                f.write(po_text)

    print(f"\n{len(po_list)} Purchase Orders generated using Groq/Gemini.")
    return po_list


if __name__ == "__main__":
    process_supplier_recommendations()