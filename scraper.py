"""
Fetches auction listings and item descriptions from an eBay seller.
Uses Playwright (headless Chromium). The search page is loaded first to
warm up the session, then description iframes are fetched directly.
"""

import re
import time
import logging
from playwright.sync_api import sync_playwright, BrowserContext, Page, TimeoutError as PWTimeout

log = logging.getLogger(__name__)

SEARCH_URL = (
    "https://www.ebay.com/sch/i.html"
    "?_ssn={seller}&LH_Auction=1&_sop=1&_ipg=240&_pgn={page}"
)
# Description iframe endpoint — much faster than loading full item pages
DESC_URL = "https://itm.ebaydesc.com/itmdesc/{item_id}?t=0&seller={seller}&excSoj=1&ver=1&excTrk=1&lsite=0&ittenable=true&domain=ebay.com"

ITEM_URL_PATTERN = re.compile(r"/itm/(\d{10,13})")

STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
Object.defineProperty(navigator, 'languages', {get: () => ['en-US', 'en']});
window.chrome = {runtime: {}};
"""


def _new_browser_context(p):
    browser = p.chromium.launch(
        headless=True,
        args=["--disable-blink-features=AutomationControlled"],
    )
    context = browser.new_context(
        viewport={"width": 1280, "height": 900},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        locale="en-US",
    )
    context.add_init_script(STEALTH_JS)
    return browser, context


def _warm_up_session(page: Page, seller: str) -> None:
    """Load the search page to establish session cookies before fetching item pages."""
    url = SEARCH_URL.format(seller=seller, page=1)
    log.debug("Warming up session via search page...")
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_selector("li.s-card", timeout=15000)
    except PWTimeout:
        log.warning("Session warm-up timed out (continuing anyway).")


def _parse_listing_cards(page: Page) -> list[dict]:
    """Extracts item data from the current search results page."""
    items = []
    cards = page.query_selector_all("li.s-card")

    for card in cards:
        link_el = card.query_selector("a.s-card__link")
        if not link_el:
            continue
        href = link_el.get_attribute("href") or ""
        m = ITEM_URL_PATTERN.search(href)
        if not m:
            continue
        item_id = m.group(1)

        title_el = card.query_selector(".s-card__title")
        title = title_el.inner_text().strip() if title_el else ""
        if not title or "shop on ebay" in title.lower() or "find similar" in title.lower():
            continue

        price_el = card.query_selector(".s-card__price")
        price = price_el.inner_text().strip() if price_el else ""

        end_el = card.query_selector(".s-card__time-end")
        left_el = card.query_selector(".s-card__time-left")
        end_label = ""
        if left_el:
            end_label = left_el.inner_text().strip()
        if end_el:
            end_label = f"{end_label} {end_el.inner_text().strip()}".strip()

        img_el = card.query_selector("img.s-card__image")
        image_url = ""
        if img_el:
            src = img_el.get_attribute("src") or ""
            image_url = src.replace("s-l500", "s-l800").replace("s-l225", "s-l800")

        items.append({
            "item_id": item_id,
            "title": title,
            "url": f"https://www.ebay.com/itm/{item_id}",
            "image_url": image_url,
            "price": price,
            "end_label": end_label,
        })

    return items


def fetch_listings(seller: str, delay: float = 1.5) -> list[dict]:
    """
    Returns all current auction listings from the given eBay seller.
    Each item: {item_id, title, url, image_url, price, end_label}
    """
    all_items: list[dict] = []
    seen_ids: set[str] = set()
    page_num = 1

    with sync_playwright() as p:
        browser, context = _new_browser_context(p)
        pw_page = context.new_page()

        while True:
            url = SEARCH_URL.format(seller=seller, page=page_num)
            log.info("Fetching search page %d ...", page_num)

            try:
                pw_page.goto(url, wait_until="domcontentloaded", timeout=30000)
                pw_page.wait_for_selector("li.s-card", timeout=15000)
            except PWTimeout:
                log.warning("Timeout on page %d — stopping.", page_num)
                break

            items = _parse_listing_cards(pw_page)
            new_items = [it for it in items if it["item_id"] not in seen_ids]
            for it in new_items:
                seen_ids.add(it["item_id"])
            all_items.extend(new_items)

            log.info("  Page %d: %d new items (total: %d)", page_num, len(new_items), len(all_items))

            if not new_items:
                break

            next_btn = pw_page.query_selector(
                "a.pagination__next, a[aria-label='Go to next search page']"
            )
            if not next_btn:
                break

            time.sleep(delay)
            page_num += 1

        browser.close()

    log.info("Total listings fetched: %d", len(all_items))
    return all_items


def fetch_descriptions_batch(item_ids: list[str], seller: str, delay: float = 1.5) -> dict[str, str]:
    """
    Fetches descriptions for multiple items in a single browser session.
    Warms up the session via the search page first.
    Returns {item_id: html_string}
    """
    results: dict[str, str] = {}
    if not item_ids:
        return results

    with sync_playwright() as p:
        browser, context = _new_browser_context(p)
        pw_page = context.new_page()

        # Warm up session so itm.ebaydesc.com doesn't show a challenge
        _warm_up_session(pw_page, seller)

        for i, item_id in enumerate(item_ids, 1):
            url = DESC_URL.format(item_id=item_id, seller=seller)
            log.info("  Description %d/%d — item %s", i, len(item_ids), item_id)
            try:
                resp = pw_page.goto(url, wait_until="domcontentloaded", timeout=20000)
                if resp and resp.status == 200:
                    results[item_id] = pw_page.content()
                else:
                    log.warning("  HTTP %s for item %s", resp.status if resp else "?", item_id)
                    results[item_id] = ""
            except PWTimeout:
                log.warning("  Timeout for item %s", item_id)
                results[item_id] = ""
            except Exception as e:
                log.warning("  Error for item %s: %s", item_id, e)
                results[item_id] = ""

            if i < len(item_ids):
                time.sleep(delay)

        browser.close()

    return results
