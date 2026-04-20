"""
LuxeSwap auction filter — finds items matching your measurements.

Usage:
    python main.py                  # run report, open in browser
    python main.py --no-open        # run report, don't auto-open
    python main.py --config PATH    # use a custom config file
    python main.py --clear-cache    # wipe description cache and re-fetch all
"""

import argparse
import json
import logging
import os
import sys
import webbrowser
from datetime import datetime

import cache as cache_mod
import notifier as notifier_mod
import parser as parser_mod
import report as report_mod
import scraper as scraper_mod

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-7s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

DEFAULT_CONFIG = os.path.join(os.path.dirname(__file__), "config.json")
REPORTS_DIR = os.path.join(os.path.dirname(__file__), "reports")


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def run(config: dict, clear_cache: bool = False) -> str:
    seller = config.get("seller", "balearic1")
    delay = float(config.get("request_delay_seconds", 1.5))
    ttl = float(config.get("cache_ttl_hours", 168))

    if clear_cache:
        log.info("Clearing description cache...")
        cache_file = os.path.join(os.path.dirname(__file__), "cache", "descriptions.json")
        if os.path.exists(cache_file):
            os.remove(cache_file)
            log.info("Cache cleared.")

    # 1. Fetch all current auction listings
    log.info("Fetching auction listings for seller: %s", seller)
    listings = scraper_mod.fetch_listings(seller, delay=delay)
    if not listings:
        log.error("No listings found. Check your network connection or try again later.")
        sys.exit(1)
    log.info("Fetched %d listings total.", len(listings))

    # 2. Categorize all items; only fetch descriptions for categorized items
    categorized: list[tuple[dict, str]] = []  # (item, category)
    uncategorized_count = 0
    for item in listings:
        category = parser_mod.categorize(item["title"], config.get("categories", {}))
        if category is None:
            uncategorized_count += 1
        else:
            categorized.append((item, category))

    log.info(
        "%d items categorized, %d uncategorized (skipped).",
        len(categorized), uncategorized_count,
    )

    # 3. Determine which items need their description fetched (not in cache)
    needs_fetch = [
        item["item_id"]
        for item, _ in categorized
        if cache_mod.get(item["item_id"], ttl_hours=ttl) is None
    ]

    if needs_fetch:
        log.info("Fetching descriptions for %d items (not cached)...", len(needs_fetch))
        fetched = scraper_mod.fetch_descriptions_batch(needs_fetch, seller=seller, delay=delay)
        for item_id, html in fetched.items():
            if html:
                cache_mod.put(item_id, html)
    else:
        log.info("All descriptions served from cache.")

    # 4. Parse measurements, score, and rank
    ranked = []
    filtered_count = 0

    for item, category in categorized:
        item_id = item["item_id"]
        desc_html = cache_mod.get(item_id, ttl_hours=ttl) or ""
        measurements = parser_mod.extract_measurements(desc_html) if desc_html else {}
        score, reasons = parser_mod.score_item(measurements, category, config)

        if score is None:
            filtered_count += 1
            log.debug("  ✗ [%s]: %s | %s", category, item["title"][:60], ", ".join(reasons))
        else:
            ranked.append({
                **item,
                "category": category,
                "measurements": measurements,
                "reasons": reasons,
                "fit_score": score,
            })
            marker = "✓" if score == 0.0 else f"~{score:.2f}\""
            log.info("  %s [%s]: %s", marker, category, item["title"][:70])

    # Sort by fit score ascending (best fit first) within each category
    ranked.sort(key=lambda x: x["fit_score"])

    log.info(
        "Done. %d items ranked, %d hard-filtered, %d uncategorized.",
        len(ranked), filtered_count, uncategorized_count,
    )
    matched = ranked
    unmatched_count = filtered_count

    # 5. Generate report
    os.makedirs(REPORTS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    report_path = os.path.join(REPORTS_DIR, f"report_{timestamp}.html")

    report_mod.generate_report(
        matched=matched,
        unmatched_count=unmatched_count,
        uncategorized_count=uncategorized_count,
        config=config,
        output_path=report_path,
    )
    log.info("Report written to: %s", report_path)
    notifier_mod.send_report(report_path, len(matched), config)
    return report_path


def main():
    ap = argparse.ArgumentParser(description="LuxeSwap measurement filter")
    ap.add_argument("--config", default=DEFAULT_CONFIG, help="Path to config.json")
    ap.add_argument("--no-open", action="store_true", help="Don't open report in browser")
    ap.add_argument("--clear-cache", action="store_true", help="Clear description cache before running")
    args = ap.parse_args()

    config = load_config(args.config)
    report_path = run(config, clear_cache=args.clear_cache)

    if not args.no_open:
        webbrowser.open(f"file:///{os.path.abspath(report_path)}")


if __name__ == "__main__":
    main()
