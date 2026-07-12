#agents/approval_agent.py
import pandas as pd
from pathlib import Path
from prompts.agent_prompts import APPROVAL_SYSTEM_PROMPT
from .llm_utils import invoke_with_fallback
from database import get_forecast_accuracy_report

BASE_DIR = Path(__file__).resolve().parent.parent
FORECAST_PATH = BASE_DIR / "forecasts" / "inventory_summary_report.csv"
APPROVALS_DIR = BASE_DIR / "approvals"


def generate_approval_summary():
    """
    Returns the generated summary text on success, or None if there's no
    forecast to summarize.
    """
    try:
        summary = pd.read_csv(FORECAST_PATH)
    except FileNotFoundError:
        print("No forecast found. Run forecast first.")
        return None

    if summary.empty:
        print("Forecast report is empty - nothing to summarize.")
        return None

    print("\nAPPROVAL AGENT (LLM + Tracing) ACTIVATED")

    total_avoided = (
        summary['estimated_avoided_lost_sales_usd'].sum()
        if 'estimated_avoided_lost_sales_usd' in summary.columns else 0.0
    )
    accuracy = get_forecast_accuracy_report(lookback_days=90)
    accuracy_line = (
        f"Overall MAPE: {accuracy['overall_mape']}% across {accuracy['evaluated_predictions']} "
        f"evaluated prediction(s) in the last {accuracy['lookback_days']} days."
        if accuracy['overall_mape'] is not None
        else "Not enough historical data yet to report forecast accuracy."
    )

    prompt = f"""
    Total Products: {len(summary)}
    Critical Items: {len(summary[summary['risk_level'].str.contains('CRITICAL', na=False)])}
    Total Units to Order: {summary['recommended_order_qty'].sum()}
    Estimated Avoided Lost Sales (this run, placeholder pricing): ${total_avoided:,.2f}
    Recent Forecast Accuracy: {accuracy_line}

    Summarize key risks and recommendations for the owner. Mention the
    estimated avoided lost sales figure, and briefly note forecast
    accuracy if historical data is available (skip it if not).
    """

    owner_summary = invoke_with_fallback(prompt, APPROVAL_SYSTEM_PROMPT, run_name="approval_summary")

    print("\n" + "=" * 60)
    print(owner_summary)
    print("=" * 60)

    APPROVALS_DIR.mkdir(exist_ok=True)
    with open(APPROVALS_DIR / "owner_approval_summary.txt", 'w', encoding='utf-8') as f:
        f.write(owner_summary)

    print("Approval summary generated and saved.")
    return owner_summary


if __name__ == "__main__":
    generate_approval_summary()