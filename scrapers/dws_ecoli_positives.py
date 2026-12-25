"""Pull E. coli-positive samples for the coverage area from the DNR DWS
public portal.

Same endpoint as dws_pfas_results, with the portal's own DetectsOnly filter:
bacteria sampling runs to thousands of negative rows per county per year,
and the widget only reports positives. Each row says where the sample was
taken (SampleSourceCode: a well's untreated water, or the distribution
system) — the transform keeps that distinction; never merge the two.

Portal code verified 2026-12-24: E. COLI = 3013. Positives come back with
UnitsText "POSITIVE" (a few as a count per 100 mL).

Output: data/raw/dws_ecoli_positives.json
"""

import json
import time
from pathlib import Path

from scrapers.dws_pfas_results import COUNTIES, fetch_county

ECOLI_CODE = "3013"
SAMPLE_DATE_START = "01/01/2020"
OUTPUT_PATH = Path("data/raw/dws_ecoli_positives.json")


def main() -> None:
    all_rows: list[dict] = []
    for county_code, county_name in COUNTIES.items():
        rows = fetch_county(county_code, [ECOLI_CODE], SAMPLE_DATE_START, detects_only=True)
        print(f"{county_name}: {len(rows)} E. coli positives")
        all_rows.extend(rows)
        time.sleep(2)

    if not all_rows:
        raise RuntimeError("E. coli pull returned zero positives across all counties")
    # A detect is "POSITIVE" (presence/absence, ResultAmt 1) or, rarely, a
    # count per 100 mL. Either way the amount is above zero.
    not_positive = [r for r in all_rows if not float(r["ResultAmt"] or 0) > 0]
    if not_positive:
        raise RuntimeError(
            f"{len(not_positive)} DetectsOnly rows carry no positive amount "
            f"(e.g. {not_positive[0]['ResultAmt']!r} {not_positive[0]['UnitsText']!r}) "
            "— portal semantics changed"
        )

    OUTPUT_PATH.write_text(json.dumps(all_rows, indent=1))
    print(f"Wrote {len(all_rows)} E. coli positives to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
