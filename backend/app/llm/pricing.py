"""Reference token pricing metadata for transparent cost estimation.

Rates are USD per 1,000,000 tokens (estimated reference rates; actual provider
billing may vary by tier/cached tokens). Unknown models return None.
"""

MODEL_PRICING_PER_1M_USD: dict[str, tuple[float, float]] = {
    # Groq
    "llama-3.1-8b-instant": (0.05, 0.08),
    "llama-3.3-70b-versatile": (0.59, 0.79),
    # Google Gemini
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.0-flash": (0.10, 0.40),
    # OpenAI
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o": (2.50, 10.00),
}


def estimate_cost_usd(
    model: str, prompt_tokens: int, completion_tokens: int
) -> float | None:
    rates = MODEL_PRICING_PER_1M_USD.get(model)
    if not rates:
        return None
    in_rate, out_rate = rates
    cost = (prompt_tokens / 1_000_000.0) * in_rate + (completion_tokens / 1_000_000.0) * out_rate
    return round(cost, 8)
