#config/pricing.py
"""
Placeholder per-product pricing, used only to turn "units that would have
stocked out" into a dollar estimate for the approval summary. These are
NOT real prices - replace them with your actual Shopify/catalog prices
before treating the resulting dollar figures as anything more than a
portfolio-demo placeholder.
"""

PRODUCT_PRICES = {
    "Product A": 20.00,
    "Product B": 20.00,
    "Product C": 20.00,
}

DEFAULT_PRICE = 20.00


def get_unit_price(product: str) -> float:
    if product not in PRODUCT_PRICES:
        print(f"No price configured for '{product}' - using placeholder "
              f"${DEFAULT_PRICE:.2f}. Add a real price in config/pricing.py.")
        return DEFAULT_PRICE
    return PRODUCT_PRICES[product]