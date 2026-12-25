# wpr-water — "What's in the Water?"

PFAS and drinking water compliance tracker for Wausau Pilot & Review.
Covers every public water system in the 8-county coverage area: Marathon,
Lincoln, Langlade, Taylor, Shawano, Portage, Oneida, Wood. (Oneida and
Wood added 2026-07-16 — the "PFAS corridor" expansion: Rhinelander and
the Marshfield/Wisconsin Rapids stretch of the river.)

Two jobs in one widget:
1. **PFAS tracker** — raw sample results (ng/L) for all 34 analytes, per
   system, per entry point, charted against labeled regulatory reference
   lines. Tracks remediation progress in Wausau, Weston, Rib Mountain,
   Rothschild, Mosinee.
2. **Compliance board** — SDWA violations across all contaminant types,
   surfacing small systems with unresolved health-based violations that
   never make the news.

## Architecture

Standard WPR pattern: Python scrapers → GitHub Actions cron → static JSON →
React/Vite → GitHub Pages → WordPress iframe embed.

```
scrapers/    Network-bound pulls; one source per file
transforms/  Pure transforms on local data; build the widget contract
data/raw/    Raw scraper output (committed for reproducibility)
data/processed/  Widget-facing JSON (served via GitHub Pages)
data/editorial.yaml  Newsroom-owned per-system narratives (DNR PWS ID keyed)
web/         React/Vite frontend (built by Claude Code — see spec below)
```

Weekly cron (Sunday 7am UTC — sampling is quarterly, weekly is generous):
```
python -m scrapers.dws_pfas_results
python -m scrapers.dws_chem_results
python -m scrapers.dws_bacteria_positives
python -m scrapers.dnr_fish_advisories
python -m scrapers.sdwis_water_systems
python -m scrapers.sdwis_violations
python -m scrapers.sdwis_enforcement
python -m scrapers.echo_sdwa
python -m scrapers.uwsp_private_wells
python -m scrapers.dnr_brrts_sites
python -m scrapers.epa_service_areas
python -m scrapers.epa_pfas_tools
python -m scrapers.dnr_surface_water_pfas
python -m transforms.build_water
```

## Data sources (all verified working 2026-07-04)

| Source | What | Freshness | Access |
|---|---|---|---|
| DNR DWS portal API | Raw PFAS sample results, all analytes, ng/L | Nightly | POST, no auth |
| DNR DWS portal API | Nitrate/arsenic/lead/copper results (same endpoint, codes 1040/1005/1030/1022, since 2020) | Nightly | POST, no auth |
| DNR DWS portal API | Radionuclides (radium 226+228 `4010`, gross alpha excl. radon & uranium `4000`, uranium `4006`), in the chem pull. Some rows are untreated well water (`SampleSourceCode` "Well") — always label them | Nightly | POST, no auth |
| DNR DWS portal API | Bacteria positives only (E. coli `3013`, total coliform `3100`; `DetectsOnly=true`, since 2020). Total coliform is an indicator, not a health threat in itself — never pool it with E. coli. Keep well and distribution-system positives apart and show DNR's sample type: "New"/"Investigation" are not routine monitoring | Nightly | POST, no auth |
| EPA SDWIS (Envirofacts) | System inventory + violations + ENFORCEMENT_ACTION | Quarterly | GET JSON |
| EPA ECHO SDWA REST | Serious Violator flag, SNC quarters, 12-qtr history, last enforcement dates | Quarterly | GET JSON (get_systems→get_qid per county; p_pwsid ignored) |
| DNR EM_PFAS ArcGIS (layers 801/803) | PFOS fish consumption advisory designations | ~Annual revisions | GET, envelope query |
| UWSP CWSE AGOL | Private-well county aggregates (nitrate, coliform; since 1985, voluntary samples) | ~Annual | GET, FeatureServer |
| DNR RR Sites ArcGIS (layer 101) | Open BRRTS cleanup activities (no substance field — never present as PFAS-specific) | Nightly | GET, LIKE on county-encoded BRRTS no. |
| DNR EM_PFAS ArcGIS (layer 1) | Open PFAS-specific sites: contamination source, media, DNR's drinking-water-affected flag, BOTW link (county from its activity no.) | Nightly | GET, envelope query |

| EPA Water System Boundaries (AGOL FeatureServer) | Service-area polygons by PWSID for the address lookup; `Symbology_Field` says utility-sourced vs EPA-modeled (label modeled ones as estimates) | Versioned releases | POST, `PWSID IN (...)` chunks |
| PSC `LSL_Totals.pdf` | Service lines by material (lead / unknown / galvanized), utility side and customer side, per PSC-regulated utility. Joined by the hand-reviewed `data/psc_utility_map.json`. Never sum the two sides: one line has both | Annual (August) — run `python -m scrapers.psc_lead_service_lines` by hand, not in the weekly cron | GET PDF |
| DNR DWS portal API | Disinfection byproducts (TTHM `2950`, HAA5 `2456`), in the chem pull. Compliance is a locational running annual average — never a single sample. Manganese (`1032`) is NOT pulled: one system's rows read hundreds of "MG/L", an apparent units error | Nightly | POST, no auth |
| DNR EM_PFAS ArcGIS (layer 10) | PFOS/PFOA in rivers, lakes and streams, one row per site-year, results as text DNR typed (shown verbatim; parsed only to sort). County by Census TIGERweb point-in-polygon. Surface water is not drinking water: never chart against drinking-water limits. DNR says the layer may change without notice | Irregular | GET, envelope query |
| DNR Safe Drinking Water Loan Program funding lists (PDF per state fiscal year) | Projects DNR has lined up loans and loan forgiveness for; `EC` program = emerging contaminants (PFAS). Also the Lead Service Line Replacement Program lists (program `LSL`), which have no county column: only municipalities in the map are kept. Joined by the hand-reviewed `data/sdwlp_municipality_map.json`. A list is an eligibility estimate, not a signed loan, and a project can be on two years' lists: never sum, never call it an award | Annual (final list ~December) — run `python -m scrapers.dnr_sdwlp_funding` by hand after adding the year to `LISTS` | GET PDF |
| EPA PFAS Analytic Tools (AGOL FeatureServer) | Superfund sites with PFAS detections (layer 2, by its County field) plus in-or-near-area counts of TRI on-site releases and discharge monitoring records (both zero 2026-12-25). Never use the Industry Sectors layer: it is not evidence of PFAS | ~Weekly | GET |
| Census Bureau geocoder | Address → lon/lat, called from the reader's browser (JSONP). Disclose it; WPR never receives the address | Live | GET JSONP |

Lead/copper DWS results are individual tap samples; compliance is a 90th-
percentile determination — always carry that caveat. UWSP display requires
CWSE attribution + "test your own well" disclaimer.

### DNR DWS portal — the workhorse

`POST https://apps.dnr.wi.gov/dwsportalpub/api/contamresults`

This is the JSON API behind the portal's Contaminants search (DataTables
server-side). Requires the full DataTables param envelope (`draw`,
`columns[i][...]`, `order`, `start`, `length`) plus the search model —
see `scrapers/dws_pfas_results.py` for the exact verified shape.
`length=-1` returns all rows. The server returns the **complete row model**
regardless of requested columns: value, units, LOD, LOQ, qualifier, sample
type, entry point (`EpaSourceId`), method, lab, and a stable
`SampleResultSeqNo` for dedup.

County codes (portal's own): Langlade 34, Lincoln 35, Marathon 37,
Oneida 44, Portage 50, Shawano 59, Taylor 61, Wood 72.
PFAS analyte codes: full 34-code panel in the scraper, including
PFOA `2806`, PFOS `2805`, HFPO-DA/GenX `2816`, and DNR's computed
PFAS Hazard Index `X157`.

Do NOT use the DNR ArcGIS "EM PFAS - Municipal System PFAS Sampling" layer
for values — it is generalized to classification strings and PLSS centroids.
The DWS API is the raw source. One correct path.

### EPA SDWIS via Envirofacts

Join queries, one call per county:
```
https://data.epa.gov/efservice/GEOGRAPHIC_AREA/COUNTY_SERVED/=/{County}/STATE_SERVED/=/WI/WATER_SYSTEM/JSON
https://data.epa.gov/efservice/GEOGRAPHIC_AREA/COUNTY_SERVED/=/{County}/STATE_SERVED/=/WI/VIOLATION/JSON
```
Federal SDWIS refreshes quarterly from state submissions — violations can
lag DNR's records by up to a quarter. The UI must say so.

### Join key

`EPA PWSID = "WI" + DNR_PwsId[:7]` — the DNR 8th digit is a check digit.
Verified against Wausau (73701023→WI7370102), Antigo, Merrill, Weston.

### Known municipal DNR PWS IDs

| System | DNR ID |
|---|---|
| Wausau Waterworks | 73701023 |
| Weston Municipal Utilities | 73701639 |
| Rib Mountain Water Utility | 73706600 |
| Rothschild Waterworks | 73701617 |
| Mosinee Waterworks | 73701595 |
| Merrill Waterworks | 73501230 |
| Schofield Waterworks | 73701628 |
| Antigo Waterworks | 73400866 |
| Rhinelander Water & Wastewater | 74401261 |
| Marshfield Utilities | 77201652 |
| Wis Rapids Water Works & Lighting Comm | 77201080 |

## Editorial policy (binding — mirrors the RETR scraper pattern)

1. **We report regulators' records; we do not adjudicate.** The tool shows
   DNR-recorded results and EPA-recorded violations. It never computes its
   own violation determinations — MCL compliance is a running-annual-average
   calculation that belongs to DNR/EPA.
2. **Non-detects are null, never 0.** Qualifier and LOD are preserved.
   Results "Between LOD and LOQ" are labeled trace/estimated in the UI.
3. **Thresholds are labeled reference lines, not verdicts:**
   - WI enforceable standard: 70 ng/L PFOA+PFOS combined (NR 809, Aug 2022)
   - Federal MCLs: 4.0 ng/L each PFOA and PFOS (Apr 2024 rule; in force,
     compliance deadline 2029, proposed extension to 2031 — proposed rule
     May 18, 2026, comments close July 20, 2026)
   - Federal MCLs for PFHxS/PFNA/HFPO-DA and the Hazard Index: **proposed
     for rescission May 18, 2026** — must be labeled as such wherever shown
4. **"Unresolved" violation = no return-to-compliance (rtc) date** in SDWIS.
   Verified 2026-07-04: status codes R/I always carry rtc_date, O/K never do.
5. **Data lag disclosure**: violations panel carries the quarterly-refresh
   caveat; PFAS panel notes nightly DNR refresh.
6. Every `editorial.yaml` entry requires newsroom verification
   (`verified_by`) before display.

## Processed data contract

`systems.json` — one record per active system (or any system with PFAS
results): identity (both IDs, name, county, type, population,
city_served, source), `pfas` block (sampled flag, first/latest sample dates,
latest + historic max per key analyte with qualifiers,
latest_combined_pfoa_pfos, other_detections — non-key analytes with max),
`violations` block (total, health_based, unresolved,
unresolved_health_based, since_2020, latest_date, oldest_unresolved_date,
oldest_unresolved_hb_date, categories, detail — 12 most recent slim
violation records with rule/contaminant codes and rtc status,
detail_omitted), optional `editorial` block.

`pfas_results.json` — slim per-sample records for trend charts (analyte,
value|null, units, qualifier, lod, loq, date, sample_type, source_id).

`summary.json` — built_at, thresholds (values + display labels), counts,
county rollups (system counts plus population_served /
population_pfas_sampled for active systems), data_notes.

## Frontend spec (Claude Code handoff)

React/Vite in `web/`, deployed to GitHub Pages, embedded via WordPress
iframe. Matches the wausaupilotandreview.com brand (Newspack "Joseph"
theme): Oswald headings, Merriweather body, JetBrains Mono for data
values; black/white newsprint palette with the typewriter-badge teal
`#3A867C` as accent and site red `#cf2e2e` for warnings/reference lines.
Typewriter badge + wordmark bundled in `web/src/assets/`.

Views:
1. **"What's in my water?"** — system search (name/city), system card with
   latest key-analyte values, qualifiers rendered honestly (`<LOD`,
   `trace`), combined PFOA+PFOS vs both standards, violations summary,
   editorial narrative when present.
2. **Trend chart** — per system, PFOA/PFOS (and HI) over time with the
   4 ng/L and 70 ng/L reference lines labeled per editorial policy.
   Wausau's chart is the launch centerpiece: historic max PFOA 12.0 (Jul
   2023) → 6.5 (May 2026) shows treatment working against the federal line.
3. **County board** — rollups per county; systems ranked by unresolved
   health-based violations; sampled-vs-never-sampled split.
4. **Remediation tracker** — editorial cards for the municipal systems
   (Wausau, Weston, Rib Mountain, Rothschild, Mosinee).

## Launch context

EPA public hearing on both proposed PFAS rules: **July 7, 2026**. Written
comments close **July 20, 2026**. WPR's May 19, 2026 story on the $15M
federal announcement is the editorial companion piece.

## Engineering rules

One correct path, no fallbacks. Fail fast and loud. Surgical
single-responsibility changes. No overengineering. Fix root causes, not
symptoms. Windows/PowerShell 5.1 locally (semicolons, not `&&`);
Python 3.14; GitHub account `RowanFlynnPilot`.
