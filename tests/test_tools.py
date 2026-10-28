"""The deterministic checks inside the tools (no API calls)."""

from cda.tools import quote_in_transcript

TRANSCRIPT = "**Dana:** I stopped updating it after about week three. It’s a hack."


def test_exact_quote_matches():
    assert quote_in_transcript("I stopped updating it after about week three", TRANSCRIPT)


def test_quote_matching_ignores_case_whitespace_and_curly_quotes():
    assert quote_in_transcript("it's   a HACK", TRANSCRIPT)


def test_paraphrase_does_not_match():
    assert not quote_in_transcript("I quit updating my spreadsheet", TRANSCRIPT)
