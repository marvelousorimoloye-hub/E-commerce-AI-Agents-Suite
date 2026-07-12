#tools/drift_detection.py
"""
Lightweight drift detection for the Analyzer's product recommendations.

Compares the category/tags of what a customer bought against what was
recommended as a "complementary product." If the overlap drops below a
threshold, that's a signal the retrieval is drifting toward irrelevant
suggestions - worth a human glancing at the inventory embeddings or the
retrieval query before it reaches more customers.

Deliberately simple (category + tag overlap, not embedding-distance based)
so it's cheap to run on every request and easy to reason about - a
guardrail, not a full MLOps pipeline.
"""
from tools.inventory import INVENTORY

# product name -> metadata (category, tags), built once at import time
_PRODUCT_LOOKUP = {item["name"]: item for item in INVENTORY}

DRIFT_THRESHOLD = 0.5  # below this relevance fraction, flag as potential drift


def _product_signals(product_name: str) -> set:
    meta = _PRODUCT_LOOKUP.get(product_name)
    if not meta:
        return set()
    return {meta["category"]} | set(meta.get("tags", []))


def compute_relevance_score(bought_products: list, recommended_products: list) -> float:
    """
    Returns a 0.0-1.0 score: the fraction of recommended items that share
    at least one category/tag with something the customer actually bought.
    1.0 = every recommendation is related; 0.0 = none are.
    """
    if not recommended_products:
        return 1.0  # nothing recommended, nothing to be irrelevant about

    bought_signals = set()
    for name in bought_products:
        bought_signals |= _product_signals(name)

    if not bought_signals:
        return 1.0  # can't judge relevance without knowing what was bought

    relevant_count = 0
    for rec in recommended_products:
        rec_signals = {rec.get("category")} | set(rec.get("tags", []))
        if bought_signals & rec_signals:
            relevant_count += 1

    return relevant_count / len(recommended_products)


def check_drift(bought_products: list, recommended_products: list):
    """Returns (drifted: bool, score: float, reason: str)."""
    score = compute_relevance_score(bought_products, recommended_products)
    drifted = score < DRIFT_THRESHOLD
    reason = (
        f"Only {score:.0%} of recommended products share a category/tag "
        f"with what the customer bought (threshold: {DRIFT_THRESHOLD:.0%})"
        if drifted else
        f"{score:.0%} of recommendations are relevant - within threshold"
    )
    return drifted, score, reason