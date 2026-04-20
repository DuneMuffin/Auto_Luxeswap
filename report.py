"""
Generates an HTML report of matching LuxeSwap auction items.
"""

import html
from datetime import datetime

STYLE = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: #f4f1ec;
    color: #222;
    padding: 24px 16px;
}
h1 { font-size: 1.6rem; margin-bottom: 4px; }
.subtitle { color: #666; font-size: 0.9rem; margin-bottom: 28px; }
h2 {
    font-size: 1.1rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #555;
    border-bottom: 1px solid #ccc;
    padding-bottom: 6px;
    margin: 32px 0 16px;
}
.grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: 20px;
}
.card {
    background: #fff;
    border-radius: 8px;
    overflow: hidden;
    box-shadow: 0 1px 4px rgba(0,0,0,0.10);
    display: flex;
    flex-direction: column;
}
.card img {
    width: 100%;
    aspect-ratio: 1;
    object-fit: cover;
    background: #eee;
}
.card-body { padding: 12px; flex: 1; display: flex; flex-direction: column; gap: 6px; }
.card-title {
    font-size: 0.85rem;
    font-weight: 600;
    line-height: 1.35;
}
.card-meta { font-size: 0.78rem; color: #555; }
.card-price { font-size: 0.9rem; font-weight: 700; color: #b45309; }
.card-end { font-size: 0.78rem; color: #888; }
.measurements {
    font-size: 0.75rem;
    background: #f9f6f1;
    border-radius: 4px;
    padding: 6px 8px;
    margin-top: 4px;
}
.measurements ul { list-style: none; padding: 0; }
.measurements li { padding: 1px 0; }
.pass { color: #166534; }
.fail { color: #991b1b; }
.missing { color: #92400e; }
.fit-badge {
    display: inline-block;
    font-size: 0.72rem;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 12px;
    margin-bottom: 4px;
}
.fit-perfect { background: #dcfce7; color: #166534; }
.fit-close   { background: #fef9c3; color: #854d0e; }
.fit-off     { background: #fee2e2; color: #991b1b; }
.card-link {
    display: block;
    margin-top: 8px;
    text-align: center;
    background: #1c1917;
    color: #fff;
    text-decoration: none;
    font-size: 0.8rem;
    padding: 6px;
    border-radius: 4px;
}
.card-link:hover { background: #44403c; }
.summary {
    background: #fff;
    border-radius: 8px;
    padding: 16px 20px;
    margin-bottom: 24px;
    font-size: 0.9rem;
    box-shadow: 0 1px 4px rgba(0,0,0,0.08);
}
.summary p { margin-bottom: 4px; }
.empty { color: #888; font-style: italic; padding: 12px 0; }
"""


def _esc(s: str) -> str:
    return html.escape(s or "")


def _reason_class(reason: str) -> str:
    if " OK " in reason:
        return "pass"
    if " NO " in reason or "excluded" in reason:
        return "fail"
    if "not found" in reason:
        return "missing"
    if " off," in reason:
        return "fail"
    return "pass"


def _fit_badge(score: float) -> str:
    if score == 0.0:
        return '<span class="fit-badge fit-perfect">Perfect fit</span>'
    elif score < 1.0:
        return f'<span class="fit-badge fit-close">+{score:.2f}" off</span>'
    else:
        return f'<span class="fit-badge fit-off">+{score:.2f}" off</span>'


def generate_report(
    matched: list[dict],
    unmatched_count: int,
    uncategorized_count: int,
    config: dict,
    output_path: str,
) -> None:
    """
    Writes an HTML report to `output_path`.

    Each item in `matched` should have:
      item_id, title, url, image_url, price, end_label,
      category, measurements (dict), reasons (list[str]), fit_score (float)

    Items should be pre-sorted by fit_score ascending (best first).
    """
    now = datetime.now().strftime("%B %d, %Y at %I:%M %p")
    seller = config.get("seller", "balearic1")

    # Group by category
    categories: dict[str, list[dict]] = {}
    for item in matched:
        cat = item.get("category", "other")
        categories.setdefault(cat, []).append(item)

    # Build category sections
    sections = []
    for cat_name in config.get("categories", {}):
        items = sorted(categories.get(cat_name, []), key=lambda x: x.get("fit_score", 0.0))
        cards = []
        for item in items:
            reasons_html = ""
            if item.get("reasons"):
                lis = "".join(
                    f'<li class="{_reason_class(r)}">{_esc(r)}</li>'
                    for r in item["reasons"]
                )
                reasons_html = f'<div class="measurements"><ul>{lis}</ul></div>'

            img_html = (
                f'<img src="{_esc(item["image_url"])}" alt="" loading="lazy">'
                if item.get("image_url")
                else '<div style="height:200px;background:#eee;"></div>'
            )

            badge = _fit_badge(item.get("fit_score", 0.0))
            cards.append(f"""
<div class="card">
  {img_html}
  <div class="card-body">
    {badge}
    <div class="card-title">{_esc(item["title"])}</div>
    <div class="card-price">{_esc(item["price"])}</div>
    <div class="card-end">{_esc(item["end_label"])}</div>
    {reasons_html}
    <a class="card-link" href="{_esc(item["url"])}" target="_blank">View on eBay →</a>
  </div>
</div>""")

        body = "\n".join(cards) if cards else '<p class="empty">No matching items this week.</p>'
        grid = f'<div class="grid">{body}</div>' if cards else body
        sections.append(f'<h2>{_esc(cat_name.capitalize())} ({len(items)})</h2>\n{grid}')

    sections_html = "\n".join(sections)
    total_matched = len(matched)
    perfect_count = sum(1 for item in matched if item.get("fit_score", 0.0) == 0.0)

    report_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>LuxeSwap Report — {_esc(now)}</title>
<style>{STYLE}</style>
</head>
<body>
<h1>LuxeSwap Weekly Auction Report</h1>
<p class="subtitle">Seller: <strong>{_esc(seller)}</strong> &nbsp;|&nbsp; Generated: {_esc(now)}</p>

<div class="summary">
  <p><strong>{total_matched}</strong> items ranked by fit &nbsp;|&nbsp; <strong>{perfect_count}</strong> perfect fits</p>
  <p>{unmatched_count} items hard-filtered (&ge;3" off a measurement) &nbsp;|&nbsp; {uncategorized_count} items skipped (uncategorized)</p>
</div>

{sections_html}
</body>
</html>"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(report_html)
