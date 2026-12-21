import re

import pytest
from playwright.sync_api import Page, expect


@pytest.mark.parametrize("url_type", ["URL", "URLW"])
def test_url_is_valid(page: Page, genius: dict[str, str], url_type: str, season: dict[str, str]):
    if not genius[url_type]:
        pytest.skip()

    url = genius[url_type].format(**season)
    page.goto(url, wait_until="domcontentloaded")
    expect(page).to_have_url(re.compile(rf"^{re.escape(url)}/?$"))
