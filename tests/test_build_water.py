"""Unit tests for the logic-heavy parts of the transform.

Run: python -m pytest -q   (from the repo root)

These pin the editorial rules that matter most and are easiest to break
silently: non-detect handling, and the trend-direction rule including the
"not re-sampled" guard that keeps an un-retested entry point from reading
as a decline.
"""

from transforms.build_water import (
    latest_round,
    latest_round_row,
    parse_result,
    summarize_chem,
    funding_projects,
    summarize_positives,
    surface_water_high,
    trend_direction,
)


def test_latest_is_the_highest_result_in_the_latest_round():
    # Wausau, Nov 2026: the last-dated row is not the round's high.
    rows = [row("2026-08-24", 8.4, 400), row("2026-11-18", 4.9, 500), row("2026-11-19", 3.5, 400)]
    assert latest_round_row(rows)["value"] == 4.9


def test_a_recorded_zero_is_null_and_flagged_not_a_measurement():
    base = {"PwsId": "73701023", "ContamDesc": "LEAD", "UnitsText": "UG/L", "LodText": ".5",
            "LoqText": None, "SampleDate": "2020-07-15T00:00:00", "SampleTypeDesc": "Compliance",
            "EpaSourceId": None, "SampleSourceCode": "Distribution System", "SampleResultSeqNo": 1}
    zero = parse_result({**base, "ResultAmt": "0", "ResultQualifierCode": "No problem"})
    assert zero["value"] is None and zero["reported_zero"] is True
    assert zero["qualifier"] == "No problem"
    nd = parse_result({**base, "ResultAmt": "0", "ResultQualifierCode": "Non-detect"})
    assert nd["value"] is None and "reported_zero" not in nd
    hit = parse_result({**base, "ResultAmt": "3.2", "ResultQualifierCode": "No problem"})
    assert hit["value"] == 3.2 and "reported_zero" not in hit


def test_ecoli_positives_keep_well_and_distribution_apart():
    rows = [{"SampleDate": "2022-06-01T00:00:00", "SampleSourceCode": "Well", "SampleTypeDesc": "Raw Water / Well"},
            {"SampleDate": "2024-08-09T00:00:00", "SampleSourceCode": "Well", "SampleTypeDesc": "Raw Water / Well"},
            {"SampleDate": "2023-07-11T00:00:00", "SampleSourceCode": "Distribution System", "SampleTypeDesc": "Repeat"}]
    assert summarize_positives(rows) == {
        "distribution": {"positives": 1, "first_date": "2023-07-11", "latest_date": "2023-07-11",
                         "types": {"Repeat": 1}},
        "well": {"positives": 2, "first_date": "2022-06-01", "latest_date": "2024-08-09",
                 "types": {"Raw Water / Well": 2}},
    }
    assert summarize_positives(rows[:2]).keys() == {"well"}


def test_tap_sample_round_spans_weeks_but_not_years():
    rows = [row("2022-09-10", 40.0), row("2025-08-01", 15.0), row("2025-08-20", 2.0),
            row("2025-09-15", 0.0)]
    got = latest_round(rows, 45)
    assert [r["date"] for r in got] == ["2025-08-01", "2025-08-20", "2025-09-15"]


def test_chem_latest_is_the_round_high_with_its_sample_count():
    def chem(date, value):
        return {"key": "lead", "date": date, "value": value, "units": "UG/L",
                "qualifier": "No problem", "source_code": "Distribution System"}
    block = summarize_chem([chem("2020-07-02", 15.0), chem("2020-07-13", 3.0), chem("2020-07-15", 0.0)])
    assert block["lead"]["latest"]["value"] == 15.0
    assert block["lead"]["latest_round"] == {
        "samples": 3, "detected": 3, "start": "2020-07-02", "end": "2020-07-15"}


def test_latest_round_all_non_detect_returns_the_last_row():
    rows = [row("2026-04-08", 400.0, 2), row("2026-11-04", None, 2)]
    got = latest_round_row(rows)
    assert got["value"] is None and got["date"] == "2026-11-04"


def row(date, value, ep=1):
    return {"date": date, "value": value, "source_id": ep}


# --- parse_result: non-detects are null, never 0 ------------------------

def _raw(amount, qualifier):
    return {
        "PwsId": "73701023", "ContamDesc": "PFOA", "ResultAmt": amount,
        "UnitsText": "NG/L", "ResultQualifierCode": qualifier, "LodText": "0.5",
        "LoqText": "1.0", "SampleDate": "2026-05-12T00:00:00",
        "SampleTypeDesc": "Compliance", "EpaSourceId": 400,
        "SampleSourceCode": "Entry Point", "SampleResultSeqNo": 1,
    }


def test_non_detect_is_null_not_zero():
    r = parse_result(_raw("0", "Non-detect"))
    assert r["value"] is None
    assert r["qualifier"] == "Non-detect"


def test_missing_amount_keeps_its_qualifier():
    r = parse_result(_raw(None, "Unexplained"))
    assert r["value"] is None
    assert r["qualifier"] == "Unexplained"


def test_detected_value_parses_and_join_key_is_derived():
    r = parse_result(_raw("6.5", "No problem"))
    assert r["value"] == 6.5
    assert r["pwsid"] == "WI7370102"  # "WI" + first 7 DNR digits


# --- trend_direction ----------------------------------------------------

def test_single_round_has_no_direction():
    assert trend_direction([row("2026-01-01", 2.0)]) is None


def test_rising_needs_both_ratio_and_absolute_change():
    assert trend_direction([row("2026-01-01", 2.0), row("2026-04-01", 3.0)])["direction"] == "rising"
    # 15% up: under the ratio floor
    assert trend_direction([row("2026-01-01", 2.0), row("2026-04-01", 2.3)])["direction"] == "steady"
    # 50% up but only 0.1 ng/L: under the absolute floor
    assert trend_direction([row("2026-01-01", 0.2), row("2026-04-01", 0.3)])["direction"] == "steady"


def test_falling():
    t = trend_direction([row("2026-01-01", 5.0), row("2026-04-01", 3.0)])
    assert t["direction"] == "falling"
    assert (t["prior_value"], t["latest_value"]) == (5.0, 3.0)


def test_consecutive_day_entry_points_merge_into_one_round():
    # Wausau samples EP400 and EP500 a day apart; that is one round, not two.
    rows = [
        row("2026-01-12", 4.7, 400), row("2026-01-13", 4.3, 500),
        row("2026-05-11", 7.0, 500), row("2026-05-12", 6.5, 400),
    ]
    t = trend_direction(rows)
    assert t["direction"] == "rising"
    assert (t["prior_value"], t["latest_value"]) == (4.7, 7.0)
    assert t["prior_date"] == "2026-01-13" and t["latest_date"] == "2026-05-12"


def test_unretested_entry_point_is_not_a_decline():
    # Rib Mountain: EP2 hit 59 in March; only EP1 (non-detect) sampled in May.
    rows = [
        row("2026-03-12", None, 1), row("2026-03-12", 59.0, 2),
        row("2026-05-26", None, 1),
    ]
    t = trend_direction(rows)
    assert t["direction"] == "unresampled"
    assert t["prior_entry_point"] == 2
    assert t["prior_value"] == 59.0


def test_new_entry_point_does_not_fabricate_a_rise():
    # A third entry point sampled for the first time can't count as "rising";
    # only entry points present in both rounds are compared.
    rows = [
        row("2026-01-01", 1.0, 1), row("2026-01-01", 10.0, 2),
        row("2026-04-01", 1.0, 1), row("2026-04-01", 10.0, 2), row("2026-04-01", 50.0, 3),
    ]
    assert trend_direction(rows)["direction"] == "steady"


def test_all_non_detect_is_steady_and_nd_to_detected_is_rising():
    assert trend_direction([row("2026-01-01", None), row("2026-04-01", None)])["direction"] == "steady"
    assert trend_direction([row("2026-01-01", None), row("2026-04-01", 2.0)])["direction"] == "rising"


def test_surface_water_string_gives_its_highest_number_for_sorting_only():
    assert surface_water_high("Jun-12: 1600** / Jul-27: 1770") == 1770.0
    assert surface_water_high("May-21: 0.48*") == 0.48
    assert surface_water_high("11-20: 0.335*") == 0.335
    assert surface_water_high("Sep-9: Non Detect") is None
    assert surface_water_high("Aug-6: Non detect / Sep-16: 0.542*") == 0.542
    assert surface_water_high("Nov-5: <0.440") is None


def test_surface_water_string_in_a_new_format_fails_loudly():
    import pytest
    for bad in ("69.5", "Jul-27: pending", "Jul-27: 69.5 ng/L"):
        with pytest.raises(ValueError):
            surface_water_high(bad)


def test_byproducts_have_reference_values_and_round_rules():
    from transforms.build_water import CHEM_KEYS, CHEM_REFERENCES, CHEM_ROUND_GAP_DAYS
    assert set(CHEM_KEYS.values()) == set(CHEM_REFERENCES) == set(CHEM_ROUND_GAP_DAYS)
    assert CHEM_REFERENCES["tthm"]["value"] == 80 and CHEM_REFERENCES["haa5"]["value"] == 60


def _funding(municipality="WESTON, VILLAGE OF", county="Marathon", program="EC", cost=10, sfy=2026):
    return {"sfy": sfy, "url": "u", "projects": [{"municipality": municipality, "county": county, "program": program,
                                      "requested_cost": cost, "population": 1, "project_number": "1-01"}]}


def test_funding_keeps_only_our_counties_and_puts_pfas_projects_first():
    lists = {"lists": [
        {"sfy": 2026, "url": "u", "projects": _funding(program="BASE", cost=99)["projects"]
                                  + _funding()["projects"]
                                  + _funding("MADISON, CITY OF", "Dane")["projects"]},
        _funding(sfy=2025),
    ]}
    rows = funding_projects(lists, {"WESTON, VILLAGE OF": "WI7370163"})
    assert [(r["sfy"], r["program"]) for r in rows] == [(2026, "EC"), (2026, "BASE"), (2025, "EC")]
    assert rows[0]["pwsid"] == "WI7370163" and "population" not in rows[0]


def test_lead_line_list_rows_are_kept_only_for_mapped_municipalities():
    lsl = {"sfy": 2026, "url": "u", "projects": [
        {"municipality": "WAUSAU, CITY OF", "project_number": "4930-26", "scope": "CT",
         "requested_cost": 9, "loan_amount": 4, "total_forgiveness": 5},
        {"municipality": "OSHKOSH, CITY OF", "project_number": "4874-24", "scope": "CT",
         "requested_cost": 9, "loan_amount": 4, "total_forgiveness": 5}]}
    (row,) = funding_projects({"lists": [], "lsl_lists": [lsl]}, {"WAUSAU, CITY OF": "WI7370102"})
    assert row["program"] == "LSL" and row["pwsid"] == "WI7370102" and row["ec_forgiveness"] == 0


def test_funded_municipality_missing_from_the_map_fails_the_build():
    import pytest
    with pytest.raises(RuntimeError, match="sdwlp_municipality_map"):
        funding_projects({"lists": [_funding("MOSINEE, CITY OF")]}, {})


def test_funding_list_names_and_amounts_parse():
    from scrapers.dnr_sdwlp_funding import amount, municipality_name
    assert municipality_name("RHINELANDER, CITY OF1,2") == "RHINELANDER, CITY OF"
    assert municipality_name("THREE LAKES SD #1") == "THREE LAKES SD #1"
    assert amount("$ 1 ,423,960") == 1423960 and amount("$ -") == 0 and amount("$0") == 0
