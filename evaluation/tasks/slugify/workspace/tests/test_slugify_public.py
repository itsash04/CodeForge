from slugify import slugify


def test_lowercases_and_replaces_spaces() -> None:
    assert slugify("Hello World") == "hello-world"


def test_already_simple_slug_is_stable() -> None:
    assert slugify("a-simple-title") == "a-simple-title"
