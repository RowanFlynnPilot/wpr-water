"""The digest reports what changed between two builds, and nothing else."""

from transforms.digest import build_digest, describe, merge_history, system_events


def system(pfoa=None, pfoa_date="2026-08-24", sampled=True, sv=False, unresolved_hb=0, **extra):
    s = {
        "pwsid": "WI7370102", "name": "WAUSAU WATERWORKS", "county": "Marathon",
        "population": 39994,
        "pfas": {"sampled": sampled},
        "violations": {"unresolved_health_based": unresolved_hb},
        "echo": {"serious_violator": sv},
    }
    if sampled:
        s["pfas"].update({
            "first_sample_date": "2023-01-17",
            "latest": {"PFOA": {"value": pfoa, "date": pfoa_date}},
            "historic_max": {},
        })
    s.update(extra)
    return s


def kinds(prev, cur):
    return [e["kind"] for e in system_events(prev, cur)]


def test_identical_builds_produce_no_events():
    assert system_events(system(8.4), system(8.4)) == []


def test_new_round_reports_prior_and_new_value():
    (e,) = system_events(system(8.4), system(4.9, "2026-11-18"))
    assert e["kind"] == "new_pfas_result"
    assert (e["prior_value"], e["value"], e["crossed"]) == (8.4, 4.9, None)


def test_crossing_the_limit_is_flagged_in_both_directions():
    (up,) = system_events(system(3.0), system(4.9, "2026-11-18"))
    (down,) = system_events(system(4.9), system(3.0, "2026-11-18"))
    assert up["crossed"] == "above" and down["crossed"] == "below"


def test_exactly_at_the_limit_is_not_above():
    (e,) = system_events(system(3.0), system(4.0, "2026-11-18"))
    assert e["crossed"] is None


def test_non_detect_to_non_detect_is_not_news():
    assert system_events(system(None), system(None, "2026-11-18")) == []


def test_detected_to_non_detect_is_news_and_reads_honestly():
    (e,) = system_events(system(400.0), system(None, "2026-11-04"))
    assert e["crossed"] == "below"
    assert "400 ng/L to non-detect" in describe(e)


def test_first_sample_is_reported_without_a_crossing():
    es = system_events(system(sampled=False), system(6.5, "2026-11-18"))
    assert [e["kind"] for e in es] == ["first_pfas_sample", "new_pfas_result"]
    assert es[1]["crossed"] is None  # nothing to cross from


def test_serious_violator_and_unresolved_changes():
    assert kinds(system(8.4), system(8.4, sv=True)) == ["serious_violator_added"]
    assert kinds(system(8.4, sv=True), system(8.4)) == ["serious_violator_removed"]
    (e,) = system_events(system(8.4), system(8.4, unresolved_hb=2))
    assert (e["prior"], e["now"]) == (0, 2)


def test_most_important_events_sort_first():
    a = system(3.0)
    b = system(4.9, "2026-11-18", sv=True)
    d = build_digest([a], [b], "2026-11-29T00:00:00", "2026-12-06T00:00:00", {})
    assert [e["kind"] for e in d["events"]] == ["serious_violator_added", "new_pfas_result"]


def test_quiet_week_keeps_history_and_moves_checked_at():
    old = {"checked_at": "a", "digests": [{"from": "x", "to": "2026-11-29T1", "events": [1]}]}
    got = merge_history(old, {"from": "y", "to": "2026-12-06T1", "events": []}, "b")
    assert got["checked_at"] == "b" and len(got["digests"]) == 1


REFS = {"tthm": {"value": 80, "units": "UG/L"}, "lead": {"value": 15, "units": "UG/L"}}


def _chem(key, value, date, base=None):
    s = dict(base or system(None))
    s["chem"] = {key: {"latest": {"value": value, "units": "UG/L", "date": date, "sample_source": "Distribution System"}}}
    return s


def test_new_round_above_the_reference_is_an_event_with_its_caveat():
    (e,) = system_events(_chem("tthm", 55, "2026-08-01"), _chem("tthm", 91.5, "2026-11-09"), REFS)
    assert e["kind"] == "chem_above_reference"
    text = describe(e)
    assert "total trihalomethanes 91.5 µg/L" in text and "not a violation" in text


def test_chemistry_stays_quiet_when_it_should():
    over = _chem("tthm", 91.5, "2026-11-09")
    assert system_events(over, over, REFS) == []                                   # same round
    assert system_events(_chem("tthm", 91.5, "2026-08-01"), _chem("tthm", 60, "2026-11-09"), REFS) == []  # under
    assert system_events(system(None), over, REFS) == []                           # contaminant newly tracked
    assert system_events(_chem("lead", 2, "2026-08-01"), _chem("lead", 40, "2026-11-09"), REFS) == []     # single taps


def test_more_ecoli_positives_in_the_distribution_system_is_an_event():
    prev, cur = system(None), dict(system(None))
    cur["ecoli"] = {"distribution": {"positives": 2, "latest_date": "2026-11-30"}}
    (e,) = system_events(prev, cur)
    assert e["kind"] == "ecoli_positive" and "2 more E. coli-positive" in describe(e)
    assert system_events(cur, cur) == []
