#database.py
import json
from pathlib import Path
from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Text, Boolean
from sqlalchemy.orm import sessionmaker, declarative_base

Base = declarative_base()
engine = create_engine('sqlite:///inventory.db', echo=False)
Session = sessionmaker(bind=engine)

BASE_DIR = Path(__file__).resolve().parent
SALES_DATA_PATH = BASE_DIR / "data" / "mock_sales_inventory.csv"


class ForecastRecord(Base):
    __tablename__ = 'forecasts'
    id = Column(Integer, primary_key=True)
    product = Column(String)
    date = Column(DateTime, default=datetime.utcnow)
    current_inventory = Column(Integer)
    forecast_30d = Column(Float)
    recommended_order = Column(Integer)
    risk_level = Column(String)
    estimated_avoided_lost_sales_usd = Column(Float, nullable=True)
    raw_data = Column(Text)


class ForecastPrediction(Base):
    """
    One row per (product, forecast_date) per run - lets us later compare
    what Prophet predicted for a given future date against what actually
    happened, once that date arrives. Forecast-accuracy tracking is
    computed entirely from this table.
    """
    __tablename__ = 'forecast_predictions'
    id = Column(Integer, primary_key=True)
    product = Column(String)
    run_timestamp = Column(DateTime, default=datetime.utcnow)
    forecast_date = Column(DateTime)       # the future date being predicted
    predicted_value = Column(Float)        # Prophet's yhat for that date
    actual_value = Column(Float, nullable=True)
    error_pct = Column(Float, nullable=True)
    evaluated = Column(Boolean, default=False)


class HumanDecision(Base):
    __tablename__ = 'human_decisions'
    id = Column(Integer, primary_key=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    decision = Column(String)          # approve / reject / modify
    notes = Column(Text, nullable=True)
    total_units = Column(Integer)


def init_db():
    Base.metadata.create_all(engine)
    print("Database initialized (inventory.db)")


def save_forecast(summary_df):
    session = Session()
    for _, row in summary_df.iterrows():
        record = ForecastRecord(
            product=row['product'],
            current_inventory=int(row['current_inventory']),
            forecast_30d=float(row['forecast_30d']),
            recommended_order=int(row['recommended_order_qty']),
            risk_level=row['risk_level'],
            estimated_avoided_lost_sales_usd=float(row.get('estimated_avoided_lost_sales_usd', 0.0)),
            raw_data=json.dumps(row.to_dict(), default=str),
        )
        session.add(record)
    session.commit()
    session.close()
    print("Forecast saved to database")


def save_forecast_predictions(product: str, forecast_df, periods: int):
    """
    Stores the per-day predicted values for the forecast horizon so
    accuracy can be evaluated once those dates actually pass. forecast_df
    is Prophet's full output (needs 'ds' and 'yhat' columns); only the
    last `periods` rows (the future ones) are stored.
    """
    session = Session()
    future_rows = forecast_df.tail(periods)
    for _, row in future_rows.iterrows():
        session.add(ForecastPrediction(
            product=product,
            forecast_date=row['ds'],
            predicted_value=float(row['yhat']),
        ))
    session.commit()
    session.close()


def evaluate_forecast_accuracy():
    """
    Back-fills actual_value + error_pct for any past predictions whose
    forecast_date has now passed, by looking up real sales figures from
    the sales CSV. Safe to call on every forecast run - already-evaluated
    rows are skipped, and dates without actuals yet just stay pending.

    Returns {"evaluated_count": int, "overall_mape": float | None,
    "per_product_mape": {product: float}}
    """
    if not SALES_DATA_PATH.exists():
        print(f"Sales data not found at {SALES_DATA_PATH} - skipping accuracy evaluation.")
        return {"evaluated_count": 0, "overall_mape": None, "per_product_mape": {}}

    sales_df = pd.read_csv(SALES_DATA_PATH)
    sales_df['date'] = pd.to_datetime(sales_df['date']).dt.normalize()
    actuals = sales_df.groupby(['product', 'date'])['sales'].sum()

    session = Session()
    pending = (
        session.query(ForecastPrediction)
        .filter(ForecastPrediction.evaluated == False)  # noqa: E712
        .filter(ForecastPrediction.forecast_date <= datetime.utcnow())
        .all()
    )

    evaluated_count = 0
    errors_by_product = {}

    for pred in pending:
        key = (pred.product, pd.Timestamp(pred.forecast_date).normalize())
        if key in actuals.index:
            actual = float(actuals.loc[key])
            pred.actual_value = actual
            if actual != 0:
                pred.error_pct = abs(pred.predicted_value - actual) / abs(actual) * 100
            else:
                pred.error_pct = None  # can't compute a meaningful % error against zero actual sales
            pred.evaluated = True
            evaluated_count += 1
            if pred.error_pct is not None:
                errors_by_product.setdefault(pred.product, []).append(pred.error_pct)
        # if actuals aren't available yet for that date (sales CSV not
        # refreshed), leave it pending - it'll be picked up on a later run

    session.commit()
    session.close()

    per_product_mape = {
        product: round(sum(errs) / len(errs), 2)
        for product, errs in errors_by_product.items() if errs
    }
    all_errors = [e for errs in errors_by_product.values() for e in errs]
    overall_mape = round(sum(all_errors) / len(all_errors), 2) if all_errors else None

    if evaluated_count:
        print(f"Forecast accuracy: evaluated {evaluated_count} past prediction(s). "
              f"Overall MAPE: {overall_mape}%")

    return {
        "evaluated_count": evaluated_count,
        "overall_mape": overall_mape,
        "per_product_mape": per_product_mape,
    }


def get_forecast_accuracy_report(lookback_days: int = 90):
    """Reads already-evaluated predictions and summarizes accuracy over
    the given lookback window - for reporting, without re-running
    evaluation (call evaluate_forecast_accuracy() for that)."""
    session = Session()
    cutoff = datetime.utcnow() - timedelta(days=lookback_days)
    rows = (
        session.query(ForecastPrediction)
        .filter(ForecastPrediction.evaluated == True)  # noqa: E712
        .filter(ForecastPrediction.forecast_date >= cutoff)
        .all()
    )
    session.close()

    errors_by_product = {}
    for r in rows:
        if r.error_pct is not None:
            errors_by_product.setdefault(r.product, []).append(r.error_pct)

    per_product_mape = {
        product: round(sum(errs) / len(errs), 2)
        for product, errs in errors_by_product.items()
    }
    all_errors = [e for errs in errors_by_product.values() for e in errs]
    overall_mape = round(sum(all_errors) / len(all_errors), 2) if all_errors else None

    return {
        "lookback_days": lookback_days,
        "evaluated_predictions": len(rows),
        "overall_mape": overall_mape,
        "per_product_mape": per_product_mape,
    }


def get_total_avoided_lost_sales(lookback_days: int = 30):
    """Sums estimated_avoided_lost_sales_usd across recent forecast runs."""
    session = Session()
    cutoff = datetime.utcnow() - timedelta(days=lookback_days)
    rows = (
        session.query(ForecastRecord)
        .filter(ForecastRecord.date >= cutoff)
        .all()
    )
    session.close()
    total = sum((r.estimated_avoided_lost_sales_usd or 0.0) for r in rows)
    return {"lookback_days": lookback_days, "total_estimated_avoided_lost_sales_usd": round(total, 2)}


def save_human_decision(decision: str, notes: str = None, total_units: int = 0):
    session = Session()
    record = HumanDecision(
        decision=decision,
        notes=notes,
        total_units=total_units
    )
    session.add(record)
    session.commit()
    session.close()
    print(f"Human decision '{decision}' saved to database")