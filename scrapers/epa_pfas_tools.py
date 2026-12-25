"""Pull what EPA's PFAS Analytic Tools hold for the coverage area.

Source: the public ArcGIS feature service behind EPA's PFAS Analytic Tools
(https://echo.epa.gov/trends/pfas-tools). Verified 2026-12-25.

Two things are kept:
  1. Superfund sites where EPA records PFAS detections (layer 2), filtered
     to the eight counties by the layer's own County field.
  2. Record counts, inside the coverage-area envelope, for the two layers
     that would show an industrial PFAS source: Toxics Release Inventory
     on-site releases (layer 6) and discharge monitoring reports (layer 15).
     Both were zero when this was written. The envelope is a rectangle and
     reaches into neighbouring counties, so a non-zero count means "in or
     near the area" — the widget words it that way.

Not kept: the Industry Sectors layer. It lists facilities in industries
that may handle PFAS, which is not evidence that any of them does; naming
them would imply otherwise.

Output: data/raw/epa_pfas_tools.json
"""

import json
from pathlib import Path

import requests

from scrapers.dws_pfas_results import COUNTIES

BASE = ("https://services.arcgis.com/cJ9YHowT8TU7DUyn/ArcGIS/rest/services/"
        "PFAS_Analytic_Tools_Layers/FeatureServer")
USER_AGENT = "wpr-water/0.1 (https://github.com/RowanFlynnPilot/wpr-water)"
OUTPUT_PATH = Path("data/raw/epa_pfas_tools.json")

LAYERS = {"superfund": (2, "PAT_Superfund_Sites_w_PFAS_Detections"),
          "tri_onsite_releases": (6, "PAT_TRI_OnSite_Releases"),
          "discharge_monitoring": (15, "PAT_Discharge_Monitoring_Reports")}
# Same coverage-area envelope as scrapers/dnr_fish_advisories.py
ENVELOPE = {"xmin": -90.93, "ymin": 44.05, "xmax": -88.24, "ymax": 45.95,
            "spatialReference": {"wkid": 4326}}


def get(path: str, **params) -> dict:
    response = requests.get(f"{BASE}{path}", params={"f": "json", **params},
                            headers={"User-Agent": USER_AGENT}, timeout=(30, 120))
    response.raise_for_status()
    payload = response.json()
    if "error" in payload:
        raise RuntimeError(f"{path}: {payload['error']}")
    return payload


def main() -> None:
    # Layer ids are positional; confirm each still carries the expected name.
    names = {layer["id"]: layer["name"] for layer in get("")["layers"]}
    for key, (lid, name) in LAYERS.items():
        if names.get(lid) != name:
            raise RuntimeError(f"layer {lid} is {names.get(lid)!r}, expected {name!r} ({key})")

    in_area = {"geometry": json.dumps(ENVELOPE), "geometryType": "esriGeometryEnvelope",
               "inSR": 4326, "spatialRel": "esriSpatialRelIntersects"}

    statewide = get("/2/query", where="State LIKE '%WI%'", returnCountOnly="true")["count"]
    if statewide == 0:
        raise RuntimeError("no Wisconsin Superfund PFAS sites at all — layer schema has changed")
    features = get("/2/query", where="State LIKE '%WI%'", outFields="*",
                   returnGeometry="false", **in_area)["features"]
    ours = {c.upper() for c in COUNTIES.values()}
    sites = []
    for f in features:
        a = f["attributes"]
        if (a["County"] or "").strip().upper() not in ours:
            continue
        sites.append({
            "name": a["F_Site_Name"].strip(), "epa_id": a["Identifier"], "city": a["City"].strip(),
            "county": a["County"].strip().title(), "npl_status": a["NPL_Status"],
            "url": a["Link"], "lat": a["Latitude"], "lon": a["Longitude"],
        })

    counts = {key: get(f"/{lid}/query", where="1=1", returnCountOnly="true", **in_area)["count"]
              for key, (lid, _) in LAYERS.items() if key != "superfund"}

    OUTPUT_PATH.write_text(json.dumps(
        {"superfund_pfas_sites": sorted(sites, key=lambda s: s["name"]),
         "records_in_or_near_area": counts}, indent=1))
    print(f"Wrote {len(sites)} Superfund PFAS sites; in-or-near-area counts {counts} to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
