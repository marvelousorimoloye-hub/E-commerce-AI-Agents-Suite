#agents/forecast_agent.py
import pandas as pd
from prophet import Prophet
from pathlib import Path

from database import save_forecast, init_db, save_forecast_predictions, evaluate_forecast_accuracy
from tools.cost_savings import estimate_avoided_lost_sales

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_PATH = BASE_DIR / "data" / "mock_sales_inventory.csv"
FORECASTS_DIR = BASE_DIR / "forecasts"


def calculate_reorder_point(daily_demand, lead_time_days, safety_stock=0):
    """Basic Reorder Point = (Avg Daily Demand x Lead Time) + Safety Stock"""
    return round(daily_demand * lead_time_days + safety_stock)


def forecast_all_products(periods=30, safety_factor=1.5):
    """
    Forecast every product found in the sales history CSV.

    Returns (summary_df, failed_products) - see prior revision's docstring
    for details on that part. This revision additionally:
      - Backfills accuracy for any past predictions before generating new
        ones (see evaluate_forecast_accuracy()), so accuracy trends
        accumulate run over run.
      - Stores this run's per-day predictions for future accuracy checks.
      - Estimates avoided-lost-sales $ per product (placeholder pricing -
        see config/pricing.py).
    """
    init_db()

    # Back-fill actuals for any predictions whose forecast_date has since
    # passed, before generating this run's new forecasts.
    accuracy = evaluate_forecast_accuracy()
    if accuracy["evaluated_count"]:
        print(f"Forecast accuracy so far - overall MAPE: {accuracy['overall_mape']}% "
              f"across {accuracy['evaluated_count']} evaluated prediction(s).\n")

    df = pd.read_csv(DATA_PATH)
    df['date'] = pd.to_datetime(df['date'])

    products = df['product'].unique()
    print(f"Forecasting for {len(products)} products...\n")

    summary_data = []
    failed_products = []

    FORECASTS_DIR.mkdir(exist_ok=True)

    for product in products:
        print(f"Processing {product}...")
        try:
            sales_data = df[df['product'] == product].groupby('date')['sales'].sum().reset_index()
            sales_data = sales_data.rename(columns={'date': 'ds', 'sales': 'y'})

            model = Prophet(yearly_seasonality=True, weekly_seasonality=True, interval_width=0.95)
            model.fit(sales_data)

            future = model.make_future_dataframe(periods=periods)
            forecast = model.predict(future)

            forecast.to_csv(FORECASTS_DIR / f"forecast_{product.lower()}.csv", index=False)

            # Store this run's per-day predictions so accuracy can be
            # evaluated once those dates actually pass.
            save_forecast_predictions(product, forecast, periods)

            product_rows = df[df['product'] == product].sort_values('date')
            current_row = product_rows.iloc[-1]
            current_inventory = int(current_row['inventory'])
            lead_time = int(current_row['lead_time_days'])

            avg_daily_demand = forecast['yhat'].tail(periods).mean()
            forecast_horizon_total = forecast['yhat'].tail(periods).sum()

            projected_inventory = current_inventory - forecast_horizon_total

            reorder_point = calculate_reorder_point(
                avg_daily_demand, lead_time, safety_stock=avg_daily_demand * 2
            )
            recommended_order_qty = max(0, reorder_point * 2 - current_inventory)

            if projected_inventory < 0:
                risk = "CRITICAL (Stockout Risk)"
            elif projected_inventory < reorder_point:
                risk = "HIGH"
            elif projected_inventory < reorder_point * 1.5:
                risk = "MEDIUM"
            else:
                risk = "LOW"

            # Placeholder-priced estimate of the $ value protected by
            # reordering instead of letting this stock out.
            stockout_units, avoided_usd = estimate_avoided_lost_sales(product, projected_inventory)

            summary_data.append({
                'product': product,
                'current_inventory': current_inventory,
                'avg_daily_demand': round(avg_daily_demand, 1),
                'forecast_30d': round(forecast_horizon_total, 1),
                'projected_inventory_30d': round(projected_inventory, 1),
                'lead_time_days': lead_time,
                'reorder_point': reorder_point,
                'recommended_order_qty': round(recommended_order_qty),
                'risk_level': risk,
                'estimated_stockout_units': stockout_units,
                'estimated_avoided_lost_sales_usd': avoided_usd,
            })

            print(f"   {periods}d Forecast: {round(forecast_horizon_total)} | "
                  f"Projected: {round(projected_inventory)} | Risk: {risk}")
            print(f"   Reorder Point: {reorder_point} | Recommend Order: {round(recommended_order_qty)}")
            print(f"   Estimated avoided lost sales: ${avoided_usd:,.2f}\n")

        except Exception as e:
            print(f"   Forecast failed for {product}: {e}\n")
            failed_products.append({"product": product, "error": str(e)})
            continue

    if not summary_data:
        print("All products failed to forecast - no summary report generated.")
        return pd.DataFrame(), failed_products

    summary_df = pd.DataFrame(summary_data)
    summary_df = summary_df.sort_values('risk_level')

    summary_path = FORECASTS_DIR / "inventory_summary_report.csv"
    summary_df.to_csv(summary_path, index=False)

    print("=" * 60)
    print("FINAL INVENTORY SUMMARY REPORT")
    print("=" * 60)
    print(summary_df[['product', 'current_inventory', 'forecast_30d', 'projected_inventory_30d',
                       'reorder_point', 'recommended_order_qty', 'risk_level',
                       'estimated_avoided_lost_sales_usd']])

    total_avoided = summary_df['estimated_avoided_lost_sales_usd'].sum()
    print(f"\nEstimated avoided lost sales this run: ${total_avoided:,.2f} "
          f"(placeholder pricing - see config/pricing.py)")
    print(f"Report saved to: {summary_path}")

    if failed_products:
        print(f"\n{len(failed_products)} product(s) failed to forecast: "
              f"{[f['product'] for f in failed_products]}")

    save_forecast(summary_df)

    return summary_df, failed_products


if __name__ == "__main__":
    forecast_all_products(periods=30)