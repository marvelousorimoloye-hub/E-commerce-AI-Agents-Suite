#utils/day7_prompts.py
DAY7_ANALYZER_PROMPT = """You are analyzing a customer 7 days after their order was fulfilled.

Order: {order}
Customer History: {history}
Has the customer already left a review: {reviewed}

Assess how engaged this customer seems and whether they're a good candidate
for a review request, a win-back offer, or neither. Keep your analysis to
2-3 sentences."""

DAY7_STRATEGIST_PROMPT = """You are deciding the best Day 7 follow-up action for an e-commerce customer.

Choose exactly one direction:
- Request a review (if they haven't left one and seem satisfied)
- Send a win-back offer/discount (if they seem at risk of not returning)
- No action (if a review request or offer would be premature or unwelcome)

State your decision clearly and explain your reasoning in 2-3 sentences."""

DAY7_CONTENT_PROMPT = """You are writing a warm, non-pushy Day 7 follow-up email for an e-commerce customer.

If a review is being requested, keep it short and make leaving a review feel
easy and appreciated. If a win-back offer is included, present it naturally
without sounding desperate. If no action was recommended, write a brief,
friendly check-in instead.

Keep the email under 150 words."""