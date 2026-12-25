"""What changed between two builds of systems.json.

Pure functions: build_water calls build_digest with the previous build's
systems (read before it is overwritten) and the new ones. The result feeds
the widget's "What changed" panel and a plain-text digest.md a reporter or
newsletter can lift.

Same editorial line as everywhere else: events report what DNR and EPA
recorded. "Crossed above the limit" compares a sample with a labeled
reference value; it is not a compliance finding.
"""

FEDERAL_MCL = 4.0
HAZARD_INDEX = "EPA PFAS HAZARD INDEX"
KEEP_DIGESTS = 12

# Contaminants whose new results are announced when above the reference
# value. Lead and copper are left out on purpose: a single tap sample over
# the action level means little, and EPA's own exceedance flag is reported
# separately below.
CHEM_WATCH = {
    "nitrate": "nitrate", "arsenic": "arsenic", "radium": "radium (226 + 228)",
    "gross_alpha": "gross alpha", "uranium": "uranium",
    "tthm": "total trihalomethanes", "haa5": "haloacetic acids (HAA5)",
}
_UNITS = {"MG/L": "mg/L", "UG/L": "µg/L", "PCI/L": "pCi/L"}


def _latest(system: dict, analyte: str) -> dict | None:
    return ((system.get("pfas") or {}).get("latest") or {}).get(analyte)


def _hi_max(system: dict) -> float:
    e = ((system.get("pfas") or {}).get("historic_max") or {}).get(HAZARD_INDEX)
    return (e or {}).get("value") or 0


def _who(system: dict) -> dict:
    return {
        "pwsid": system["pwsid"],
        "name": system["name"],
        "county": system["county"],
        "population": system.get("population"),
    }


def system_events(prev: dict | None, cur: dict, chem_references: dict | None = None) -> list[dict]:
    """Events for one system. prev is None when the system is new to the build.

    chem_references: the transform's labeled reference values; without them
    no chemistry events are produced.
    """
    events: list[dict] = []
    who = _who(cur)
    prev = prev or {}
    was_sampled = bool((prev.get("pfas") or {}).get("sampled"))
    now_sampled = bool((cur.get("pfas") or {}).get("sampled"))

    if now_sampled and not was_sampled:
        events.append({**who, "kind": "first_pfas_sample",
                       "date": cur["pfas"]["first_sample_date"]})

    for analyte in ("PFOA", "PFOS"):
        new, old = _latest(cur, analyte), _latest(prev, analyte)
        if not new or (old and new["date"] <= old["date"]):
            continue
        new_v, old_v = new["value"], (old or {}).get("value")
        if new_v is None and old_v is None:
            continue  # non-detect to non-detect is not news
        crossed = None
        if was_sampled:
            if (new_v or 0) > FEDERAL_MCL >= (old_v or 0):
                crossed = "above"
            elif (old_v or 0) > FEDERAL_MCL >= (new_v or 0):
                crossed = "below"
        events.append({**who, "kind": "new_pfas_result", "analyte": analyte,
                       "value": new_v, "date": new["date"],
                       "prior_value": old_v, "prior_date": (old or {}).get("date"),
                       "crossed": crossed})

    if _hi_max(cur) > 1 >= _hi_max(prev):
        events.append({**who, "kind": "hazard_index_above", "value": _hi_max(cur)})

    was_sv = bool((prev.get("echo") or {}).get("serious_violator"))
    now_sv = bool((cur.get("echo") or {}).get("serious_violator"))
    if now_sv != was_sv:
        events.append({**who, "kind": "serious_violator_added" if now_sv
                       else "serious_violator_removed"})

    for metal, key in (("lead", "pb_ale"), ("copper", "cu_ale")):
        if (cur.get("echo") or {}).get(key) and not (prev.get("echo") or {}).get(key):
            events.append({**who, "kind": "action_level_exceeded", "metal": metal})

    # A new sampling round whose highest result is above the reference value.
    # Only when the previous build already tracked that contaminant for this
    # system, so adding a contaminant to the pull does not flood the digest.
    for key, label in CHEM_WATCH.items():
        new = (cur.get("chem") or {}).get(key, {}).get("latest")
        old = (prev.get("chem") or {}).get(key, {}).get("latest")
        ref = (chem_references or {}).get(key)
        if not (new and old and ref) or new["date"] <= old["date"]:
            continue
        if (new["value"] or 0) > ref["value"]:
            events.append({**who, "kind": "chem_above_reference", "label": label,
                           "value": new["value"], "units": new["units"], "date": new["date"],
                           "sample_source": new.get("sample_source"),
                           "reference": ref["value"]})

    # More E. coli-positive distribution-system samples than last build.
    if prev:
        new_e = ((cur.get("ecoli") or {}).get("distribution") or {})
        old_n = ((prev.get("ecoli") or {}).get("distribution") or {}).get("positives", 0)
        if new_e.get("positives", 0) > old_n:
            events.append({**who, "kind": "ecoli_positive", "added": new_e["positives"] - old_n,
                           "date": new_e["latest_date"]})

    if prev:
        old_u = prev["violations"]["unresolved_health_based"]
        new_u = cur["violations"]["unresolved_health_based"]
        if new_u != old_u:
            events.append({**who, "kind": "unresolved_health_based_changed",
                           "prior": old_u, "now": new_u})
    return events


def _weight(e: dict) -> tuple:
    """Sort key: the things a reporter should see first sort first."""
    order = {
        "serious_violator_added": 0, "hazard_index_above": 1,
        "action_level_exceeded": 2, "ecoli_positive": 2, "chem_above_reference": 3,
        "new_pfas_result": 4,
        "unresolved_health_based_changed": 5, "serious_violator_removed": 6,
        "first_pfas_sample": 7,
    }[e["kind"]]
    if e["kind"] == "new_pfas_result" and e["crossed"]:
        order = 3
    size = max(e.get("value") or 0, e.get("prior_value") or 0)
    if e["kind"] == "chem_above_reference":
        size = e["value"] / e["reference"]  # units differ; rank by how far over
    return (order, -size, e["name"])


def build_digest(prev_systems: list[dict], systems: list[dict],
                 prev_built: str, built: str, chem_references: dict) -> dict:
    prev_by = {s["pwsid"]: s for s in prev_systems}
    events = [e for s in systems
              for e in system_events(prev_by.get(s["pwsid"]), s, chem_references)]
    events.sort(key=_weight)
    for e in events:
        e["text"] = describe(e)  # one sentence, so the widget needs no second copy of the wording
    return {"from": prev_built, "to": built, "events": events}


def merge_history(history: dict | None, digest: dict, checked_at: str) -> dict:
    """Prepend a digest that has events; a quiet week only moves checked_at."""
    digests = list((history or {}).get("digests", []))
    if digest["events"]:
        digests = [d for d in digests if d["to"][:10] != digest["to"][:10]]
        digests.insert(0, digest)
    return {"checked_at": checked_at, "digests": digests[:KEEP_DIGESTS]}


_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _d(iso: str) -> str:
    y, m, d = iso[:10].split("-")
    return f"{_MONTHS[int(m) - 1]} {int(d)}, {y}"


def _v(value) -> str:
    return "non-detect" if value is None else f"{value:g} ng/L"


def describe(e: dict) -> str:
    """One plain sentence per event."""
    name = e["name"].title()
    where = f"{name} ({e['county']} County)"
    k = e["kind"]
    if k == "new_pfas_result":
        s = f"{where}: {e['analyte']} {_v(e['prior_value'])} to {_v(e['value'])}, sampled {_d(e['date'])}"
        if e["prior_date"] is None:
            s = f"{where}: {e['analyte']} {_v(e['value'])}, sampled {_d(e['date'])}"
        if e["crossed"] == "above":
            s += " — now above the 4.0 ng/L federal limit"
        elif e["crossed"] == "below":
            s += " — now at or below the 4.0 ng/L federal limit"
        return s + "."
    if k == "first_pfas_sample":
        return f"{where}: first PFAS sample on record, {_d(e['date'])}."
    if k == "hazard_index_above":
        return (f"{where}: EPA PFAS Hazard Index recorded at {e['value']:g}, above 1.0 "
                "(a standard proposed for rescission).")
    if k == "serious_violator_added":
        return f"{where}: now carries EPA's Serious Violator designation."
    if k == "serious_violator_removed":
        return f"{where}: no longer carries EPA's Serious Violator designation."
    if k == "action_level_exceeded":
        return f"{where}: EPA record now flags a {e['metal']} action level exceedance."
    if k == "chem_above_reference":
        units = _UNITS[e["units"]]
        well = " in untreated well water" if e["sample_source"] == "Well" else ""
        return (f"{where}: {e['label']} {e['value']:g} {units}{well}, sampled {_d(e['date'])}, "
                f"above the {e['reference']:g} {units} reference value "
                "(a single result is not a violation).")
    if k == "ecoli_positive":
        n = e["added"]
        return (f"{where}: {n} more E. coli-positive distribution-system sample{'s' if n > 1 else ''} "
                f"on DNR's record, the latest dated {_d(e['date'])} (not by itself a violation).")
    if k == "unresolved_health_based_changed":
        return (f"{where}: unresolved health-based violations went from "
                f"{e['prior']} to {e['now']}.")
    raise ValueError(k)


def render_markdown(digest: dict) -> str:
    lines = [
        "# What's in the Water? — what changed",
        "",
        f"Between the data pulls of {_d(digest['from'])} and {_d(digest['to'])}. "
        "Sample results are DNR records measured against labeled reference values, "
        "not compliance determinations.",
        "",
    ]
    lines += [f"- {describe(e)}" for e in digest["events"]] or ["- No changes recorded."]
    return "\n".join(lines) + "\n"
