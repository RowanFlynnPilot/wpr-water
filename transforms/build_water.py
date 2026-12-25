"""Build widget-ready JSON from raw scraper output.

Inputs (data/raw/):
  dws_pfas_results.json     DNR DWS PFAS sample results (raw ng/L, all analytes)
  sdwis_water_systems.json  EPA SDWIS system inventory
  sdwis_violations.json     EPA SDWIS violations (all contaminant types)
Plus data/editorial.yaml    Human-curated per-system narratives.

Join key: EPA PWSID = "WI" + DNR PwsId[:7] (DNR's 8th digit is a check digit).
Verified against Wausau/Antigo/Merrill/Weston waterworks 2026-07-04.

Outputs (data/processed/):
  pfas_results.json  Slim per-sample records for trend charts
  systems.json       One record per system: identity + PFAS status + violations
  summary.json       Build metadata, thresholds, county rollups

Editorial policy (binding):
  - This tool reports DNR-recorded results and EPA-recorded violations. It
    never computes its own violation determinations; MCL compliance is a
    running-annual-average calculation that belongs to regulators.
  - Non-detects carry value null, never 0. "Between LOD and LOQ" results
    keep their qualifier so the UI can label them as trace/estimated.
"""

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import yaml

from scrapers.dws_pfas_results import COUNTIES
from transforms.digest import build_digest, merge_history, render_markdown

RAW = Path("data/raw")
PROCESSED = Path("data/processed")
EDITORIAL_PATH = Path("data/editorial.yaml")

# Key analytes surfaced on system cards. Order = display order.
# These strings must match DNR's ContamDesc exactly — a near-miss silently
# drops the analyte out of latest/historic_max and into other_detections.
HAZARD_INDEX = "EPA PFAS HAZARD INDEX"  # unitless computed index, not a concentration
KEY_ANALYTES = ["PFOA", "PFOS", HAZARD_INDEX, "PFHXS", "PFNA", "HFPO-DA", "PFBS"]

# DWS chem pull: portal contaminant code -> canonical key (order = display order)
CHEM_KEYS = {
    "1040": "nitrate", "1005": "arsenic", "1030": "lead", "1022": "copper",
    "4010": "radium", "4000": "gross_alpha", "4006": "uranium",
    "2950": "tthm", "2456": "haa5",
}

# Labeled reference values for the chem panel. Lead and copper are action
# levels assessed at the 90th percentile of tap samples — never present a
# single sample against them as a violation.
CHEM_REFERENCES = {
    "nitrate": {"value": 10, "units": "MG/L",
                "label": "Federal & Wisconsin MCL, nitrate as N"},
    "arsenic": {"value": 0.010, "units": "MG/L",
                "label": "Federal MCL, arsenic (0.010 mg/L = 10 µg/L, 2001 rule)"},
    "lead": {"value": 15, "units": "UG/L",
             "label": "Federal action level at the 90th percentile of tap samples "
                      "(drops to 10 µg/L under the 2024 LCRI, compliance 2027) "
                      "— not a single-sample standard"},
    "copper": {"value": 1300, "units": "UG/L",
               "label": "Federal action level at the 90th percentile of tap samples "
                        "— not a single-sample standard"},
    # Radionuclide MCLs (2000 Radionuclides Rule). Compliance is a running
    # annual average at the entry point — a single result is not a violation.
    "radium": {"value": 5, "units": "PCI/L",
               "label": "Federal MCL, combined radium-226 and radium-228"},
    "gross_alpha": {"value": 15, "units": "PCI/L",
                    "label": "Federal MCL, gross alpha excluding radon and uranium"},
    "uranium": {"value": 30, "units": "UG/L", "label": "Federal MCL, uranium"},
    # Disinfection byproducts (Stage 2 DBP Rule). Compliance is a running
    # annual average at each sampling location — a single result is not a
    # violation. DNR's own rows carry the same 80 and 60 in MclText.
    "tthm": {"value": 80, "units": "UG/L",
             "label": "Federal MCL, total trihalomethanes (running annual average)"},
    "haa5": {"value": 60, "units": "UG/L",
             "label": "Federal MCL, five haloacetic acids (running annual average)"},
}

# DWS bacteria pull: portal contaminant code -> per-system block name
BACTERIA_KEYS = {"3013": "ecoli", "3100": "coliform"}

# Regulatory reference values (ng/L). Displayed as labeled reference lines,
# never as violation determinations. Verified 2026-07-04.
THRESHOLDS = {
    "wi_combined_pfoa_pfos": {
        "value": 70,
        "label": "Wisconsin enforceable standard, PFOA + PFOS combined (NR 809, Aug 2022)",
    },
    "federal_mcl_pfoa": {
        "value": 4.0,
        "label": "Federal MCL, PFOA (April 2024 rule; compliance 2029, proposed extension to 2031)",
    },
    "federal_mcl_pfos": {
        "value": 4.0,
        "label": "Federal MCL, PFOS (April 2024 rule; compliance 2029, proposed extension to 2031)",
    },
    "federal_hazard_index": {
        "value": 1.0,
        "label": "Federal Hazard Index MCL (proposed for rescission, May 2026)",
    },
}


def epa_pwsid(dnr_pws_id: str) -> str:
    if len(dnr_pws_id) != 8 or not dnr_pws_id.isdigit():
        raise ValueError(f"unexpected DNR PWS ID format: {dnr_pws_id}")
    return "WI" + dnr_pws_id[:7]


def parse_result(row: dict) -> dict:
    qualifier = row["ResultQualifierCode"]
    # Non-detects are null by policy. A null ResultAmt with another qualifier
    # (chem data has 'Unexplained' rows) is a value DNR did not record —
    # preserved as null with its qualifier, never coerced.
    #
    # DNR writes every non-detect as ResultAmt "0". About 300 chem rows carry
    # the same "0" under another qualifier ("No problem"). A result of 0 is
    # not a measured concentration, so it is null too — flagged, with DNR's
    # qualifier kept, so the UI can say "DNR recorded 0" rather than "<LOD".
    amt = row["ResultAmt"]
    reported_zero = amt is not None and float(amt) == 0 and qualifier != "Non-detect"
    if qualifier == "Non-detect" or amt is None or reported_zero:
        value = None
    else:
        value = float(amt)
    return {
        **({"reported_zero": True} if reported_zero else {}),
        "pws_id_dnr": row["PwsId"],
        "pwsid": epa_pwsid(row["PwsId"]),
        "analyte": row["ContamDesc"],
        "value": value,
        "units": row["UnitsText"],
        "qualifier": qualifier,
        "lod": row["LodText"],
        "loq": row["LoqText"],
        "date": row["SampleDate"][:10],
        "sample_type": row["SampleTypeDesc"],
        "source_id": row["EpaSourceId"],
        "source_code": row["SampleSourceCode"],
        "seq_no": row["SampleResultSeqNo"],
    }


# Direction between the last two sampling rounds. Dates within ROUND_DAYS
# merge into one round (systems sample entry points on consecutive days);
# each round is scored by its highest result across entry points — the same
# convention the trend chart uses. A change must clear both a ratio and an
# absolute floor to count, so lab noise reads as "steady".
ROUND_DAYS = 7
RISE_RATIO, FALL_RATIO, MIN_ABS_CHANGE = 1.2, 0.8, 0.5


def latest_round_row(rows: list[dict]) -> dict:
    """The highest result in the most recent sampling round.

    Systems sample their entry points on consecutive days, so "the last row
    by date" is an arbitrary entry point. Wausau, Nov 2026: EP500 read 4.9
    on the 18th and EP400 read 3.5 on the 19th; reporting 3.5 as "latest"
    understated the system and dropped it from the above-limit list.
    """
    from datetime import date as _date
    last_date = max(r["date"] for r in rows)
    in_round = [
        r for r in rows
        if (_date.fromisoformat(last_date) - _date.fromisoformat(r["date"])).days <= ROUND_DAYS
    ]
    detected = [r for r in in_round if r["value"] is not None]
    if detected:
        return max(detected, key=lambda r: r["value"])
    return max(in_round, key=lambda r: r["date"])


def trend_direction(rows: list[dict]) -> dict | None:
    from datetime import date as _date
    if not rows:
        return None
    by_date: dict[str, list] = defaultdict(list)
    for r in rows:
        by_date[r["date"]].append((r["value"], r["source_id"]))
    rounds: list[list[str]] = []
    for d in sorted(by_date):
        if rounds and (_date.fromisoformat(d) - _date.fromisoformat(rounds[-1][-1])).days <= ROUND_DAYS:
            rounds[-1].append(d)
        else:
            rounds.append([d])
    if len(rounds) < 2:
        return None

    def round_info(dates, only_eps=None):
        """(max value, entry point of that max, entry points sampled) for a round."""
        best_v, best_ep, eps = None, None, set()
        for d in dates:
            for v, ep in by_date[d]:
                eps.add(ep)
                if only_eps is not None and ep not in only_eps:
                    continue
                if v is not None and (best_v is None or v > best_v):
                    best_v, best_ep = v, ep
        return best_v, best_ep, eps

    p_v, p_ep, p_eps = round_info(rounds[-2])
    l_v, _, l_eps = round_info(rounds[-1])
    # Rounds don't always sample the same entry points. If the entry point
    # that produced the prior round's high wasn't sampled again, no direction
    # can honestly be claimed — the elevated source simply wasn't re-tested.
    shared = p_eps & l_eps
    if (p_v is not None and p_ep not in l_eps) or not shared:
        return {
            "direction": "unresampled",
            "latest_value": l_v, "latest_date": rounds[-1][-1],
            "prior_value": p_v, "prior_date": rounds[-2][-1],
            "prior_entry_point": p_ep,
        }
    # Compare like with like: the highest result over the shared entry points.
    prior, _, _ = round_info(rounds[-2], shared)
    latest, _, _ = round_info(rounds[-1], shared)
    if latest is None and prior is None:
        direction = "steady"
    elif latest is None:
        direction = "falling"
    elif prior is None:
        direction = "rising"
    elif latest >= prior * RISE_RATIO and latest - prior >= MIN_ABS_CHANGE:
        direction = "rising"
    elif latest <= prior * FALL_RATIO and prior - latest >= MIN_ABS_CHANGE:
        direction = "falling"
    else:
        direction = "steady"
    return {
        "direction": direction,
        "latest_value": latest, "latest_date": rounds[-1][-1],
        "prior_value": prior, "prior_date": rounds[-2][-1],
    }


def summarize_pfas(results: list[dict]) -> dict:
    """Per-system PFAS block: latest and max per key analyte, combined PFOA+PFOS."""
    by_analyte: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        by_analyte[r["analyte"]].append(r)

    latest, historic_max = {}, {}
    for analyte in KEY_ANALYTES:
        rows = sorted(by_analyte.get(analyte, []), key=lambda r: r["date"])
        if not rows:
            continue
        last = latest_round_row(rows)
        latest[analyte] = {
            "value": last["value"], "units": last["units"],
            "date": last["date"], "qualifier": last["qualifier"],
        }
        detected = [r for r in rows if r["value"] is not None]
        if detected:
            top = max(detected, key=lambda r: r["value"])
            historic_max[analyte] = {
                "value": top["value"], "units": top["units"], "date": top["date"],
            }

    # Latest combined PFOA+PFOS (vs WI 70 ng/L): sum of same-date latest values,
    # non-detects contribute 0 to the sum but are reported as null individually.
    combined = None
    if "PFOA" in latest or "PFOS" in latest:
        combined = round(
            (latest.get("PFOA", {}).get("value") or 0)
            + (latest.get("PFOS", {}).get("value") or 0),
            2,
        )

    # Detections outside the key-analyte panel (e.g. PFHxA, PFBA), max per analyte.
    other_detections = []
    for analyte, rows in sorted(by_analyte.items()):
        if analyte in KEY_ANALYTES:
            continue
        detected = [r for r in rows if r["value"] is not None]
        if detected:
            top = max(detected, key=lambda r: r["value"])
            other_detections.append({
                "analyte": analyte, "max_value": top["value"],
                "units": top["units"], "date": top["date"],
            })
    other_detections.sort(key=lambda d: -d["max_value"])

    dates = sorted(r["date"] for r in results)
    return {
        "sampled": True,
        "first_sample_date": dates[0],
        "latest_sample_date": dates[-1],
        "n_results": len(results),
        "n_detections": sum(1 for r in results if r["value"] is not None),
        "latest": latest,
        "historic_max": historic_max,
        "latest_combined_pfoa_pfos": combined,
        "other_detections": other_detections,
        "trend": {
            a: t for a in ("PFOA", "PFOS")
            if (t := trend_direction(by_analyte.get(a, []))) is not None
        },
    }


# Lead and copper are tap samples: one monitoring round is many homes over
# several weeks. Entry-point contaminants are sampled within days.
CHEM_ROUND_GAP_DAYS = {
    "lead": 45, "copper": 45, "nitrate": ROUND_DAYS, "arsenic": ROUND_DAYS,
    "radium": ROUND_DAYS, "gross_alpha": ROUND_DAYS, "uranium": ROUND_DAYS,
    "tthm": ROUND_DAYS, "haa5": ROUND_DAYS,
}


def surface_water_high(recorded: str) -> float | None:
    """Highest number in one of DNR's typed surface-water result strings,
    used only to order the table — the widget shows the string itself.

    "Jun-12: 1600** / Jul-27: 1770" -> 1770.0; "Sep-9: Non Detect" -> None.
    Each reading is "<date as typed>: <result>"; a result that is neither
    a number nor a non-detect means the format changed, so it raises.
    """
    values = []
    for reading in recorded.split(" / "):
        result = reading.rsplit(": ", 1)[-1].strip()
        if re.fullmatch(r"non ?detect|<\s*\d+(\.\d+)?", result, re.IGNORECASE):
            continue
        m = re.fullmatch(r"(\d+(?:\.\d+)?)\*{0,2}", result)
        if not m or ": " not in reading:
            raise ValueError(f"unreadable surface water result: {recorded!r}")
        values.append(float(m.group(1)))
    return max(values) if values else None


FUNDING_ORDER = {"EC": 0, "LSL": 1, "BASE": 2}


def funding_projects(sdwlp: dict, municipality_map: dict) -> list[dict]:
    """Coverage-area projects on DNR's funding lists, newest year first;
    within a year emerging-contaminant projects, then lead service lines,
    then general ("base") projects.

    One row per project per year, exactly as listed. The same project can
    be on two years' lists, and a list is an estimate or allocation rather
    than a signed loan, so nothing here is ever summed.
    """
    ours = set(COUNTIES.values())
    out = []
    for lst in sdwlp["lists"]:
        for p in lst["projects"]:
            if p["county"] not in ours:
                continue
            if p["municipality"] not in municipality_map:
                raise RuntimeError(
                    f"{p['municipality']} ({p['county']}) is on the SFY {lst['sfy']} funding list "
                    "but not in data/sdwlp_municipality_map.json")
            out.append({"sfy": lst["sfy"], "pwsid": municipality_map[p["municipality"]], "list_url": lst["url"],
                        **{k: v for k, v in p.items() if k not in ("population", "county")}})
    # Lead service line lists carry no county: the hand-reviewed map is the filter.
    for lst in sdwlp.get("lsl_lists", []):
        for p in lst["projects"]:
            if p["municipality"] in municipality_map:
                if "annotated" in p:
                    raise RuntimeError(
                        f"LSL SFY {lst['sfy']} {p['municipality']} {p['project_number']}: DNR wrote a note "
                        f"instead of figures ({p['annotated']!r}); decide by hand how to show it")
                out.append({"sfy": lst["sfy"], "pwsid": municipality_map[p["municipality"]], "list_url": lst["url"],
                            "program": "LSL", "ec_forgiveness": 0, "description": "", **p})
    return sorted(out, key=lambda p: (-p["sfy"], FUNDING_ORDER[p["program"]], -p["requested_cost"]))


def summarize_positives(rows: list[dict]) -> dict:
    """Bacteria-positive samples since 2020 for one organism, split by where the
    sample was taken.

    A well sample is untreated source water; a distribution-system sample is
    water on its way to taps. The two are never merged. A positive sample is
    DNR's lab record, not a violation finding — that takes repeat sampling.
    """
    block = {}
    for label, source in (("distribution", "Distribution System"), ("well", "Well")):
        hits = [r for r in rows if r["SampleSourceCode"] == source]
        dates = sorted(r["SampleDate"][:10] for r in hits)
        if dates:
            # DNR's own sample-type label (Distribution, Repeat, New, ...),
            # passed through as recorded: routine and special-purpose samples
            # are different things and the reader should see which these were.
            types = Counter(r["SampleTypeDesc"] for r in hits)
            block[label] = {
                "positives": len(dates), "first_date": dates[0], "latest_date": dates[-1],
                "types": dict(types.most_common()),
            }
    return block


def latest_round(rows: list[dict], max_gap_days: int) -> list[dict]:
    """Rows of the most recent sampling round: walk back from the last sample
    date for as long as consecutive sample dates are within max_gap_days."""
    from datetime import date as _date
    dates = sorted({r["date"] for r in rows}, reverse=True)
    start = dates[0]
    for d in dates[1:]:
        if (_date.fromisoformat(start) - _date.fromisoformat(d)).days > max_gap_days:
            break
        start = d
    return [r for r in rows if r["date"] >= start]


def summarize_chem(rows: list[dict]) -> dict:
    """Per-system chem block: latest and historic max per contaminant key.

    "Latest" is the highest result in the latest sampling round, never the
    last-dated row: Wausau's last lead tap sample read 0 while the highest of
    that round's 30 samples read 15 µg/L.
    """
    by_key: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_key[r["key"]].append(r)

    block = {}
    for key in CHEM_KEYS.values():
        krows = sorted(by_key.get(key, []), key=lambda r: r["date"])
        if not krows:
            continue
        rnd = latest_round(krows, CHEM_ROUND_GAP_DAYS[key])
        rnd_detected = [r for r in rnd if r["value"] is not None]
        last = max(rnd_detected, key=lambda r: r["value"]) if rnd_detected else rnd[-1]
        entry = {
            "latest": {
                "value": last["value"], "units": last["units"],
                "date": last["date"], "qualifier": last["qualifier"],
                "sample_source": last["source_code"],
                **({"reported_zero": True} if last.get("reported_zero") else {}),
            },
            # the round "latest" was drawn from, so the card can say
            # "highest of N samples" instead of implying a single reading
            "latest_round": {
                "samples": len(rnd),
                "detected": len(rnd_detected),
                "start": rnd[0]["date"], "end": rnd[-1]["date"],
            },
            "n_results": len(krows),
            "n_detections": sum(1 for r in krows if r["value"] is not None),
            "first_sample_date": krows[0]["date"],
        }
        detected = [r for r in krows if r["value"] is not None]
        if detected:
            top = max(detected, key=lambda r: r["value"])
            entry["historic_max"] = {
                "value": top["value"], "units": top["units"], "date": top["date"],
                "sample_source": top["source_code"],
            }
        if key == "nitrate":
            t = trend_direction(krows)
            if t:
                entry["trend"] = t
        block[key] = entry
    return block


def summarize_enforcement(actions: list[dict]) -> dict | None:
    if not actions:
        return None
    dates = sorted(a["enforcement_date"][:10] for a in actions if a["enforcement_date"])
    return {
        "total": len(actions),
        "state": sum(1 for a in actions if a["originator_code"] == "S"),
        "federal": sum(1 for a in actions if a["originator_code"] == "F"),
        "first_date": dates[0] if dates else None,
        "latest_date": dates[-1] if dates else None,
    }


def _echo_date(mdy: str | None) -> str | None:
    if not mdy:
        return None
    m, d, y = mdy.split("/")
    return f"{y}-{m}-{d}"


def summarize_echo(row: dict) -> dict:
    """EPA's precomputed compliance view for one system, as ECHO reports it."""
    contams = [
        part.split("=", 1)[1]
        for part in (row["SDWAContaminantsInCurViol"] or "").split("; ")
        if "=" in part
    ]
    return {
        "serious_violator": row["SeriousViolator"] == "Yes",
        "qtrs_with_vio": int(row["QtrsWithVio"] or 0),
        "qtrs_with_snc": int(row["QtrsWithSNC"] or 0),
        "compl_qtrs_history": row["SDWA3yrComplQtrsHistory"] or None,
        "contaminants_in_cur_viol": contams,
        "last_formal_action": _echo_date(row["SDWDateLastFea"]),
        "last_informal_action": _echo_date(row["SDWDateLastIea"]),
        "pb_ale": row["PbAle"],
        "cu_ale": row["CuAle"],
        # Strict keys on purpose: a renamed ECHO field must fail the build,
        # not quietly become "no deficiencies".
        "significant_deficiencies": int(row["SignificantDeficiencyCount"] or 0),
        "last_sanitary_survey": _echo_date(row["DateLastSansurvey"]),
    }


# Most recent violations carried per system; the rest are summarized in counts.
VIOLATION_DETAIL_CAP = 12


def summarize_violations(violations: list[dict]) -> dict:
    categories: dict[str, int] = defaultdict(int)
    for v in violations:
        categories[v["violation_category_code"]] += 1
    # Unresolved = no return-to-compliance date. Verified against the data
    # 2026-07-04: status codes R/I always carry rtc_date, O/K never do.
    unresolved = [v for v in violations if not v["rtc_date"]]
    unresolved_hb = [v for v in unresolved if v["is_health_based_ind"] == "Y"]
    dates = sorted(
        v["compl_per_begin_date"][:10] for v in violations if v["compl_per_begin_date"]
    )

    by_recent = sorted(violations, key=lambda v: v["compl_per_begin_date"], reverse=True)
    detail = [
        {
            "begin_date": v["compl_per_begin_date"][:10],
            "category": v["violation_category_code"],
            "health_based": v["is_health_based_ind"] == "Y",
            "resolved": bool(v["rtc_date"]),
            "rtc_date": v["rtc_date"][:10] if v["rtc_date"] else None,
            "rule_code": v["rule_code"],
            "contaminant_code": v["contaminant_code"],
            "pn_tier": v["public_notification_tier"],
        }
        for v in by_recent[:VIOLATION_DETAIL_CAP]
    ]

    return {
        "total": len(violations),
        "health_based": sum(1 for v in violations if v["is_health_based_ind"] == "Y"),
        "unresolved": len(unresolved),
        "unresolved_health_based": len(unresolved_hb),
        "since_2020": sum(1 for d in dates if d >= "2020-01-01"),
        "latest_date": dates[-1] if dates else None,
        "oldest_unresolved_date": min(
            (v["compl_per_begin_date"][:10] for v in unresolved), default=None
        ),
        "oldest_unresolved_hb_date": min(
            (v["compl_per_begin_date"][:10] for v in unresolved_hb), default=None
        ),
        "categories": dict(categories),
        "detail": detail,
        "detail_omitted": max(0, len(violations) - VIOLATION_DETAIL_CAP),
    }


def main() -> None:
    raw_results = json.loads((RAW / "dws_pfas_results.json").read_text())
    raw_chem = json.loads((RAW / "dws_chem_results.json").read_text())
    raw_advisories = json.loads((RAW / "dnr_fish_advisories.json").read_text())
    raw_echo = json.loads((RAW / "echo_sdwa.json").read_text())
    raw_enforcement = json.loads((RAW / "sdwis_enforcement.json").read_text())
    raw_private_wells = json.loads((RAW / "uwsp_private_wells.json").read_text())
    raw_brrts = json.loads((RAW / "dnr_brrts_sites.json").read_text())
    raw_pfas_sites = json.loads((RAW / "dnr_pfas_sites.json").read_text())
    epa_pfas = json.loads((RAW / "epa_pfas_tools.json").read_text())
    # Rivers, lakes and streams: one record per site per sample year, DNR's
    # typed result strings passed through as recorded.
    surface_water = sorted(
        (
            {
                "site": r["PRIMARY_STATION_NAME"].strip(), "county": r["county"],
                "year": r["DATE_YEAR"], "monitoring": r["TYPE_SPECIFIC_CODE"],
                "pfos": r["PFOS_MEASURE"].strip(), "pfoa": r["PFOA_MEASURE"].strip(),
                "pfos_high": surface_water_high(r["PFOS_MEASURE"]),
                "pfoa_high": surface_water_high(r["PFOA_MEASURE"]),
                "dnr_note": r["COMMENTS"], "report_url": r["PDF_PRIMARY_LINK"],
                "lat": r["lat"], "lon": r["lon"],
            }
            for r in json.loads((RAW / "dnr_surface_water_pfas.json").read_text())
        ),
        key=lambda x: -max(x["pfos_high"] or 0, x["pfoa_high"] or 0),
    )
    raw_bacteria = json.loads((RAW / "dws_bacteria_positives.json").read_text())
    unknown_sources = {r["SampleSourceCode"] for r in raw_bacteria} - {"Distribution System", "Well"}
    if unknown_sources:
        raise RuntimeError(f"bacteria rows with an unhandled sample source: {unknown_sources}")
    # (pwsid, "ecoli" | "coliform") -> rows. The two organisms are never pooled.
    bacteria_by_system: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in raw_bacteria:
        bacteria_by_system[(epa_pwsid(r["PwsId"]), BACTERIA_KEYS[r["ContamCode"]])].append(r)
    psc = json.loads((RAW / "psc_lead_service_lines.json").read_text())
    psc_by_id = {u["psc_id"]: u for u in psc["utilities"]}
    psc_earlier = {
        f["source_year"]: {u["psc_id"]: u for u in f["utilities"]} for f in psc["earlier"]
    }
    # Hand-reviewed PWSID -> PSC utility id. A mapped utility missing from the
    # PSC file is a broken mapping or a changed file: fail, don't skip.
    psc_map = json.loads(Path("data/psc_utility_map.json").read_text())
    # DNR Safe Drinking Water Loan Program funding lists, coverage-area rows.
    # Hand-reviewed municipality -> PWSID; an unmapped municipality in our
    # counties fails the build rather than dropping a funded project.
    sdwlp = json.loads((RAW / "dnr_sdwlp_funding.json").read_text())
    sdwlp_map = json.loads(Path("data/sdwlp_municipality_map.json").read_text())
    funding = funding_projects(sdwlp, sdwlp_map)
    sdwis_systems = json.loads((RAW / "sdwis_water_systems.json").read_text())
    raw_violations = json.loads((RAW / "sdwis_violations.json").read_text())
    editorial = yaml.safe_load(EDITORIAL_PATH.read_text()) or {}

    results = [parse_result(r) for r in raw_results]

    # A KEY_ANALYTES string that doesn't match DNR's ContamDesc fails silently:
    # the analyte drops out of latest/historic_max and reappears in
    # other_detections. Catch the drift here instead of in the widget.
    seen = {r["analyte"] for r in results}
    missing = [a for a in KEY_ANALYTES if a not in seen]
    if missing:
        raise RuntimeError(
            f"key analytes absent from DNR results — name drift? {missing}"
        )

    results_by_pwsid: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        results_by_pwsid[r["pwsid"]].append(r)

    chem_results = [
        parse_result(r) | {"key": CHEM_KEYS[r["ContamCode"]]} for r in raw_chem
    ]
    chem_by_pwsid: dict[str, list[dict]] = defaultdict(list)
    for r in chem_results:
        chem_by_pwsid[r["pwsid"]].append(r)

    violations_by_pwsid: dict[str, list[dict]] = defaultdict(list)
    for v in raw_violations:
        violations_by_pwsid[v["pwsid"]].append(v)

    echo_by_pwsid = {r["PWSId"]: r for r in raw_echo}

    enforcement_by_pwsid: dict[str, list[dict]] = defaultdict(list)
    for a in raw_enforcement:
        enforcement_by_pwsid[a["pwsid"]].append(a)

    # DNR identity fields for systems with PFAS results (fresher than SDWIS)
    dnr_identity: dict[str, dict] = {}
    for row in raw_results:
        pid = epa_pwsid(row["PwsId"])
        dnr_identity[pid] = {
            "pws_id_dnr": row["PwsId"],
            "name": row["PwsName"],
            "county": row["CountyName"],
            "type": row["PwsTypeDesc"],
            "population": int(row["Population"]) if row["Population"] else None,
            "status": row["DsStatusDesc"],
        }

    systems = []
    for s in sdwis_systems:
        pid = s["pwsid"]
        has_pfas = pid in results_by_pwsid
        if s["pws_activity_code"] != "A" and not has_pfas:
            continue
        dnr = dnr_identity.get(pid, {})
        record = {
            "pwsid": pid,
            "pws_id_dnr": dnr.get("pws_id_dnr"),
            "name": dnr.get("name") or s["pws_name"],
            "county": dnr.get("county") or s["_county_served"],
            "type_code": s["pws_type_code"],
            "type": dnr.get("type"),
            "population": dnr.get("population") or (
                int(s["population_served_count"]) if s["population_served_count"] else None
            ),
            "city_served": s["city_served"],
            "owner_type_code": s["owner_type_code"],
            "primary_source_code": s["primary_source_code"],
            "active": s["pws_activity_code"] == "A",
            "pfas": summarize_pfas(results_by_pwsid[pid]) if has_pfas else {"sampled": False},
            "violations": summarize_violations(violations_by_pwsid.get(pid, [])),
        }
        if pid in chem_by_pwsid:
            record["chem"] = summarize_chem(chem_by_pwsid[pid])
        if pid in echo_by_pwsid:
            echo = summarize_echo(echo_by_pwsid[pid])
            # Only carry ECHO blocks with signal; all-zero blocks on 730
            # systems are dead payload weight.
            if (echo["serious_violator"] or echo["qtrs_with_vio"] > 0
                    or echo["last_formal_action"] or echo["last_informal_action"]
                    or echo["pb_ale"] or echo["cu_ale"]
                    or echo["significant_deficiencies"] > 0):
                record["echo"] = echo
        enf = summarize_enforcement(enforcement_by_pwsid.get(pid, []))
        if enf:
            record["violations"]["enforcement"] = enf
        if any(p["pwsid"] == pid for p in funding):
            record["funding"] = [p for p in funding if p["pwsid"] == pid]
        for organism in BACTERIA_KEYS.values():
            if (pid, organism) in bacteria_by_system:
                record[organism] = summarize_positives(bacteria_by_system[(pid, organism)])
        if pid in psc_map:
            u = psc_by_id[psc_map[pid]["psc_id"]]
            # Utility-owned and customer-owned sides are counted separately by
            # the PSC; one physical line has both, so the two are never summed.
            def sides(row: dict) -> dict:
                return {side: {part: row[f"{side}_{part}"] for part in ("total", "lead", "unknown", "galvanized")}
                        for side in ("utility", "customer")}

            record["service_lines"] = {
                "report_year": u["report_year"],
                **sides(u),
                # Earlier PSC files, oldest first. A count can fall because
                # lines were replaced or because the inventory was corrected,
                # and can rise as unknown lines are identified — the UI says so.
                "earlier": [
                    {"report_year": old["report_year"], **sides(old)}
                    for old in (psc_earlier[year][psc_map[pid]["psc_id"]] for year in sorted(psc_earlier))
                ],
            }
        if dnr.get("pws_id_dnr") in editorial:
            record["editorial"] = editorial[dnr["pws_id_dnr"]]
        systems.append(record)

    orphans = set(results_by_pwsid) - {s["pwsid"] for s in systems}
    if orphans:
        raise RuntimeError(f"PFAS results for systems missing from SDWIS inventory: {orphans}")

    systems.sort(key=lambda s: (s["county"], -(s["population"] or 0)))

    county_rollup: dict[str, dict] = defaultdict(
        lambda: {"systems": 0, "sampled_for_pfas": 0, "with_pfas_detections": 0,
                 "with_unresolved_violations": 0,
                 "population_served": 0, "population_pfas_sampled": 0}
    )
    for s in systems:
        c = county_rollup[s["county"]]
        c["systems"] += 1
        # Population coverage counts active systems only. Populations of
        # overlapping systems (e.g. a school inside a city) can double-count;
        # this is a served-population figure, not a census one.
        pop = (s["population"] or 0) if s["active"] else 0
        c["population_served"] += pop
        if s["pfas"]["sampled"]:
            c["sampled_for_pfas"] += 1
            c["population_pfas_sampled"] += pop
            if s["pfas"]["n_detections"] > 0:
                c["with_pfas_detections"] += 1
        if s["violations"]["unresolved"] > 0:
            c["with_unresolved_violations"] += 1

    # Fish consumption advisories: dedup geometry rows by ROI_SEQ_NO, keep
    # PFAS-related designations as DNR/DHS recorded them. ROI_START_DATE of
    # epoch 0 is a placeholder, not a real effective date.
    advisories = {}
    for a in raw_advisories:
        if "PFOS" not in (a["ROI_SUBTYPE"] or "") and "PFAS" not in (a["ROI_SUBTYPE"] or ""):
            continue
        advisories[a["ROI_SEQ_NO"]] = {
            "name": a["ROI_SHORT_NAME"],
            "description": a["ROI_DESC"],
            "contaminants": a["ROI_SUBTYPE_DESC"],
            "advice_type": a["ROI_CODE_DESC"],
            "effective": (
                datetime.fromtimestamp(a["ROI_START_DATE"] / 1000, tz=timezone.utc)
                .date().isoformat()
                if a["ROI_START_DATE"] else None
            ),
            "wbic": a["WBIC"],
        }
    advisory_list = sorted(
        advisories.values(), key=lambda a: a["effective"] or "", reverse=True
    )

    chem_orphans = set(chem_by_pwsid) - {s["pwsid"] for s in systems}
    if chem_orphans:
        print(f"note: chem results for {len(chem_orphans)} systems outside the "
              f"inventory (inactive, no PFAS) — not attached")

    # UWSP CWSE private-well aggregates: voluntary homeowner samples since
    # 1985, county-level; context only, no per-well or time-resolved data.
    # Layer schemas differ: nitrate carries EXCEEDENCE (% over 10 mg/L),
    # bacteria carries coliform counts/positivity. The arsenic layer has no
    # exceedance or unit metadata, so it stays in raw only — not displayed.
    private_wells: dict[str, dict] = defaultdict(dict)
    for row in raw_private_wells:
        county = row["Location"].replace(" County", "")
        if row["_parameter"] == "nitrate":
            private_wells[county]["nitrate"] = {
                "samples": row["SAMPLES"],
                "average": round(row["AVERAGE"], 2) if row["AVERAGE"] is not None else None,
                "median": row["MEDIAN"],
                "max": row["MAXIMUM"],
                "exceedance_pct": row["EXCEEDENCE"],
            }
        elif row["_parameter"] == "bacteria":
            private_wells[county]["bacteria"] = {
                "samples": row["BACT_SAMP"],
                "positive_pct": row["POSITIVE"],
            }
    for county, block in private_wells.items():
        if county in county_rollup:
            county_rollup[county]["private_wells"] = block

    # DNR's PFAS-specific open sites (EM_PFAS layer 1), already county-filtered.
    for county in county_rollup:
        county_rollup[county]["pfas_sites"] = sum(
            1 for s in raw_pfas_sites if s["county"] == county
        )
    pfas_sites = sorted(raw_pfas_sites, key=lambda s: (s["county"], s["name"] or ""))

    summary = {
        "built_at": datetime.now(timezone.utc).isoformat(),
        # when the scrapers ran — what "data as of" means to a reader
        "pulled_at": json.loads((RAW / "pulled_at.json").read_text())["pulled_at"],
        "thresholds": THRESHOLDS,
        "chem_references": CHEM_REFERENCES,
        "counts": {
            "systems": len(systems),
            "pfas_results": len(results),
            "chem_results": len(chem_results),
            "violations": len(raw_violations),
        },
        "counties": dict(sorted(county_rollup.items())),
        "fish_advisories": advisory_list,
        "pfas_sites": pfas_sites,
        # EPA PFAS Analytic Tools: Superfund sites with PFAS detections in the
        # eight counties, and counts of industrial-source records in or near
        # the coverage area (a rectangle, so "near" is literal).
        "epa_pfas": epa_pfas,
        "surface_water_pfas": surface_water,
        "funding": {
            "lists": [{"sfy": l["sfy"], "kind": kind, "as_of": l["as_of"], "url": l["url"]}
                      for kind, key in (("main list", "lists"), ("lead service line list", "lsl_lists"))
                      for l in sdwlp[key]],
            "projects": funding,
        },
        "service_lines_source": {
            "source_year": psc["source_year"], "finalized": psc["finalized"], "url": psc["url"],
        },
        # Open DNR cleanup activities (BRRTS layer 101) by city — all activity
        # types, not PFAS-specific; the layer carries no substance field.
        "cleanup_sites_by_city": dict(sorted(
            (city, sum(1 for s in raw_brrts
                       if (s["LOC_CITY"] or "").strip().upper() == city))
            for city in {(s["LOC_CITY"] or "").strip().upper() for s in raw_brrts}
            if city
        )),
        "data_notes": {
            "dws": "DNR DWS portal data, current as of ~10 p.m. the prior day.",
            "sdwis": "EPA SDWIS federal data refreshes quarterly; violations can lag DNR records.",
            "non_detects": "Non-detect results carry value null; qualifier and LOD are preserved.",
        },
    }

    # Sanity guard: a scraper that silently returns a fraction of the data
    # (schema drift, partial response) must not overwrite a good build.
    if not advisory_list:
        raise RuntimeError("zero PFAS fish advisories matched — ROI_SUBTYPE drift?")
    prev_path = PROCESSED / "summary.json"
    if prev_path.exists():
        prev = json.loads(prev_path.read_text())
        for key, new in summary["counts"].items():
            old = prev.get("counts", {}).get(key)
            if old and new < old * 0.75:
                raise RuntimeError(
                    f"{key} dropped from {old} to {new} (>25%) vs the previous build "
                    "— refusing to publish; check the scrapers"
                )
        vanished = set(prev.get("counties", {})) - set(county_rollup)
        if vanished:
            raise RuntimeError(f"counties vanished vs the previous build: {sorted(vanished)}")

    # What changed since the previous build — computed before it is overwritten.
    prev_systems_path = PROCESSED / "systems.json"
    digest_path = PROCESSED / "digest.json"
    if prev_systems_path.exists() and prev_path.exists():
        prev_summary = json.loads(prev_path.read_text())
        digest = build_digest(
            json.loads(prev_systems_path.read_text()), systems,
            prev_summary.get("pulled_at") or prev_summary["built_at"], summary["pulled_at"],
            CHEM_REFERENCES,
        )
        history = json.loads(digest_path.read_text()) if digest_path.exists() else None
        history = merge_history(history, digest, summary["pulled_at"])
        digest_path.write_text(json.dumps(history, indent=1))
        if history["digests"]:
            (PROCESSED / "digest.md").write_text(
                render_markdown(history["digests"][0]), encoding="utf-8"
            )
        print(f"digest: {len(digest['events'])} changes since {digest['from'][:10]}")

    PROCESSED.mkdir(parents=True, exist_ok=True)
    (PROCESSED / "pfas_results.json").write_text(json.dumps(results))
    (PROCESSED / "chem_results.json").write_text(json.dumps(chem_results))

    # Service-area shapes for the address lookup: only systems in this build.
    # "sourced" = the utility or state supplied the shape; otherwise it is
    # EPA's modeled estimate and the widget labels it that way.
    in_build = {s["pwsid"] for s in systems}
    areas = [
        {
            "pwsid": f["properties"]["PWSID"],
            "sourced": f["properties"]["Symbology_Field"] == "System Sourced",
            "polygons": (f["geometry"]["coordinates"] if f["geometry"]["type"] == "MultiPolygon"
                         else [f["geometry"]["coordinates"]]),
        }
        for f in json.loads((RAW / "epa_service_areas.json").read_text())["features"]
        if f["properties"]["PWSID"] in in_build
    ]
    if not areas:
        raise RuntimeError("no service areas matched the systems in this build")
    (PROCESSED / "service_areas.json").write_text(json.dumps(areas, separators=(",", ":")))
    (PROCESSED / "systems.json").write_text(json.dumps(systems, indent=1))
    (PROCESSED / "summary.json").write_text(json.dumps(summary, indent=1))
    print(f"systems: {len(systems)} | pfas results: {len(results)} | "
          f"chem results: {len(chem_results)} | violations: {len(raw_violations)}")
    for county, c in sorted(county_rollup.items()):
        print(f"  {county:10} systems:{c['systems']:4}  sampled:{c['sampled_for_pfas']:4}  "
              f"detections:{c['with_pfas_detections']:4}  unresolved viol:{c['with_unresolved_violations']:3}")


if __name__ == "__main__":
    main()
