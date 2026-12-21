
import pytest
from playwright.sync_api import BrowserContext

from headshots import get_players


@pytest.mark.parametrize("url_type", ["URL", "URLW"])
def test_headshot_locators_are_valid(context: BrowserContext, genius: dict[str, str], url_type: str, season: dict[str, str]):
    if not genius[url_type]:
        pytest.skip()

    results = [*get_players(context, genius[url_type].format(**season))]

    assert results
    assert not all(not r["headshot"] for r in results)
    assert not all(r["jersey"] is None for r in results)
