import {
  KEY_ANALYTES,
  ANALYTE_LABELS,
  CHEM_LABELS,
  DIRECTION,
  HAZARD_INDEX,
  fmtMonthYear,
  fmtTrendValue,
  RADIONUCLIDE_KEYS,
  BYPRODUCT_KEYS,
  RESCISSION_ANALYTES,
  SOURCE_LABELS,
  VIOLATION_CATEGORY_LABELS,
  calmCase,
  fmtCombined,
  fmtDate,
  fmtNum,
  fmtResult,
  otherAnalyteLabel,
  ruleName,
  sourcePlace,
  titleCase,
  typeLabel,
  unitLabel,
} from '../format.js'
import ServiceAreaMap from './ServiceAreaMap.jsx'
import FundingTable from './FundingTable.jsx'

function AnalyteCell({ analyte, latest, historicMax }) {
  const entry = latest?.[analyte]
  const r = fmtResult(entry)
  const max = historicMax?.[analyte]
  return (
    <div className="analyte-cell">
      <div className="a-name">
        {ANALYTE_LABELS[analyte]}
        {RESCISSION_ANALYTES.has(analyte) && (
          <div className="a-flag" title="Federal MCL for this analyte was proposed for rescission May 18, 2026">
            MCL proposed for rescission
          </div>
        )}
      </div>
      <div className={`a-val ${r.cls}`} title={r.title}>
        {r.cls === 'trace' ? (
          <>
            {entry.value} <span className="unit">ng/L</span> <span className="tracemark">trace</span>
          </>
        ) : r.cls === 'det' ? (
          <>
            {entry.value} <span className="unit">ng/L</span>
          </>
        ) : (
          r.text
        )}
      </div>
      <div className="a-sub">
        {max?.value != null ? `historic max ${max.value} (${fmtDate(max.date)})` : 'never detected'}
      </div>
    </div>
  )
}

const QTR_STATUS = {
  V: { color: '#607d8b', label: 'violation' },
  S: { color: '#cf2e2e', label: 'significant noncompliance' },
}

// ECHO's SDWA3yrComplQtrsHistory: one character per tracked quarter,
// oldest first. Blank/dash = no violation on EPA's record.
function QuarterStrip({ history }) {
  const quarters = history.split('')
  return (
    <div style={{ margin: '10px 0 4px' }}>
      <div style={{ display: 'flex', gap: 3 }}>
        {quarters.map((ch, i) => {
          const st = QTR_STATUS[ch]
          return (
            <span
              key={i}
              title={`Quarter ${i + 1} of ${quarters.length} (oldest → newest): ${st ? st.label : 'no violation'}`}
              style={{
                width: 18,
                height: 18,
                background: st ? st.color : '#efece4',
                border: '1px solid #ddd',
                borderRadius: 2,
              }}
            />
          )
        })}
      </div>
      <div className="chart-legend" style={{ marginTop: 6 }}>
        <span>
          <span style={{ display: 'inline-block', width: 11, height: 11, background: '#efece4', border: '1px solid #ddd', verticalAlign: 'middle', marginRight: 5 }} />
          no violation
        </span>
        <span>
          <span style={{ display: 'inline-block', width: 11, height: 11, background: '#607d8b', verticalAlign: 'middle', marginRight: 5 }} />
          violation
        </span>
        <span>
          <span style={{ display: 'inline-block', width: 11, height: 11, background: '#cf2e2e', verticalAlign: 'middle', marginRight: 5 }} />
          significant noncompliance
        </span>
        <span>oldest → newest, EPA&rsquo;s tracked quarters</span>
      </div>
    </div>
  )
}

function ChemCell({ chemKey, entry, reference }) {
  const r = fmtResult(entry.latest)
  const unit = unitLabel(entry.latest.units)
  return (
    <div className="analyte-cell">
      <div className="a-name">{CHEM_LABELS[chemKey]}</div>
      <div className={`a-val ${r.cls}`} title={r.title}>
        {r.cls === 'det' || r.cls === 'trace' ? (
          <>
            {entry.latest.value} <span className="unit">{unit}</span>
            {r.cls === 'trace' && <span className="tracemark"> trace</span>}
          </>
        ) : (
          r.text
        )}
      </div>
      <div className="a-sub">
        {entry.latest_round?.samples > 1
          ? `highest of ${entry.latest_round.samples} ${
              entry.latest.sample_source === 'Distribution System' ? 'tap samples' : 'samples'
            }${entry.latest.sample_source === 'Well' ? ' (untreated well water)' : ''}, ${
              entry.latest_round.start.slice(0, 7) === entry.latest_round.end.slice(0, 7)
                ? fmtMonthYear(entry.latest_round.end)
                : `${fmtMonthYear(entry.latest_round.start)} – ${fmtMonthYear(entry.latest_round.end)}`
            }`
          : `${fmtDate(entry.latest.date)} · ${sourcePlace(entry.latest.sample_source)}`}
        <br />
        {entry.historic_max
          ? `max since 2020: ${entry.historic_max.value} ${unitLabel(entry.historic_max.units)}${
              entry.historic_max.sample_source === 'Well' ? ' (untreated well water)' : ''
            }`
          : 'never detected since 2020'}
        {reference && (
          <>
            <br />
            <span title={reference.label}>
              ref: {reference.value} {unitLabel(reference.units)}
            </span>
          </>
        )}
      </div>
    </div>
  )
}

export default function SystemCard({ system: s, thresholds, chemReferences, cleanupSitesByCity, onShowTrend, systems, onSelect }) {
  const cleanupCount = s.city_served ? cleanupSitesByCity?.[s.city_served.toUpperCase()] : null
  const p = s.pfas
  const v = s.violations
  const editorial = s.editorial && s.editorial.verified_by ? s.editorial : null

  return (
    <div>
      <div className="panel">
        <div className="syscard-head">
          <h2>{titleCase(s.name)}</h2>
          {s.echo?.serious_violator && (
            <span className="chip rust" title="EPA's current Serious Violator designation — see the violations section below">
              EPA serious violator
            </span>
          )}
          {!s.active && <span className="chip gray">Inactive</span>}
        </div>
        {s.echo?.serious_violator && (
          <p className="subhead" style={{ marginBottom: 6 }}>
            Flagged by EPA for unresolved Safe Drinking Water Act violations
            {s.echo.contaminants_in_cur_viol.length > 0 &&
              ` under: ${s.echo.contaminants_in_cur_viol.map(calmCase).join(', ')}`}{' '}
            — not for the PFAS results below. Details in the violations section.
          </p>
        )}
        <p className="syscard-meta">
          {s.county} County · {typeLabel(s)} · Serves {fmtNum(s.population)} people
          {s.city_served ? ` in ${titleCase(s.city_served)}` : ''} ·{' '}
          {SOURCE_LABELS[s.primary_source_code] || s.primary_source_code} ·{' '}
          <span className="mono">{s.pwsid}</span>
          {s.pws_id_dnr && (
            <>
              {' '}
              · <span className="mono">DNR {s.pws_id_dnr}</span>
            </>
          )}
        </p>
        {systems && <ServiceAreaMap system={s} systems={systems} onSelect={onSelect} />}

        <h3>PFAS test results</h3>
        {!p.sampled ? (
          <p className="subhead">
            No PFAS sample results for this system in the DNR&rsquo;s drinking water database. Most
            small systems have not yet been required to test.
          </p>
        ) : (
          <>
            <p className="subhead">
              Latest samples {fmtDate(p.latest_sample_date)} · {p.n_results} results since{' '}
              {fmtDate(p.first_sample_date)} · {p.n_detections} detections ·{' '}
              <span
                className="help"
                title="Non-detects are shown as <LOD (below the limit of detection). Values marked “trace” were detected between the limits of detection and quantitation and are estimates."
              >
                how to read these numbers
              </span>
            </p>
            <div className="analyte-grid">
              {KEY_ANALYTES.map((a) => (
                <AnalyteCell key={a} analyte={a} latest={p.latest} historicMax={p.historic_max} />
              ))}
            </div>
            <div className="combined-row">
              <div>
                <div className="a-sub">Latest PFOA + PFOS combined</div>
                <span className="big">{fmtCombined(p)}</span>{' '}
                {fmtCombined(p) !== '<LOD' && <span className="threshold-note">ng/L</span>}
              </div>
              <div className="threshold-note">
                Wisconsin enforceable standard: <strong>{thresholds.wi_combined_pfoa_pfos.value} ng/L</strong>{' '}
                PFOA+PFOS combined (NR 809, Aug 2022)
                <br />
                Federal MCL: <strong>{thresholds.federal_mcl_pfoa.value.toFixed(1)} ng/L</strong> each for PFOA
                and PFOS (April 2024 rule; compliance deadline 2029, proposed extension to 2031)
              </div>
            </div>
            {p.trend && Object.keys(p.trend).length > 0 && (
              <p className="subhead" style={{ marginTop: 4 }}>
                {['PFOA', 'PFOS']
                  .filter((a) => p.trend[a])
                  .map((a) => {
                    const tr = p.trend[a]
                    const d = DIRECTION[tr.direction]
                    return (
                      <span key={a} style={{ display: 'inline-block', maxWidth: '100%', marginRight: 18 }}>
                        <strong>{a}</strong>{' '}
                        <span style={{ color: d.color, fontWeight: 700 }}>
                          {d.arrow} {d.label}
                        </span>{' '}
                        <span className="mono">
                          {fmtTrendValue(tr.prior_value)} → {fmtTrendValue(tr.latest_value)}
                        </span>{' '}
                        <span style={{ fontSize: 12 }}>
                          ({fmtMonthYear(tr.prior_date)} → {fmtMonthYear(tr.latest_date)}
                          {tr.direction === 'unresampled' &&
                            `; the ${fmtTrendValue(tr.prior_value)} was entry point ${tr.prior_entry_point ?? 'unspecified'}, not sampled in the latest round`}
                          )
                        </span>
                      </span>
                    )
                  })}
                <span className="help" title="Direction between the last two sampling rounds, using the highest result across entry points in each. A change must be both 20% and 0.5 ng/L to count; smaller moves read as steady.">
                  how this is judged
                </span>
              </p>
            )}
            {(() => {
              const hi = p.latest?.[HAZARD_INDEX]
              const hiMax = p.historic_max?.[HAZARD_INDEX]
              if (!hi && !hiMax) return null
              const shown = hi?.value ?? hiMax?.value
              const over = (hiMax?.value ?? 0) > 1
              return (
                <p className={over ? 'note warn' : 'note'}>
                  <strong>EPA PFAS Hazard Index:</strong>{' '}
                  <span className="mono">
                    {hi?.value != null ? hi.value : `<1 (latest)`}
                  </span>
                  {hiMax?.value != null && hi?.value !== hiMax.value && (
                    <> · highest recorded <span className="mono">{hiMax.value}</span> ({fmtDate(hiMax.date)})</>
                  )}
                  {' — '}
                  {over
                    ? 'above the federal Hazard Index of 1.0.'
                    : 'the federal Hazard Index is 1.0.'}{' '}
                  A unitless combined measure for PFHxS, PFNA, HFPO-DA (GenX) and PFBS. This
                  standard was <strong>proposed for rescission on May 18, 2026</strong>.
                </p>
              )
            })()}
            {p.other_detections && p.other_detections.length > 0 && (
              <p className="subhead" style={{ marginTop: 2 }}>
                Also detected at least once:{' '}
                {p.other_detections
                  .map(
                    (d) =>
                      `${otherAnalyteLabel(d.analyte)} (max ${d.max_value} ng/L, ${fmtDate(d.date)})`
                  )
                  .join(' · ')}
              </p>
            )}
            {onShowTrend && (
              <p style={{ marginBottom: 0 }}>
                <button className="linklike" onClick={() => onShowTrend(s.pwsid)}>
                  View the trend chart for this system →
                </button>
              </p>
            )}
            <p className="note">
              These are individual sample results as recorded by DNR, shown against labeled
              regulatory reference values — not compliance determinations, which DNR and EPA make
              on running annual averages.
            </p>
          </>
        )}
      </div>

      {s.chem && Object.keys(s.chem).length > 0 && (
        <div className="panel">
          <h3>Nitrate, metals, radioactivity &amp; disinfection byproducts</h3>
          <p className="subhead">
            The highest result in each contaminant&rsquo;s most recent DNR-recorded sampling round
            since 2020. Reference values are shown for context, not as compliance findings.
          </p>
          <div className="analyte-grid">
            {Object.entries(s.chem).map(([key, entry]) => (
              <ChemCell key={key} chemKey={key} entry={entry} reference={chemReferences?.[key]} />
            ))}
          </div>
          {(s.chem.lead || s.chem.copper) && (
            <p className="note">
              Lead and copper results are individual tap samples. Compliance is assessed by
              DNR/EPA on the 90th percentile of a sampling round — a single tap value above the
              action level is not by itself a violation.
            </p>
          )}
          {RADIONUCLIDE_KEYS.some((k) => s.chem[k]) && (
            <p className="note">
              Radium, gross alpha and uranium occur naturally in this region&rsquo;s bedrock.
              Compliance is assessed by DNR/EPA on a running annual average at the point where
              water enters the system — a single result above the limit, or a result from
              untreated well water, is not by itself a violation.
            </p>
          )}
          {BYPRODUCT_KEYS.some((k) => s.chem[k]) && (
            <p className="note">
              Trihalomethanes and haloacetic acids form when chlorine used to disinfect water
              reacts with natural matter in it. Compliance is assessed by DNR/EPA on a running
              annual average at each sampling location — a single result above the limit is
              not by itself a violation.
            </p>
          )}
        </div>
      )}

      {s.funding && (
        <div className="panel">
          <h3>On the state&rsquo;s funding lists</h3>
          <p className="subhead">
            Projects for this system on DNR&rsquo;s Safe Drinking Water Loan Program funding
            lists. A funding list is DNR&rsquo;s estimate of the loan and loan forgiveness a project
            qualifies for in that state fiscal year (July to June). It is not a signed loan, the
            figures can change, and a project can appear on more than one year&rsquo;s list, so
            rows are not added together. &ldquo;Forgiveness&rdquo; is the part of a loan that
            does not have to be repaid.
          </p>
          <FundingTable caption="This system's projects on the state's funding lists" projects={s.funding} />
        </div>
      )}

      {(s.ecoli || s.coliform) && (
        <div className="panel">
          <h3>Bacteria-positive samples</h3>
          <p className="subhead">
            Samples DNR&rsquo;s laboratory records show as positive since 2020. E. coli is a
            direct health concern. Total coliform is not: it is an indicator that contamination
            could get in, and it triggers follow-up sampling. A positive sample is not by itself a
            violation. DNR&rsquo;s sample type is shown as recorded: the public record does not
            say why a special-purpose sample such as &ldquo;New&rdquo; or
            &ldquo;Investigation&rdquo; was taken.
          </p>
          {[
            ['ecoli', 'E. coli'],
            ['coliform', 'Total coliform'],
          ]
            .filter(([organism]) => s[organism])
            .map(([organism, label]) => (
              <div key={organism}>
                <h4 className="bact-head">{label}</h4>
                <ul className="plain-list">
                  {[
                    ['distribution', 'logged as from the distribution system (the pipes after the well)'],
                    ['well', 'from a well (untreated source water)'],
                  ]
                    .filter(([k]) => s[organism][k])
                    .map(([k, where]) => {
                      const e = s[organism][k]
                      return (
                        <li key={k}>
                          <strong className="mono">{e.positives}</strong> {where},{' '}
                          {e.positives === 1
                            ? fmtDate(e.latest_date)
                            : `${fmtMonthYear(e.first_date)} to ${fmtMonthYear(e.latest_date)}`}
                          <div className="result-meta">
                            DNR sample type:{' '}
                            {Object.entries(e.types)
                              .map(([t, n]) => `${t} (${n})`)
                              .join(', ')}
                          </div>
                        </li>
                      )
                    })}
                </ul>
              </div>
            ))}
        </div>
      )}

      {s.service_lines && (
        <div className="panel">
          <h3>Lead service lines</h3>
          <p className="subhead">
            The pipe from the water main to a building has two owners: the utility&rsquo;s side
            and the customer&rsquo;s side. This utility reported these counts to the Public
            Service Commission for {s.service_lines.report_year}.
          </p>
          <div className="table-scroll" tabIndex={0} role="region" aria-label="Table; scrolls sideways">
            <table className="board">
              <caption className="sr-only">Lead service lines</caption>
              <thead>
                <tr>
                  <th scope="col">Side of the line</th>
                  <th scope="col" className="num">Lines</th>
                  <th scope="col" className="num">Lead</th>
                  <th scope="col" className="num">Unknown, may contain lead</th>
                  <th scope="col" className="num">Galvanized</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ['Utility-owned', s.service_lines.utility],
                  ['Customer-owned', s.service_lines.customer],
                ].map(([label, side]) => (
                  <tr key={label}>
                    <td>{label}</td>
                    <td className="num mono">{fmtNum(side.total)}</td>
                    <td className="num mono" style={side.lead ? { color: '#cf2e2e', fontWeight: 700 } : undefined}>
                      {side.lead == null ? 'none reported' : fmtNum(side.lead)}
                    </td>
                    <td className="num mono">{side.unknown == null ? 'none reported' : fmtNum(side.unknown)}</td>
                    <td className="num mono">{side.galvanized == null ? 'none reported' : fmtNum(side.galvanized)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {s.service_lines.earlier.length > 0 && (
            <>
              <h4 className="bact-head">Reported by year</h4>
              <div className="table-scroll" tabIndex={0} role="region" aria-label="Table; scrolls sideways">
                <table className="board">
                  <caption className="sr-only">Lead service lines reported by year</caption>
                  <thead>
                    <tr>
                      <th scope="col">Report year</th>
                      <th scope="col" className="num">Lead, utility side</th>
                      <th scope="col" className="num">Lead, customer side</th>
                      <th scope="col" className="num">Unknown, utility side</th>
                      <th scope="col" className="num">Unknown, customer side</th>
                    </tr>
                  </thead>
                  <tbody>
                    {[...s.service_lines.earlier, s.service_lines].map((y, i) => (
                      <tr key={i}>
                        <td className="mono">{y.report_year}</td>
                        {[y.utility.lead, y.customer.lead, y.utility.unknown, y.customer.unknown].map((n, j) => (
                          <td key={j} className="num mono">{n == null ? '—' : fmtNum(n)}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="note">
                A count falls when lines are replaced, but also when the utility corrects its
                records; it can rise as lines of unknown material are identified. The PSC&rsquo;s
                2023 file is no longer posted.
              </p>
            </>
          )}
          <p className="note">
            One physical line appears on both rows, so the two sides are not added together.
            Lead in the pipe does not by itself mean lead in the water; that depends on corrosion
            control. Counts are the utility&rsquo;s own, from its{' '}
            <a href="https://psc.wi.gov/Documents/water/LSL_Totals.pdf" target="_blank" rel="noreferrer">
              annual report to the PSC
            </a>
            .
          </p>
        </div>
      )}

      <div className="panel">
        <h3>Safe Drinking Water Act violations</h3>
        {s.echo?.serious_violator && (
          <p>
            <span className="chip rust">EPA serious violator</span>{' '}
            <span className="threshold-note">
              EPA&rsquo;s current designation: {s.echo.qtrs_with_snc} of the last 12 quarters in
              significant noncompliance, {s.echo.qtrs_with_vio} with violations
              {s.echo.contaminants_in_cur_viol.length > 0 &&
                ` — currently in violation under: ${s.echo.contaminants_in_cur_viol.map(calmCase).join(', ')}`}
              .
            </span>
          </p>
        )}
        {s.echo && (s.echo.pb_ale || s.echo.cu_ale) && (
          <p>
            {s.echo.pb_ale && <span className="chip rust">Lead action level exceeded</span>}{' '}
            {s.echo.cu_ale && <span className="chip rust">Copper action level exceeded</span>}{' '}
            <span className="threshold-note">
              EPA&rsquo;s current record shows this system&rsquo;s 90th-percentile tap result
              above the action level — the trigger for corrosion control and public education
              under the Lead and Copper Rule.
            </span>
          </p>
        )}
        {s.echo?.significant_deficiencies > 0 && (
          <p className="subhead">
            <strong>{s.echo.significant_deficiencies}</strong> significant{' '}
            {s.echo.significant_deficiencies === 1 ? 'deficiency' : 'deficiencies'} found at the
            last sanitary survey
            {s.echo.last_sanitary_survey && ` (${fmtDate(s.echo.last_sanitary_survey)})`}, per
            EPA&rsquo;s record.
          </p>
        )}
        {v.total === 0 ? (
          <p className="subhead">No violations on record for this system in EPA&rsquo;s SDWIS database.</p>
        ) : (
          <>
            <div className="viol-stats">
              <div className="viol-stat">
                <div className="v-num">{v.total}</div>
                <div className="v-label">total on record</div>
              </div>
              <div className="viol-stat">
                <div className="v-num">{v.health_based}</div>
                <div className="v-label">health-based</div>
              </div>
              <div className="viol-stat">
                <div className={`v-num ${v.unresolved > 0 ? 'bad' : ''}`}>{v.unresolved}</div>
                <div className="v-label">unresolved</div>
              </div>
              <div className="viol-stat">
                <div className={`v-num ${v.unresolved_health_based > 0 ? 'bad' : ''}`}>
                  {v.unresolved_health_based}
                </div>
                <div className="v-label">unresolved &amp; health-based</div>
              </div>
              <div className="viol-stat">
                <div className="v-num">{v.since_2020}</div>
                <div className="v-label">since 2020</div>
              </div>
            </div>
            {v.oldest_unresolved_date && (
              <p className="subhead">
                Oldest unresolved violation open since{' '}
                <strong>{fmtDate(v.oldest_unresolved_date)}</strong>
                {v.oldest_unresolved_hb_date &&
                  ` — oldest unresolved health-based since ${fmtDate(v.oldest_unresolved_hb_date)}`}
                . &ldquo;Unresolved&rdquo; means EPA&rsquo;s record shows no return-to-compliance
                date.
              </p>
            )}
            {v.detail && v.detail.length > 0 && (
              <div className="table-scroll" tabIndex={0} role="region" aria-label="Table; scrolls sideways">
                <table className="board">
                  <caption className="sr-only">Safe Drinking Water Act violations</caption>
                  <thead>
                    <tr>
                      <th scope="col">Date</th>
                      <th scope="col">Rule</th>
                      <th scope="col">Type</th>
                      <th scope="col">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {v.detail.map((d, i) => (
                      <tr key={i}>
                        <td>{fmtDate(d.begin_date)}</td>
                        <td>{ruleName(d.rule_code)}</td>
                        <td>
                          {VIOLATION_CATEGORY_LABELS[d.category] || d.category}
                          {d.health_based && (
                            <>
                              {' '}
                              <span className="chip rust">health-based</span>
                            </>
                          )}
                        </td>
                        <td>
                          {d.resolved ? (
                            `resolved ${fmtDate(d.rtc_date)}`
                          ) : (
                            <strong style={{ color: '#cf2e2e' }}>open</strong>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {v.detail_omitted > 0 && (
              <p className="subhead" style={{ marginTop: 6 }}>
                Showing the {v.detail.length} most recent of {v.total} violations on record.
              </p>
            )}
          </>
        )}
        {s.echo?.compl_qtrs_history && s.echo.qtrs_with_vio > 0 && (
          <QuarterStrip history={s.echo.compl_qtrs_history} />
        )}
        {(v.enforcement || s.echo?.last_formal_action || s.echo?.last_informal_action) && (
          <p className="subhead" style={{ marginTop: 10, marginBottom: 0 }}>
            Enforcement on EPA&rsquo;s record:
            {v.enforcement &&
              ` ${v.enforcement.total} action${v.enforcement.total === 1 ? '' : 's'} since ${fmtDate(
                v.enforcement.first_date
              )}${v.enforcement.federal > 0 ? ` (${v.enforcement.federal} federal)` : ''}`}
            {v.enforcement && (s.echo?.last_informal_action || s.echo?.last_formal_action) && ' ·'}
            {s.echo?.last_informal_action &&
              ` last informal action ${fmtDate(s.echo.last_informal_action)}`}
            {s.echo?.last_informal_action && s.echo?.last_formal_action && ' ·'}
            {s.echo?.last_formal_action &&
              ` last formal action ${fmtDate(s.echo.last_formal_action)}`}
            .
            {v.total === 0 &&
              !v.enforcement &&
              ' The date survives in EPA’s summary data, but the records behind actions this old are no longer in the federal database — it does not mean the system was sanctioned without cause. DNR holds the fuller history.'}
          </p>
        )}
        <p className="note warn">
          Federal SDWIS and ECHO data refresh quarterly from state submissions — violations here
          can lag DNR&rsquo;s own records by up to a quarter.
        </p>
      </div>

      {cleanupCount > 0 && (
        <div className="panel">
          <h3>Contamination cleanup nearby</h3>
          <p className="subhead" style={{ marginBottom: 0 }}>
            DNR&rsquo;s remediation tracking database (BRRTS) lists{' '}
            <strong>
              {cleanupCount} open cleanup {cleanupCount === 1 ? 'activity' : 'activities'}
            </strong>{' '}
            in {titleCase(s.city_served)} — all types, from spills and leaking tanks to
            long-term environmental repair, not necessarily affecting this water system. Look
            them up on{' '}
            <a
              href="https://dnr.wisconsin.gov/topic/Brownfields/BOTW.html"
              target="_blank"
              rel="noreferrer"
            >
              BRRTS on the Web
            </a>
            .
          </p>
        </div>
      )}

      {editorial && (
        <div className="panel">
          <h3>{editorial.headline}</h3>
          {editorial.remediation_status && (
            <p>
              <span className="chip teal">{editorial.remediation_status}</span>
            </p>
          )}
          <div className="narrative">
            {editorial.narrative.split('\n').filter(Boolean).map((para, i) => (
              <p key={i}>{para}</p>
            ))}
          </div>
          {editorial.treatment && (
            <p className="subhead" style={{ marginBottom: 0 }}>
              Treatment: {editorial.treatment}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
