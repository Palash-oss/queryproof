import json

from queryproof import home_example


def test_the_home_page_shows_what_the_sample_shop_really_answers() -> None:
    saved = json.loads(home_example.FILE.read_text(encoding="utf-8"))
    assert saved == home_example.make(), (
        "The saved example is out of date. Run: uv run python -m queryproof.home_example"
    )
