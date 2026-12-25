"""Pull DNR's PFOS and PFOA results for rivers, lakes and streams in the
coverage area.

Source: DNR EM_PFAS map service, layer 10 ("PFAS Sample Sites - Surface
Water and Fish Tissue"), the layer behind DNR's PFAS Interactive Data
Viewer. Verified 2026-12-25. DNR's own description says the layer exists for
that viewer and can change or disappear without notice — so the layer name
and field names are checked on every run and a change fails the scrape.

One feature is one site in one sample year. PFOS and PFOA arrive as text
DNR staff typed ("Jul-27: 69.5", "Jun-12: 1600** / Jul-27: 1770",
"Sep-9: Non Detect"); they are kept verbatim here and read by the transform.

The layer has no county field. Counties come from the Census Bureau's
TIGERweb county boundaries by point-in-polygon; sites outside the eight
counties are dropped.

These are surface waters, not drinking water. Drinking-water limits do not
apply to them and the widget must not chart them against those limits.

Output: data/raw/dnr_surface_water_pfas.json
"""

import json
from pathlib import Path

import requests

from scrapers.dws_pfas_results import COUNTIES

LAYER_URL = ("https://dnrmaps.wi.gov/arcgis2/rest/services/EM_PFAS/"
             "EM_PFAS_MAPLAYERS_PUBLIC_EXT/MapServer/10")
LAYER_NAME = "PFAS Sample Sites - Surface Water and Fish Tissue"
COUNTY_URL = "https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/State_County/MapServer/1"
USER_AGENT = "wpr-water/0.1 (https://github.com/RowanFlynnPilot/wpr-water)"
OUTPUT_PATH = Path("data/raw/dnr_surface_water_pfas.json")

FIELDS = ["PRIMARY_STATION_NAME", "TYPE_SPECIFIC_CODE", "DATE_YEAR", "SURFACE_WATER_FLAG",
          "FISH_FLAG", "PFOS_MEASURE", "PFOA_MEASURE", "COMMENTS", "PDF_PRIMARY_LINK"]
# Same coverage-area envelope as scrapers/dnr_fish_advisories.py
ENVELOPE = {"xmin": -90.93, "ymin": 44.05, "xmax": -88.24, "ymax": 45.95,
            "spatialReference": {"wkid": 4326}}


def get(url: str, **params) -> dict:
    response = requests.get(url, params={"f": "json", **params},
                            headers={"User-Agent": USER_AGENT}, timeout=(30, 120))
    response.raise_for_status()
    payload = response.json()
    if "error" in payload:
        raise RuntimeError(f"{url}: {payload['error']}")
    return payload


def in_ring(lon: float, lat: float, ring: list) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def county_of(lon: float, lat: float, counties: dict) -> str | None:
    """Even-odd across all of a county's rings, so holes are handled."""
    for name, rings in counties.items():
        if sum(in_ring(lon, lat, ring) for ring in rings) % 2 == 1:
            return name
    return None


def main() -> None:
    meta = get(LAYER_URL)
    if meta["name"] != LAYER_NAME:
        raise RuntimeError(f"layer 10 is now {meta['name']!r}, expected {LAYER_NAME!r}")
    missing = set(FIELDS) - {f["name"] for f in meta["fields"]}
    if missing:
        raise RuntimeError(f"layer 10 no longer has fields {sorted(missing)}")

    if get(COUNTY_URL)["name"] != "Counties":
        raise RuntimeError("TIGERweb State_County layer 1 is no longer 'Counties'")
    names = ",".join(f"'{c}'" for c in COUNTIES.values())
    boundaries = get(f"{COUNTY_URL}/query", where=f"STATE='55' AND BASENAME IN ({names})",
                     outFields="BASENAME", outSR=4326)["features"]
    counties = {f["attributes"]["BASENAME"]: f["geometry"]["rings"] for f in boundaries}
    if set(counties) != set(COUNTIES.values()):
        raise RuntimeError(f"county boundaries returned {sorted(counties)}")

    features = get(f"{LAYER_URL}/query", where="1=1", outFields=",".join(FIELDS),
                   geometry=json.dumps(ENVELOPE), geometryType="esriGeometryEnvelope",
                   inSR=4326, spatialRel="esriSpatialRelIntersects", outSR=4326)
    if features.get("exceededTransferLimit"):
        raise RuntimeError("layer 10 result was truncated — add paging")

    sites = []
    for f in features["features"]:
        lon, lat = f["geometry"]["x"], f["geometry"]["y"]
        county = county_of(lon, lat, counties)
        if county:
            sites.append({**f["attributes"], "county": county,
                          "lon": round(lon, 5), "lat": round(lat, 5)})
    if not sites:
        raise RuntimeError("no surface water PFAS sites in the eight counties")

    sites.sort(key=lambda s: (s["county"], s["PRIMARY_STATION_NAME"], s["DATE_YEAR"]))
    OUTPUT_PATH.write_text(json.dumps(sites, indent=1))
    print(f"Wrote {len(sites)} site-years in the eight counties "
          f"(of {len(features['features'])} in the envelope) to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
