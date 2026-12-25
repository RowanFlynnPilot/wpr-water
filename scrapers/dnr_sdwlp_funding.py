"""Pull DNR's Safe Drinking Water Loan Program funding lists: which water
projects the state has lined up low-interest loans and loan forgiveness for.

Source: one PDF per state fiscal year (SFY, July to June), e.g.
https://dnr.wisconsin.gov/sites/default/files/topic/Aid/loans/fundingList/SDWLP_SFY2026_Funding_List.pdf
Index page: https://dnr.wisconsin.gov/aid/projectListsIUPs.html

What is read, per PDF:
  - the primary funding list (the table with a "Program" column: BASE, or EC
    for emerging contaminants such as PFAS), every project statewide;
  - the emerging-contaminants detail list, only to fill in project
    descriptions the primary list leaves blank.
The separate lead-service-line table is not read.

A funding list is DNR's estimate of what each project is eligible for in
that year. It is NOT a record of a signed loan, and the same project can
sit on more than one year's list — amounts are never summed across years.

Guards: the "Requested Project Costs" column must add up to the PDF's own
TOTALS row, and every EC project must appear on the EC detail list. A
layout change fails the scrape.

Run by hand when DNR publishes a final list (usually December), not in the
weekly cron: add the new year to LISTS. Only years with the 2025-2026
layout are listed. SFY 2023 has different columns, SFY 2024 is no longer
posted, and SFY 2027 was still a draft in a new layout on 2026-12-25 —
adding it means checking this parser against the final PDF.

Output: data/raw/dnr_sdwlp_funding.json
"""

import io
import json
import re
from pathlib import Path

import pdfplumber
import requests

URL = "https://dnr.wisconsin.gov/sites/default/files/topic/Aid/loans/fundingList/SDWLP_SFY{sfy}_Funding_List.pdf"
LISTS = [2025, 2026]
USER_AGENT = "wpr-water/0.1 (https://github.com/RowanFlynnPilot/wpr-water)"
OUTPUT_PATH = Path("data/raw/dnr_sdwlp_funding.json")

# normalized header -> output field, primary list
COLUMNS = {
    "Program": "program", "Municipality": "municipality", "Project Number": "project_number",
    "Project Description": "description", "County": "county", "Population": "population",
    "Requested Project Costs": "requested_cost", "Estimated Loan Amount": "loan_amount",
    "BIL-EC PF Estimate": "ec_forgiveness", "General PF Estimate": "general_forgiveness",
    "Total Estimated PF": "total_forgiveness",
}
MONEY = ("requested_cost", "loan_amount", "ec_forgiveness", "general_forgiveness", "total_forgiveness")
PROJECT_NUMBER = re.compile(r"\d{4}-\d{2}")


def clean(cell) -> str:
    return re.sub(r"\s+", " ", cell or "").strip()


def header_name(cell) -> str:
    """'BIL-EC PF Estimate5' -> 'BIL-EC PF Estimate' (drop footnote digits)."""
    return re.sub(r"\d+$", "", clean(cell)).strip()


def municipality_name(text: str) -> str:
    """Drop footnote marks DNR runs onto the name: "RHINELANDER, CITY OF1,2"
    -> "RHINELANDER, CITY OF". A digit after "#" is part of the name
    ("THREE LAKES SD #1") and stays."""
    return re.sub(r"(?<=[A-Za-z])[\d,]+$", "", text).strip()


def amount(text: str) -> int:
    """'$ 1 ,423,960' -> 1423960; '$ -' and '$0' -> 0. The PDF splits digits."""
    digits = re.sub(r"[\s$,]", "", text)
    if digits in ("-", ""):
        return 0
    if not digits.isdigit():
        raise ValueError(f"not a dollar amount: {text!r}")
    return int(digits)


def tables(pdf):
    """Yield (header names, data rows) for each table that has a Municipality column."""
    for page in pdf.pages:
        for table in page.extract_tables():
            for i, row in enumerate(table):
                names = [header_name(c) for c in row]
                if "Municipality" in names and "Project Number" in names:
                    yield names, table[i + 1:]
                    break


def parse(pdf_bytes: bytes, sfy: int) -> dict:
    projects, ec_descriptions, stated_total = [], {}, None
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        first_lines = (pdf.pages[0].extract_text() or "").split("\n")[:2]
        if f"SFY {sfy} FINAL FUNDING LIST" not in first_lines[0]:
            raise RuntimeError(f"SFY {sfy}: page 1 is titled {first_lines[0]!r}, not a final funding list")
        for names, rows in tables(pdf):
            if "Priority Score" not in names:
                continue  # lead-service-line and late-application tables
            col = {name: names.index(name) for name in names if name}
            if "Program" not in col:
                if "BIL-EC PF Estimate" not in col:
                    raise RuntimeError(f"SFY {sfy}: unrecognized scored table {names}")
                for row in rows:
                    if PROJECT_NUMBER.fullmatch(clean(row[col["Project Number"]])):
                        ec_descriptions[clean(row[col["Project Number"]])] = clean(row[col["Project Description"]])
                continue
            missing = set(COLUMNS) - set(col)
            if missing:
                raise RuntimeError(f"SFY {sfy}: primary list lacks columns {sorted(missing)}")
            for row in rows:
                cells = {field: clean(row[col[name]]) for name, field in COLUMNS.items()}
                if "TOTALS" in [clean(c) for c in row]:
                    stated_total = amount(cells["requested_cost"])
                    continue
                if not PROJECT_NUMBER.fullmatch(cells["project_number"]):
                    continue
                if cells["program"] not in ("BASE", "EC"):
                    raise RuntimeError(f"SFY {sfy}: unknown program {cells['program']!r}")
                projects.append({
                    **cells,
                    "municipality": municipality_name(cells["municipality"]),
                    "population": int(cells["population"].replace(",", "").replace(" ", "")),
                    **{field: amount(cells[field]) for field in MONEY},
                })

    if not projects or stated_total is None:
        raise RuntimeError(f"SFY {sfy}: found {len(projects)} projects and totals row {stated_total}")
    summed = sum(p["requested_cost"] for p in projects)
    if summed != stated_total:
        raise RuntimeError(f"SFY {sfy}: requested costs add to {summed:,}, PDF says {stated_total:,}")
    for p in projects:
        if p["program"] == "EC":
            if p["project_number"] not in ec_descriptions:
                raise RuntimeError(f"SFY {sfy}: EC project {p['project_number']} is not on the EC detail list")
            p["description"] = p["description"] or ec_descriptions[p["project_number"]]
    return {"sfy": sfy, "title": clean(first_lines[0]), "as_of": clean(first_lines[1]), "projects": projects}


def main() -> None:
    lists = []
    for sfy in LISTS:
        url = URL.format(sfy=sfy)
        response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=(30, 120))
        response.raise_for_status()
        parsed = parse(response.content, sfy) | {"url": url}
        print(f"SFY {sfy} ({parsed['as_of']}): {len(parsed['projects'])} projects, "
              f"{sum(p['program'] == 'EC' for p in parsed['projects'])} emerging-contaminant")
        lists.append(parsed)
    OUTPUT_PATH.write_text(json.dumps({"lists": lists}, indent=1))
    print(f"Wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
