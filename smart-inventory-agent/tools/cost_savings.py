#tools/cost_savings.py
"""
Rough dollar estimate of stockouts avoided by acting on a reorder
recommendation: if projected_inventory_30d is negative, that's how many
units would have been unsellable without the order. Multiplying by unit
price gives a directional estimate of protected revenue - a useful number
to put in front of the business owner, not a substitute for real
margin/COGS-aware financial modeling.
"""
from config.pricing import get_unit_price


def estimate_avoided_lost_sales(product: str, projected_inventory_30d: float):
    """Returns (stockout_units, avoided_usd)."""
    stockout_units = max(0.0, -projected_inventory_30d)
    unit_price = get_unit_price(product)
    avoided_usd = round(stockout_units * unit_price, 2)
    return round(stockout_units, 1), avoided_usd