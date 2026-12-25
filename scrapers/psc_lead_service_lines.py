"""Pull the Wisconsin Public Service Commission's per-utility service line
counts by material (lead, galvanized, unknown) from its published PDF.

Source: https://psc.wi.gov/Documents/water/LSL_Totals.pdf — schedules W-22
and W-29 of the utilities' PSC Annual Reports, one row per utility, both
the utility-owned and customer-owned side of each service line.

The PDF's text layer splits digits ("9 51" is 951), so values are read per
table cell with spaces removed, and every row is checked: a material count
may not exceed its side's total. A layout change fails the scrape instead
of publishing a wrong lead-pipe count.

Only PSC-regulated utilities appear (mostly municipal). The mapping from
our PWSIDs to PSC utility ids is hand-reviewed: data/psc_utility_map.json.

The PSC replaces LSL_Totals.pdf each August and keeps some earlier years
under other names (EARLIER below; the 2023 file is no longer posted). When
a new year is published, add the year it replaces to EARLIER if the PSC
re-posts it — otherwise that year's counts live only in this repo's history.

Output: data/raw/psc_lead_service_lines.json
"""

import io
import json
import re
from pathlib import Path

import pdfplumber
import requests

URL = "https://psc.wi.gov/Documents/water/LSL_Totals.pdf"
# Earlier report years still posted, verified 2026-12-25. Same 11-column table.
EARLIER = {
    2022: "https://psc.wi.gov/Documents/water/W22_W29_Service_Lines_Material_Type.pdf",
    2024: "https://psc.wi.gov/Documents/water/2024_LSL_totals_per_utility_Final.pdf",
}
USER_AGENT = "wpr-water/0.1 (https://github.com/RowanFlynnPilot/wpr-water)"
OUTPUT_PATH = Path("data/raw/psc_lead_service_lines.json")

FIELDS = [
    "utility_total", "utility_lead", "utility_unknown", "utility_galvanized",
    "customer_total", "customer_lead", "customer_unknown", "customer_galvanized",
]


def number(cell: str | None) -> int | None:
    """'9 51' -> 951, '1,677' -> 1677, '' or '-' -> None (nothing reported)."""
    text = re.sub(r"[\s,]", "", cell or "")
    if text in ("", "-"):
        return None
    if not text.isdigit():
        raise ValueError(f"not a count: {cell!r}")
    return int(text)


def parse(pdf_bytes: bytes) -> dict:
    rows, finalized, source_year = [], None, None
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        head = pdf.pages[0].extract_text() or ""
        m = re.search(r"Report Finalized:\s*([\d/]+)", head)
        finalized = m.group(1) if m else None  # earlier years' files carry no date
        # The year appears as "from 2025 PSC Annual Reports" (current file) or
        # only in the "have not filed the 2024 PSC Annual Report" note.
        m = (re.search(r"from (\d{4}) PSC Annual Reports", head)
             or re.search(r"not filed the (\d{4}) PSC Annual Report", head))
        source_year = int(m.group(1)) if m else None
        for page in pdf.pages:
            for cells in page.extract_table() or []:
                if len(cells) != 11 or not (cells[0] or "").strip().isdigit():
                    continue  # title, header and footnote rows
                row = {
                    "report_year": int(cells[0]),
                    "psc_id": int(re.sub(r"\s", "", cells[1])),
                    "name": " ".join(cells[2].split()),
                }
                row.update({f: number(c) for f, c in zip(FIELDS, cells[3:])})
                for side in ("utility", "customer"):
                    total = row[f"{side}_total"]
                    for part in ("lead", "unknown", "galvanized"):
                        v = row[f"{side}_{part}"]
                        if v is not None and (total is None or v > total):
                            raise RuntimeError(
                                f"{row['name']}: {side} {part} {v} exceeds total {total} "
                                "— column layout has probably changed"
                            )
                rows.append(row)
    if source_year is None:
        raise RuntimeError("could not read the report year from page 1")
    ids = [r["psc_id"] for r in rows]
    if len(rows) < 500 or len(ids) != len(set(ids)):
        raise RuntimeError(f"expected 500+ unique utilities, parsed {len(rows)}")
    return {"source_year": source_year, "finalized": finalized, "utilities": rows}


def fetch(url: str) -> dict:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=(30, 120))
    response.raise_for_status()
    return parse(response.content) | {"url": url}


def main() -> None:
    data = fetch(URL)
    if data["finalized"] is None:
        raise RuntimeError("current file has no 'Report Finalized' date — layout changed")
    data["earlier"] = []
    for year, url in sorted(EARLIER.items()):
        if year >= data["source_year"]:
            raise RuntimeError(f"EARLIER lists {year}, not before the current {data['source_year']} file")
        old = fetch(url)
        if old["source_year"] != year:
            raise RuntimeError(f"{url} reads as {old['source_year']}, expected {year}")
        data["earlier"].append(old)
    OUTPUT_PATH.write_text(json.dumps(data, indent=1))
    lead = sum((r["utility_lead"] or 0) + (r["customer_lead"] or 0) for r in data["utilities"])
    print(f"Wrote {len(data['utilities'])} utilities ({data['source_year']} reports, "
          f"finalized {data['finalized']}); {lead:,} lead lines statewide to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
