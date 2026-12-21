import argparse
import csv
import logging
import os
import re
import sys
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import datetime
from typing import Literal, TypedDict
from urllib.parse import parse_qs, unquote, urlencode, urlparse, urlunparse

import cv2
import mediapipe as mp
import numpy as np
import requests
from mediapipe.tasks.python import vision
from playwright.sync_api import BrowserContext, Locator, Page, TimeoutError, sync_playwright

LOGGER = logging.getLogger(__name__)
DEBUG = sys.monitoring.get_tool(sys.monitoring.DEBUGGER_ID) is not None

VIEW_SELECTOR = ", ".join(
    [
        "select#sidearm-roster-select-template-dropdown",
        "select#sidearm-roster-select-template",
        "section.roster__filters select#view",
        ".roster-filters__view select#view",
        "button#view",
        "button#_viewType_card",
        "button.view__card-button",
        "a.photo-view",
        "a.grid-view",
        "a.section-title_togglers_grid",
        "a[data-view='card']",
        ".hero__view a:has-text('Cards')",
    ]
)
POPUP_SELECTOR = ", ".join(
    [
        "#iubenda-cs-banner",
        "#gdpr-compliance",
        "#polite-pop-up",
        ".c-polite-pop-up",
        ".s-popup",
        ".sticky-popup",
        "#onetrust-banner-sdk",
        "#CybotCookiebotDialog",
        "#didomi-popup",
    ]
)
PLAYER_SELECTOR = ", ".join(
    [
        "li.sidearm-list-card-item[data-player-id]",
        "li.sidearm-roster-list-item",
        "li.roster-list-item",
        "#listPanel li[data-test-id='roster-view-type-list__list-item']",
        "#cardPanel > * > .s-person-card",
        "section.roster__list:nth-of-type(2) .roster__list_item",
        ".featured__list:not(.staff) .player",
        ".roster-players-cards .roster-card",
        ".roster-players-cards .roster-card-item",
        ".player-card-wrapper",
        "#players .grid_view .player",
        "[itemprop='athlete']",
        "table#DataTables_Table_2 tbody tr td[data-order] a",
        ".roster table tbody tr th.name > a",
        ".roster-data table tbody tr th > a",
        ".roster-data table tbody tr th[data-label*='Name'] .player-name-social-row a:nth-of-type(1)",
        ".bottom-team:has-text('L’EQUIPE') + .managment-bottom > a",
        "[class$='Wrapper'] > * > a[class^='LinkButton-module_button__']",
        "canales-digitales-baskonia-alaves-member-card",
        ".players h4:not(:has-text('Cuerpo técnico')) + app-swipe-carousel app-player-profile-card",
        ".plantilla .items-row > *",
        ".view-plantilla h3:not(:has-text('Cuerpo Técnico')) + * > * > *",
        "#roster .listado-personas > *",
        "h2:not(:has-text('Coaches')) + * > a[class*='__playerCard']",
        ":not([aria-label='Coaching Staff']) + ul li.team-list__person-container",
        "section.uk-section li",
        ".team-grid [data-position]",
        "dl.gallery-item",
    ]
)
PLAYER_HEADSHOT_SELECTOR = ", ".join(
    [
        "img.sidearm-roster-list-item-photo-img",
        "img.roster-list-item__image",
        ".sidearm-roster-player-image",
        ".roster-card-item__thumb img",
        "a.roster-card__image-wrapper img",
        "img.roster-card__image",
        "img.roster-card-item__image",
        ".player-headshot img",
        ".player__thumb .image",
        ".player-image [style]",
        ".player__photo [role='img']",
        "img.s-person-card__header__image",
        "img.img-thumbnail",
        "img.bio-headshot",
        ".thumb .image",
        ".thumb-image",
        ".thumb:has(.icon)",
        ".card-front img.headshot",
        ".bordeaux_bio__profile_picture img",
        "[itemprop='image'] ~ a.image img",
        "[itemprop='image'] ~ a[style]",
        "img[data-test-id='s-image-resized__img']",
        ".player-box img",
        "canales-digitales-baskonia-alaves-strapi-image img",
        "[class^='Image-module_imageFill'] img",
        "img.profile-card__img",
        "img[itemprop='thumbnailUrl']",
        "img.image-style-foto-deportista",
        ".contenido a img",
        ".bg-player-background > * > * > img",
        "picture.team-person__picture img",
        ".uk-card-media-top img",
        ".wrapper-img img:first-child",
        ".gallery-icon img",
    ]
)
PLAYER_JERSEY_SELECTOR = ", ".join(
    [
        ".sidearm-roster-list-item-number",
        ".roster-list-item__jersey-number",
        ".roster-list_item_number",
        ".sidearm-roster-player-image .sidearm-roster-player-jersey",
        ".roster-players-cards-item__jersey-number",
        ".roster-card__jersey-number",
        ".roster-card-item__number",
        ".roster-card-item__jersey-number",
        ".roster-item__number",
        ".player-card-footer .number",
        ".player-heading .number",
        ".player-headshot .number",
        ".player__thumb .number",
        ".player__photo .number",
        ".card-front .number",
        ".bio-title .number",
        ".s-stamp__text",
        ".thumb .icon",
        ".thumb:has(.image) span",
        ".bordeaux_bio__title h1",
        "[itemprop='image'] ~ * .number",
        ".les-topsh1",
        ".player-content .dorsal",
        "[class^='Column-module_column__'] > :has(+ h1[id]):last-of-type",
        ".profile-card__number",
        ".img-dorsal",
        ".card-deportista__info__dorsal",
        ".contenido .dorsal",
        ".bg-player-background h2 + * > p:first-child",
        ".team-person__number",
        ".uk-description-list dt:has-text('Number') + dd",
        ".player-number",
        ".gallery-caption .number",
    ]
)


class ArgsNamespace(argparse.Namespace):
    genius: str
    session: str
    model: str
    csv: str
    endpoint: str
    sport: Literal["MBB", "WBB"]
    year: int
    padding: tuple[float, float]


class Player(TypedDict):
    headshot: str | None
    jersey: int | None


def format_season(year: int) -> dict[str, str]:
    return {
        "Y": f"{year}",
        "yy": f"{year % 100:02d}{(year + 1) % 100:02d}",
        "Yy": f"{year}-{(year + 1) % 100:02d}",
        "YY": f"{year}-{year + 1}",
    }


# TODO: rename
def get_number_from_element(locator: Locator) -> int | None:
    if locator.count() == 0:
        return None

    if match := re.compile(r"\d+").search(locator.text_content() or ""):
        return int(match.group())


def get_url_from_img(locator: Locator) -> str | None:
    if locator.count() == 0:
        return None

    locator.scroll_into_view_if_needed()
    url: str = locator.page.wait_for_function(
        """
        ([el, pattern]) => [window.getComputedStyle(el).backgroundImage, el.srcset, el.src]
            .map(src => src?.match(new RegExp(pattern))?.[0])
            .find(Boolean)
        """,
        arg=[locator.element_handle(), r"https?://\S+\b"],
    ).json_value()

    parsed = urlparse(url)
    query = {
        k: v
        for k, v in parse_qs(parsed.query).items()
        if k not in {"w", "h", "wid", "hei", "type", "fit"}
        if "width" not in k and "height" not in k
    }  # fmt: skip
    if "url" in query:
        return unquote(query["url"][0])

    new_query = urlencode(query, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def get_players(context: BrowserContext, url: str) -> Iterator[Player]:
    def _goto(page: Page, url: str) -> None:
        try:
            page.goto(url, wait_until="networkidle", timeout=5_000)
        except TimeoutError:
            page.wait_for_load_state("load", timeout=55_000)

    with context.new_page() as page:
        page.add_locator_handler(page.locator(POPUP_SELECTOR).first, lambda locator: locator.evaluate("el => el.remove()"), no_wait_after=True)
        _goto(page, url)

        view = page.locator(VIEW_SELECTOR)
        if view.is_visible():
            match view.evaluate("el => el.tagName"):
                case "SELECT":
                    view.select_option(["Roster View - Cards", "Card"])
                    go = page.locator("#sidearm-roster-select-template-button")
                    if go.is_visible():
                        go.click(force=True)
                case "BUTTON" if view.get_attribute("role") == "combobox":
                    view.click()
                    page.get_by_role("option", name="Card").click()
                case "BUTTON" | "A":
                    view.click(force=True)

        players = page.locator(PLAYER_SELECTOR).filter(visible=True)
        players.first.wait_for()
        for player in players.all():
            href = player.evaluate("el => el.href")
            with context.new_page() if href else nullcontext(player) as target:
                if href:
                    _goto(target, href)
                yield {
                    "headshot": get_url_from_img(target.locator(PLAYER_HEADSHOT_SELECTOR)),
                    "jersey": get_number_from_element(target.locator(PLAYER_JERSEY_SELECTOR)),
                }


def circular_crop_faces(detector: vision.FaceDetector, img: cv2.typing.MatLike, *, padding: tuple[float, float] = (0.7, 0.2)) -> Iterator[cv2.typing.MatLike]:
    if img is None or img.size == 0:
        return

    pad_top, pad_bottom = padding
    img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    mp_img = mp.Image(mp.ImageFormat.SRGB, cv2.cvtColor(img, cv2.COLOR_BGRA2RGB))
    for detection in detector.detect(mp_img).detections:
        bbox = detection.bounding_box
        x, y, w, h = bbox.origin_x, bbox.origin_y, bbox.width, bbox.height
        y -= int(h * pad_top)
        h = int(h * (1 + pad_top + pad_bottom))

        cx, cy = x + w // 2, y + h // 2
        ih, iw = img.shape[:2]
        side = min(max(w, h), iw, ih)

        x1, y1 = np.clip(cx - side // 2, 0, iw - side), np.clip(cy - side // 2, 0, ih - side)
        x2, y2 = x1 + side, y1 + side
        crop = img[y1:y2, x1:x2].copy()

        mask = np.zeros((side, side), np.uint8)
        cv2.circle(mask, (side // 2, side // 2), side // 2, 255, -1)
        yield cv2.bitwise_and(crop, crop, mask=mask)


def main() -> None:
    parser = argparse.ArgumentParser(formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    # fmt: off
    parser.add_argument("genius", help="Genius of college basketball team to scrape headshots from and crop")
    parser.add_argument("-s", "--session", default=os.getenv("HDI_SESSION_COOKIE"), metavar="COOKIE", help="Cookie of HDI app session if HDI_SESSION_COOKIE environment variable is not set")
    parser.add_argument("-m", "--model", default="models/blaze_face_short_range.tflite", metavar="PATH", help="Path to face detection model")
    parser.add_argument("-c", "--csv", default="genius.csv", metavar="PATH", help="Path to genius CSV file")
    parser.add_argument("-e", "--endpoint", default="https://app.hdintelligence.com/api/players", metavar="URL", help="URL of HDI app endpoint for requests")
    parser.add_argument("--sport", choices=["MBB", "WBB"], default="MBB", help="Sport to scrape headshots from")
    parser.add_argument("--year", type=int, default=datetime.now().year - (datetime.now().month < 8), help="Year to scrape headshots from starting in August")
    parser.add_argument("--padding", type=float, nargs=2, default=(0.7, 0.2), metavar=("TOP", "BOTTOM"), help="Padding to crop headshot")
    # fmt: on
    args = parser.parse_args(namespace=ArgsNamespace)

    with open(args.csv) as f:
        genius = {row["Genius"]: row for row in csv.DictReader(f)}

    if args.genius not in genius:
        LOGGER.critical("Genius %s not found in %s", args.genius, args.csv)
        sys.exit(1)

    season = format_season(args.year)
    url_type = "URL" if args.sport == "MBB" else "URLW"
    url = genius[args.genius][url_type].format(**season)
    if not url:
        LOGGER.critical("Genius %s %s not found in %s", args.genius, url_type, args.csv)
        sys.exit(1)

    with (
        requests.Session() as s,
        sync_playwright() as p,
        p.chromium.launch(headless=not DEBUG) as browser,
        browser.new_context(viewport={"width": 1920, "height": 1080}) as context,
        vision.FaceDetector.create_from_model_path(args.model) as detector,
    ):
        s.hooks["response"] = [lambda r, *_, **__: r.raise_for_status()]
        s.params = {"team": args.genius, "sport": args.sport, "year": season["YY"]}
        s.cookies.set("session", args.session, domain=urlparse(args.endpoint).hostname)
        for i, player in enumerate(get_players(context, url)):
            match player:
                case {"headshot": str(), "jersey": int()}:
                    pass
                case {"headshot": None, "jersey": int()}:
                    LOGGER.error("Player %d headshot not found at %s", player["jersey"], url)
                    continue
                case {"headshot": str(), "jersey": None} if i == 0:
                    player["jersey"] = 0
                case {"headshot": str(), "jersey": None}:
                    LOGGER.error("Player %s jersey number not assigned at %s", player["headshot"], url)
                    continue
                case _:
                    LOGGER.error("Player headshot and jersey number not found at %s", url)
                    continue

            player_response = s.get(args.endpoint, params={"jersey": player["jersey"]})
            match player_response.json():
                case {"players": [{"personId": int(id)}, *_]}:
                    pass
                case {"players": [{"personId": None}, *_]}:
                    LOGGER.error("HDI player ID not assigned at %s", player_response.url)
                    continue
                case _:
                    LOGGER.error("HDI player not found at %s", player_response.url)
                    continue

            img_response = context.request.get(player["headshot"])
            decoded = cv2.imdecode(np.frombuffer(img_response.body(), np.uint8), cv2.IMREAD_UNCHANGED)
            match [*circular_crop_faces(detector, decoded, padding=args.padding)]:
                case [crop]:
                    pass
                case [crop, *_]:
                    LOGGER.warning("HDI player %d multiple faces detected at %s", id, img_response.url)
                case _:
                    LOGGER.error("HDI player %d face not detected at %s", id, img_response.url)
                    continue

            # TODO: configurable
            success, encoded = cv2.imencode(".png", crop, [cv2.IMWRITE_PNG_COMPRESSION, 1])
            if not success:
                LOGGER.error("HDI player %d failed to encode image at %s", id, img_response.url)
                continue

            headshot_response = s.post(f"{args.endpoint}/{id}/headshot", files={"headshot": (f"{id}pic.png", encoded.tobytes(), "image/png")})
            LOGGER.info("HDI player %d headshot created at %s", id, headshot_response.url)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
