#tools/discounts.py
import secrets


def generate_discount(customer_email: str, order_total: float):
    """
    Used by the initial (Day 0) strategist. NOTE: this still generates a
    predictable code - email prefix + truncated order total, no random
    component - which was flagged in an earlier review. Left unchanged here
    since it wasn't part of this request; the same secrets.token_hex() fix
    used in generate_winback_discount() below could be applied here too
    whenever you want to close that gap.
    """
    base = customer_email.split('@')[0].upper()[:4]
    code = f"LOYAL-{base}-{int(order_total)}"
    percent = 15 if order_total > 100 else 10
    return {
        "code": code,
        "percent": percent,
        "message": f"Use code {code} for {percent}% off your next purchase (valid 14 days)."
    }


def generate_winback_discount(customer_email: str, order_total: float):
    """
    Used by the Day 7 strategist when a win-back offer is warranted. Uses a
    random suffix (rather than a derivable one) so the code can't be
    guessed from a customer's email + rough order total alone.
    """
    base = customer_email.split('@')[0].upper()[:4]
    code = f"COMEBACK-{base}-{secrets.token_hex(3).upper()}"
    percent = 20
    return {
        "code": code,
        "percent": percent,
        "message": f"Use code {code} for {percent}% off your next purchase (valid 10 days)."
    }