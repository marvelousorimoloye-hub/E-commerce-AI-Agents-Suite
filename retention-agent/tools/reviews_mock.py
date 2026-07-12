#tools/reviews_mock.py
def has_left_review(order_id: str) -> bool:
    """
    Demo stub - always returns False so the Day 7 flow always exercises the
    'no review yet' branch. Swap this for a real call to your review
    platform's API (Judge.me, Loox, Yotpo, etc.) or a Shopify metafield
    check once this moves past the portfolio-demo stage.
    """
    return False