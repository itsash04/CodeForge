from slugify import slugify


def test_trims_and_collapses_punctuation() -> None:
    assert slugify("  Hello,   World!! ") == "hello-world"


def test_empty_or_whitespace_input_is_empty() -> None:
    assert slugify("   ") == ""


def test_underscores_and_symbols_become_hyphens() -> None:
    assert slugify("a_b+c") == "a-b-c"
