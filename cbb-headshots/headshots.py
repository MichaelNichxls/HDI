import argparse
import csv
import io
import logging
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import parse_qs, unquote, urlencode, urlparse, urlunparse

import cv2
import mediapipe as mp
import numpy as np
import requests
from mediapipe.tasks.python import vision
from playwright.sync_api import BrowserContext, Locator, Page, TimeoutError, sync_playwright

LOGGER = logging.getLogger(__name__)
YEAR = datetime.now().year - (datetime.now().month < 8)
SEASON = {
    "season_Y": f"{YEAR}",
    "season_yy": f"{YEAR % 100:02d}{(YEAR + 1) % 100:02d}",
    "season_Yy": f"{YEAR}-{(YEAR + 1) % 100:02d}",
    "season_YY": f"{YEAR}-{YEAR + 1}",
}
NUMBER_PATTERN = re.compile(r"\d{1,2}")
URL_PATTERN = re.compile(r"https?://\S+\b")

VIEW_SELECTOR = ", ".join(
    [
        "select#sidearm-roster-select-template-dropdown",
        "select#sidearm-roster-select-template",
        "section.roster__filters select#view",
        ".roster-filters__view select#view",
        "button#_viewType_card",
        "button.view__card-button",
        "a.photo-view",
        "a.grid-view",
        "a.section-title_togglers_grid",
        "a[data-view='card']",
        ".hero__view a:has-text('Cards')",
        # TODO: Miami (FL)
        # "li.dropdown-option:has(:has-text('Card'))",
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
        "section.roster__list:nth-of-type(2) .roster__list_item",
        ".roster-players-cards .roster-card",
        ".roster-players-cards .roster-card-item",
        ".player-card-wrapper",
        ".featured__list:not(.staff) .player",
        "#cardPanel > * > .s-person-card",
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
        ".sidearm-roster-player-image",
        "img.sidearm-roster-list-item-photo-img",
        "img.roster-list-item__image",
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
        ".sidearm-roster-player-image .sidearm-roster-player-jersey",
        ".sidearm-roster-list-item-number",
        ".roster-list-item__jersey-number",
        ".roster-card__jersey-number",
        ".roster-card-item__number",
        ".roster-card-item__jersey-number",
        ".roster-list_item_number",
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
        "[class^='Column-module_column__'] > *:has(+ h1[id]):last-of-type",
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


# TODO: typeddict
@dataclass(frozen=True, slots=True)
class Player:
    headshot: str | None
    jersey: int | None
    # name: str


def get_number(locator: Locator) -> int | None:
    if locator.count() == 0:
        return None

    if match := NUMBER_PATTERN.search(locator.text_content() or ""):
        return int(match.group())


def get_img_url(locator: Locator) -> str | None:
    if locator.count() == 0:
        return None

    locator.scroll_into_view_if_needed()
    url: str = locator.page.wait_for_function(
        """
        ([el, pattern]) => [window.getComputedStyle(el).backgroundImage, el.srcset, el.src]
            .map(src => src?.match(new RegExp(pattern))?.[0])
            .find(Boolean)
        """,
        arg=[locator.element_handle(), URL_PATTERN.pattern],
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


# TODO: auto retry; auto retry url if season is formatted incorrectly
def get_players(context: BrowserContext, url: str) -> Iterator[Player]:
    def _goto(page: Page, url: str) -> None:
        try:
            page.goto(url, wait_until="networkidle", timeout=5_000)
        except TimeoutError:
            page.wait_for_load_state("load", timeout=55_000)

    # TODO: update test
    def _get_player(locator: Page | Locator) -> Iterator[Player]:
        headshot = get_img_url(locator.locator(PLAYER_HEADSHOT_SELECTOR))
        jersey = get_number(locator.locator(PLAYER_JERSEY_SELECTOR))
        if headshot and jersey:
            yield Player(headshot=headshot, jersey=jersey)

    with context.new_page() as page:
        page.add_locator_handler(page.locator(POPUP_SELECTOR).first, lambda locator: locator.evaluate("el => el.remove()"), no_wait_after=True)
        _goto(page, url)
        view = page.locator(VIEW_SELECTOR)
        if view.is_visible():
            match view.evaluate("el => el.tagName"):
                case "SELECT":
                    view.select_option(["Roster View - Cards", "Card"])
                    go = page.locator("button#sidearm-roster-select-template-button")
                    if go.is_visible():
                        go.click(force=True)
                case "BUTTON" | "A":
                    view.click(force=True)

        players = page.locator(PLAYER_SELECTOR)
        players.first.wait_for()
        for player in players.all():
            match player.evaluate("el => el.tagName"):
                case "A":
                    with context.new_page() as temp_page:
                        _goto(temp_page, player.evaluate("el => el.href"))
                        yield from _get_player(temp_page)
                case _:
                    yield from _get_player(player)


def circular_crop_faces(detector: vision.FaceDetector, img: cv2.typing.MatLike, *, top_offset: float = 0.7, bottom_offset: float = 0.2) -> Iterator[cv2.typing.MatLike]:
    img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    mp_img = mp.Image(mp.ImageFormat.SRGB, cv2.cvtColor(img, cv2.COLOR_BGRA2RGB))
    for detection in detector.detect(mp_img).detections:
        bbox = detection.bounding_box
        x, y, w, h = bbox.origin_x, bbox.origin_y, bbox.width, bbox.height
        y -= int(h * top_offset)
        h = int(h * (1 + top_offset + bottom_offset))

        cx, cy = x + w // 2, y + h // 2
        ih, iw = img.shape[:2]
        side = min(max(w, h), iw, ih)

        x1, y1 = np.clip(cx - side // 2, 0, iw - side), np.clip(cy - side // 2, 0, ih - side)
        x2, y2 = x1 + side, y1 + side
        crop = img[y1:y2, x1:x2].copy()

        mask = np.zeros((side, side), np.uint8)
        cv2.circle(mask, (side // 2, side // 2), side // 2, 255, -1)
        yield cv2.bitwise_and(crop, crop, mask=mask)


def main() -> int:
    parser = argparse.ArgumentParser(formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    # fmt: off
    # TODO: LSU New Orleans -> New Orleans
    parser.add_argument("genius", help="Genius of college basketball team to scrape headshots from and crop")
    parser.add_argument("-s", "--session", default=os.getenv("HDI_SESSION_COOKIE"), metavar="COOKIE", help="Cookie of HDI session if HDI_SESSION_COOKIE environment variable is not set")
    parser.add_argument("-m", "--model", default="models/blaze_face_short_range.tflite", metavar="PATH", help="Path to face detection model")
    parser.add_argument("-c", "--csv", default="genius.csv", metavar="PATH", help="Path to genius CSV file")
    parser.add_argument("-e", "--endpoint", default="https://app.hdintelligence.com/api/players", metavar="URL", help="URL of HDI app endpoint for requests")
    parser.add_argument("-a", "--user-agent", default="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36", help="User-Agent header for authenticated requests")
    parser.add_argument("--sport", choices=["MBB", "WBB"], default="MBB", help="Sport to scrape headshots from")
    # TODO
    parser.add_argument("--year", default="", help="")
    parser.add_argument("--top-offset", type=float, default=0.7, metavar="OFFSET", help="Top offset to crop headshot")
    parser.add_argument("--bottom-offset", type=float, default=0.2, metavar="OFFSET", help="Bottom offset to crop headshot")
    # fmt: on
    args = parser.parse_args()

    with open(args.csv) as f:
        genius = {row["Genius"]: row for row in csv.DictReader(f)}

    if args.genius not in genius:
        LOGGER.critical("Genius %s not found in %s", args.genius, args.csv)
        return 1

    url = genius[args.genius][url_type := "URL" if args.sport == "MBB" else "URLW"].format(**SEASON)
    if not url:
        LOGGER.critical("Genius %s %s not found in %s", args.genius, url_type, args.csv)
        return 1

    # TODO: first None or 0
    with (
        sync_playwright() as p,
        p.chromium.launch() as browser,
        browser.new_context(viewport={"width": 1920, "height": 1080}) as context,
        vision.FaceDetector.create_from_model_path(args.model) as detector,
    ):
        for player in get_players(context, url):
            response = requests.get(
                args.endpoint,
                params={"sport": args.sport, "year": SEASON["season_YY"], "team": args.genius, "jersey": player.jersey},
                headers={"Cookie": f"session={args.session}"},
            )
            hdi_player = response.json()["players"]
            if not hdi_player:
                LOGGER.error("HDI player not found at %s", response.url)
                continue

            id = hdi_player[0]["personId"]
            if not id:
                LOGGER.error("HDI player ID not assigned at %s", response.url)
                continue

            # TODO: tennessee tech mbb
            buffer = requests.get(player.headshot, headers={"User-Agent": args.user_agent}).content  # no content or json or json_value
            # TODO: failed to decode log
            decoded = cv2.imdecode(np.frombuffer(buffer, np.uint8), cv2.IMREAD_UNCHANGED)
            crops = [*circular_crop_faces(detector, decoded, top_offset=args.top_offset, bottom_offset=args.bottom_offset)]
            if len(crops) == 0:
                LOGGER.error("HDI player %d face not detected at %s", id, player.headshot)
                continue
            elif len(crops) > 1:
                LOGGER.warning("HDI player %d multiple faces detected at %s", id, player.headshot)

            success, encoded = cv2.imencode(".png", crops[0])
            if not success:
                LOGGER.error("HDI player %d failed to encode image at %s", id, player.headshot)
                continue

            requests.post(
                f"{args.endpoint}/{id}/headshot",
                params={"sport": args.sport, "year": SEASON["season_YY"]},
                headers={"Cookie": f"session={args.session}"},
                files={"headshot": (f"{id}pic.png", io.BytesIO(encoded), "image/png")},
            )
            LOGGER.info("HDI player %d headshot created", id)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
