"""
Extracts measurements from LuxeSwap eBay item descriptions and categorizes items.

LuxeSwap uses a consistent format:
    Approximate Measurements in US Inches
    Pit to pit 20.0
    Sleeves from shoulder seam 24.25
    Shoulder seams across front 17.0
    Length from collar 30.0
    Waist 16.0
    Inseam 30.0
    Rise 11.0
    ...
"""

import re
import logging
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Measurement extraction — LuxeSwap-specific patterns (primary)
# followed by generic fallbacks for other sellers
# ---------------------------------------------------------------------------

# Number pattern: digits with optional decimal
_N = r"(\d{1,3}(?:[.,]\d{1,2})?)"

# LuxeSwap uses "None" when a measurement doesn't apply (e.g., vest sleeves)
_NONE_OR_N = rf"(?:None|{_N})"

LUXESWAP_PATTERNS: dict[str, re.Pattern] = {
    "pit_to_pit":   re.compile(rf"Pit\s+to\s+pit\s+{_NONE_OR_N}", re.IGNORECASE),
    "sleeve":       re.compile(rf"Sleeves?\s+from\s+shoulder\s+seam\s+{_NONE_OR_N}", re.IGNORECASE),
    "sleeve_back":  re.compile(rf"Sleeves?\s+from\s+(?:back\s+of\s+)?collar\s+{_NONE_OR_N}", re.IGNORECASE),
    "shoulders":    re.compile(rf"Shoulder\s+seams?\s+across\s+front\s+{_NONE_OR_N}", re.IGNORECASE),
    "length":       re.compile(rf"Length\s+from\s+collar\s+{_NONE_OR_N}", re.IGNORECASE),
    "waist":        re.compile(rf"(?:1/2\s+)?[Ww]aist\s+{_NONE_OR_N}"),
    "inseam":       re.compile(rf"[Ii]nseam\s+{_NONE_OR_N}"),
    "rise":         re.compile(rf"[Rr]ise\s+{_NONE_OR_N}"),
    "thigh":        re.compile(rf"[Tt]high\s+{_NONE_OR_N}"),
    "outseam":      re.compile(rf"[Oo]utseam\s+{_NONE_OR_N}"),
    "hem":          re.compile(rf"[Hh]em\s+(?:opening\s+)?{_NONE_OR_N}"),
}

# Generic fallback patterns (for non-LuxeSwap sellers)
GENERIC_ALIASES: dict[str, list[str]] = {
    "pit_to_pit": [
        r"pit\s*(?:to|-)\s*pit", r"p\s*(?:to|-|2)\s*p",
        r"chest\s*/\s*p(?:to|2)p", r"1/2\s*chest", r"half\s*chest",
        r"chest\s*(?:flat|across|laid\s*flat)",
    ],
    "chest": [r"chest(?!\s*(?:pocket|detail|lining))", r"bust"],
    "shoulders": [r"shoulder(?:\s*(?:width|across|seam))?", r"across\s*shoulders"],
    "length": [r"(?:body\s*)?length(?!\s*sleeve)(?!\s*inseam)", r"back\s*length", r"center\s*back"],
    "sleeve": [r"sleeve(?:\s*length)?", r"arm\s*length"],
    "waist": [r"waist(?!\s*(?:band|rise))", r"1/2\s*waist"],
    "inseam": [r"inseam", r"in\s*seam", r"leg\s*length"],
    "rise": [r"(?:front\s*)?rise", r"crotch(?:\s*length)?"],
    "thigh": [r"thigh(?:\s*width)?", r"1/2\s*thigh"],
    "outseam": [r"outseam"],
    "hem": [r"hem(?:\s*opening)?", r"leg\s*opening"],
}

_GENERIC_N = r"(\d{1,2}(?:[.,]\d{1,2})?)\s*[\"\'""']?"


def _build_generic(aliases: list[str]) -> re.Pattern:
    alt = "|".join(f"(?:{a})" for a in aliases)
    return re.compile(rf"(?:{alt})\s*[:\-–—]?\s*~?\s*{_GENERIC_N}", re.IGNORECASE)


GENERIC_PATTERNS: dict[str, re.Pattern] = {
    name: _build_generic(aliases)
    for name, aliases in GENERIC_ALIASES.items()
}


def _parse_value(raw: str | None) -> float | None:
    if raw is None:
        return None
    raw = raw.strip().replace(",", ".")
    try:
        v = float(raw)
        return v if 1.0 <= v <= 120.0 else None
    except ValueError:
        return None


def extract_measurements(description_html: str) -> dict[str, float]:
    """
    Parses measurements from eBay description HTML.
    Returns a dict mapping canonical measurement names to float values in inches.
    """
    soup = BeautifulSoup(description_html, "lxml")
    text = soup.get_text(" ", strip=True)
    # Normalize quotes and dashes
    for src, dst in [("\u201c", '"'), ("\u201d", '"'), ("\u2018", "'"), ("\u2019", "'"),
                     ("\u2013", "-"), ("\u2014", "-")]:
        text = text.replace(src, dst)

    results: dict[str, float] = {}

    # Try LuxeSwap-specific patterns first
    for name, pattern in LUXESWAP_PATTERNS.items():
        m = pattern.search(text)
        if m:
            # Group 1 might be None string (captured as None) or a number
            raw = m.group(1)
            if raw and raw.lower() != "none":
                v = _parse_value(raw)
                if v is not None:
                    results[name] = v

    # Fill in any missing measurements with generic patterns
    for name, pattern in GENERIC_PATTERNS.items():
        if name not in results:
            m = pattern.search(text)
            if m:
                v = _parse_value(m.group(1))
                if v is not None:
                    results[name] = v

    # If only full chest found (not pit_to_pit), estimate pit_to_pit
    if "chest" in results and "pit_to_pit" not in results:
        results["pit_to_pit"] = round(results["chest"] / 2, 1)

    return results


# ---------------------------------------------------------------------------
# Item categorization
# ---------------------------------------------------------------------------

def categorize(title: str, category_config: dict) -> str | None:
    """
    Returns the category name or None if uncategorized.
    Categories are checked in order; the first match wins.
    Put more specific categories (e.g. 'jackets') before broader ones (e.g. 'outerwear').
    """
    title_lower = title.lower()
    for cat_name, cat_cfg in category_config.items():
        for kw in cat_cfg.get("keywords", []):
            if kw.lower() in title_lower:
                return cat_name
    return None


# ---------------------------------------------------------------------------
# Measurement matching
# ---------------------------------------------------------------------------

HARD_FILTER_INCHES = 3.0  # exclude if any measurement is this far outside bounds


def score_item(measurements: dict[str, float], category: str, config: dict) -> tuple[float | None, list[str]]:
    """
    Returns (score, reasons).

    score is the total inches outside all measurement bounds (0.0 = perfect fit).
    score is None if the item is hard-filtered:
      - any required measurement is missing from the description
      - any measurement is >= HARD_FILTER_INCHES outside its bounds

    Only measurements with non-null ranges in the config are checked.
    """
    cat_cfg = config["categories"].get(category, {})
    ranges = cat_cfg.get("measurements", {})

    reasons = []
    total_deviation = 0.0

    for meas_name, meas_range in ranges.items():
        if meas_range is None:
            continue

        lo, hi = meas_range
        value = measurements.get(meas_name)

        if value is None:
            reasons.append(f"{meas_name}: not found in description")
            return None, reasons

        deviation = max(0.0, lo - value, value - hi)

        if deviation >= HARD_FILTER_INCHES:
            direction = "too small" if value < lo else "too large"
            reasons.append(f"{meas_name}: {value}\" NO ({direction}, range {lo}-{hi}\", {deviation:.2f}\" off — excluded)")
            return None, reasons

        if deviation == 0.0:
            reasons.append(f"{meas_name}: {value}\" OK ({lo}-{hi}\")")
        else:
            direction = "too small" if value < lo else "too large"
            reasons.append(f"{meas_name}: {value}\" ({direction}, {deviation:.2f}\" off, range {lo}-{hi}\")")

        total_deviation += deviation

    return total_deviation, reasons
