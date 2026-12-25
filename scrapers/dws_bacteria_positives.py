"""Pull bacteria-positive samples (E. coli and total coliform) for the
coverage area from the DNR DWS public portal.

Same endpoint as dws_pfas_results, with the portal's own DetectsOnly filter:
bacteria sampling runs to thousands of negative rows per county per year,
and the widget only reports positives. Each row says where the sample was
taken (SampleSourceCode: a well's untreated water, or the distribution
system) and why (SampleTypeDesc) — the transform keeps both; never merge
well and distribution positives.

Total coliform is an indicator that a pathway for contamination may exist;
it is not itself a health threat. E. coli is. Never present them as one.

Portal codes verified 2026-12-24: E. COLI = 3013, Coliform (TCR) = 3100.
Positives come back with UnitsText "POSITIVE" (a few as a count per 100 mL).

Output: data/raw/dws_bacteria_positives.json
"""

import json
import time
from pathlib import Path

from scrapers.dws_pfas_results import COUNTIES, fetch_county

BACTERIA = {"3013": "ecoli", "3100": "coliform"}
SAMPLE_DATE_START = "01/01/2020"
OUTPUT_PATH = Path("data/raw/dws_bacteria_positives.json")


def main() -> None:
    all_rows: list[dict] = []
    for county_code, county_name in COUNTIES.items():
        for code, key in BACTERIA.items():
            rows = fetch_county(county_code, [code], SAMPLE_DATE_START, detects_only=True)
            print(f"{county_name} {key}: {len(rows)} positives")
            all_rows.extend(rows)
            time.sleep(2)

    for code, key in BACTERIA.items():
        if not any(r["ContamCode"] == code for r in all_rows):
            raise RuntimeError(f"bacteria pull returned zero {key} positives across all counties")
    # A detect is "POSITIVE" (presence/absence, ResultAmt 1) or, rarely, a
    # count per 100 mL. Either way the amount is above zero.
    not_positive = [r for r in all_rows if not float(r["ResultAmt"] or 0) > 0]
    if not_positive:
        raise RuntimeError(
            f"{len(not_positive)} DetectsOnly rows carry no positive amount "
            f"(e.g. {not_positive[0]['ResultAmt']!r} {not_positive[0]['UnitsText']!r}) "
            "— portal semantics changed"
        )
    seq_nos = [r["SampleResultSeqNo"] for r in all_rows]
    if len(seq_nos) != len(set(seq_nos)):
        raise RuntimeError("duplicate SampleResultSeqNo across bacteria slices")

    OUTPUT_PATH.write_text(json.dumps(all_rows, indent=1))
    print(f"Wrote {len(all_rows)} bacteria positives to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
