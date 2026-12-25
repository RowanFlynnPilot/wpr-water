// Verification checklist: every named-system claim on the findings view as
// one flat row, built from the same computed findings the view renders, so
// the sheet cannot drift from what readers see.

import { CHEM_LABELS, HAZARD_INDEX, sourcePlace, titleCase, unitLabel } from './format.js'

const DNR = 'DNR Drinking Water System portal, contaminant results'
const HEADER = ['Section', 'System', 'County', 'EPA PWSID', 'DNR PWS ID', 'Serves', 'Claim', 'Source to check', 'Tool link', 'Verified by', 'Date checked']

const val = (v) => (v == null ? 'not detected' : String(v))

/** f: the findings object from FindingsView. Returns rows of strings, header first. */
export function checklistRows(f, summary, baseUrl) {
  const rows = []
  const add = (section, s, claim, source) =>
    rows.push([
      section, titleCase(s.name), s.county, s.pwsid, s.pws_id_dnr ?? '', String(s.population ?? ''),
      claim, source, `${baseUrl}#/search/${s.pwsid}`, '', '',
    ])

  for (const { s, w } of f.overMcl)
    add('PFAS above federal limit', s, `Latest ${w.analyte} result ${w.value} ng/L, sampled ${w.date}`, DNR)
  for (const { s, analyte, tr } of [...f.rising, ...f.falling])
    add('PFAS direction', s,
      `${analyte} ${tr.direction}: ${val(tr.prior_value)} ng/L (${tr.prior_date}) to ${val(tr.latest_value)} ng/L (${tr.latest_date}), highest result per sampling round`, DNR)
  for (const { s, max, latest } of f.hazardOver)
    add('Hazard Index above 1.0', s,
      `Highest ${HAZARD_INDEX} ${max.value} on ${max.date}; latest ${val(latest?.value)}${latest ? ` on ${latest.date}` : ''}`, DNR)
  for (const s of f.nitrateOver) {
    const n = s.chem.nitrate
    add('Nitrate above 10 mg/L', s, `Latest round highest nitrate ${n.latest.value} mg/L, sampled ${n.latest.date}`, DNR)
  }
  for (const s of f.leadCopper)
    add('Lead or copper action level', s,
      `EPA flags an action level exceedance for ${[s.echo.pb_ale && 'lead', s.echo.cu_ale && 'copper'].filter(Boolean).join(' and ')}`,
      'EPA ECHO, SDWA system search')
  for (const s of f.staleLead)
    add('No recent lead sampling', s,
      `Newest lead tap samples in DNR's database are dated ${s.chem.lead.latest_round.end}`, DNR)
  for (const { s, k, e } of f.radOver) {
    const ref = summary.chem_references[k]
    add('Radioactivity above a federal limit', s,
      `${CHEM_LABELS[k]} ${e.historic_max.value} ${unitLabel(e.historic_max.units)} on ${e.historic_max.date} (${sourcePlace(e.historic_max.sample_source)}); limit ${ref.value} ${unitLabel(ref.units)}; latest round ${val(e.latest.value)} on ${e.latest.date} (${sourcePlace(e.latest.sample_source)})`,
      DNR)
  }
  for (const { s, k, e } of f.dbpOver) {
    const ref = summary.chem_references[k]
    add('Disinfection byproducts above a federal limit', s,
      `${CHEM_LABELS[k]} ${e.historic_max.value} ${unitLabel(e.historic_max.units)} on ${e.historic_max.date}; limit ${ref.value} ${unitLabel(ref.units)} as a running annual average; latest round ${val(e.latest.value)} on ${e.latest.date}`,
      DNR)
  }
  for (const s of f.ecoli) {
    const d = s.ecoli.distribution
    add('E. coli in distribution samples', s,
      `${d.positives} E. coli-positive distribution-system sample(s), ${d.first_date} to ${d.latest_date}; DNR sample types: ${Object.entries(d.types).map(([t, n]) => `${t} (${n})`).join(', ')}${s.ecoli.well ? `; plus ${s.ecoli.well.positives} in well samples` : ''}`,
      DNR)
  }
  for (const s of f.leadLines) {
    const { utility: u, customer: c, report_year } = s.service_lines
    add('Lead service lines', s,
      `${report_year} PSC report: utility side ${u.lead ?? 0} lead and ${u.unknown ?? 0} unknown of ${u.total} lines; customer side ${c.lead ?? 0} lead and ${c.unknown ?? 0} unknown of ${c.total}`,
      summary.service_lines_source.url)
  }
  for (const s of f.untested)
    add('Never tested for PFAS', s, 'No PFAS sample on record in the DNR portal', DNR)

  // Claims about places that are not water systems: system columns stay blank.
  const place = (section, name, county, claim, source) =>
    rows.push([section, name, county, '', '', '', claim, source, `${baseUrl}#/findings`, '', ''])
  for (const x of summary.epa_pfas.superfund_pfas_sites)
    place('EPA Superfund site with PFAS detections', titleCase(x.name), x.county,
      `EPA lists PFAS detections at this site (EPA ID ${x.epa_id}, ${titleCase(x.city)}); National Priorities List status ${x.npl_status}`,
      x.url)
  for (const x of summary.surface_water_pfas.slice(0, 15))
    place('PFAS in rivers, lakes and streams', x.site, x.county,
      `${x.year} surface water sampling, as DNR recorded it: PFOS ${x.pfos}; PFOA ${x.pfoa} (ng/L)`,
      x.report_url ?? 'DNR PFAS Interactive Data Viewer, surface water layer')

  for (const p of summary.funding.projects)
    place(`State funding list, SFY ${p.sfy}`, p.municipality, p.county,
      `Project ${p.project_number} (${p.description || 'no description'}), program ${p.program}: requested cost $${p.requested_cost.toLocaleString('en-US')}, estimated loan $${p.loan_amount.toLocaleString('en-US')}, estimated forgiveness $${p.total_forgiveness.toLocaleString('en-US')} of which $${p.ec_forgiveness.toLocaleString('en-US')} BIL emerging contaminants`,
      summary.funding.lists.find((l) => l.sfy === p.sfy).url)

  return [HEADER, ...rows]
}

export const toCsv = (rows) =>
  rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\r\n')
