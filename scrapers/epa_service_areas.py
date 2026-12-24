"""Pull EPA's public water system service-area boundaries for the systems in
the coverage area, for the widget's "find my water system by address" lookup.

Source: EPA Office of Water "Water System Boundaries" hosted feature layer
(verified 2026-12-24). Each boundary carries the PWSID we already key on and
a Symbology_Field saying whether the shape came from the utility or state
("System Sourced") or from EPA's model. Modeled shapes are estimates and the
widget must say so.

We ask only for the PWSIDs in the SDWIS inventory pull, in chunks, with the
geometry generalized to about 30 m — ample for telling which system an
address falls in, and small enough to ship as static JSON.

Output: data/raw/epa_service_areas.json
"""

import json
import time
from pathlib import Path

import requests

LAYER_URL = (
    "https://services.arcgis.com/cJ9YHowT8TU7DUyn/ArcGIS/rest/services/"
    "Water_System_Boundaries/FeatureServer/0/query"
)
USER_AGENT = "wpr-water/0.1 (https://github.com/RowanFlynnPilot/wpr-water)"
INVENTORY_PATH = Path("data/raw/sdwis_water_systems.json")
OUTPUT_PATH = Path("data/raw/epa_service_areas.json")
CHUNK = 150


def fetch_chunk(pwsids: list[str]) -> list[dict]:
    ids = ",".join(f"'{p}'" for p in pwsids)
    response = requests.post(
        LAYER_URL,
        data={
            "f": "geojson",
            "where": f"PWSID IN ({ids})",
            "outFields": "PWSID,PWS_Name,Symbology_Field,Service_Area_Type,Original_Data_Provider",
            "outSR": "4326",
            "maxAllowableOffset": "0.0003",
            "geometryPrecision": "5",
        },
        headers={"User-Agent": USER_AGENT},
        timeout=(30, 180),
    )
    response.raise_for_status()
    payload = response.json()
    if "error" in payload:
        raise RuntimeError(payload["error"])
    if payload.get("exceededTransferLimit") or payload.get("properties", {}).get("exceededTransferLimit"):
        raise RuntimeError("exceeded transfer limit; lower CHUNK")
    return payload["features"]


def main() -> None:
    inventory = json.loads(INVENTORY_PATH.read_text())
    pwsids = sorted({s["pwsid"] for s in inventory if s["pws_activity_code"] == "A"})
    features: list[dict] = []
    for i in range(0, len(pwsids), CHUNK):
        features.extend(fetch_chunk(pwsids[i:i + CHUNK]))
        time.sleep(1)

    features = [f for f in features if f.get("geometry")]
    if not features:
        raise RuntimeError("no service-area boundaries returned for the coverage area")
    seen = [f["properties"]["PWSID"] for f in features]
    if len(seen) != len(set(seen)):
        raise RuntimeError("duplicate PWSID among service-area boundaries")

    OUTPUT_PATH.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
    print(f"Wrote {len(features)} service areas for {len(pwsids)} active systems to {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
