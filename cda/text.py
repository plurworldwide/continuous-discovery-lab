"""Small text helpers shared by tools and checks."""

import re


def normalize(text: str) -> str:
    """Lowercase, unify curly quotes and collapse whitespace."""
    text = text.replace("’", "'").replace("‘", "'")
    text = text.replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip().lower()


def quote_in_transcript(quote: str, transcript: str) -> bool:
    return normalize(quote) in normalize(transcript)
