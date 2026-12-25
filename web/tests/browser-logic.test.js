// Run: npm test   (from web/). Node's built-in runner; no extra dependencies.
import assert from 'node:assert/strict'
import { test } from 'node:test'

import { checklistRows, toCsv } from '../src/checklist.js'
import { fmtDate, fmtMonthYear, fmtResult, sourcePlace, unitLabel } from '../src/format.js'
import { bounds, fitProjection, flatPoints, pathFor } from '../src/geo.js'
import { inPolygon, systemsAt } from '../src/lookup.js'

const square = [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]]
const withHole = [square[0], [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]]]

test('point in polygon: inside, outside, and inside a hole', () => {
  assert.equal(inPolygon([5, 1], square), true)
  assert.equal(inPolygon([11, 5], square), false)
  assert.equal(inPolygon([5, 5], withHole), false)
  assert.equal(inPolygon([1, 1], withHole), true)
})

test('systemsAt returns every service area containing the point', () => {
  const areas = [
    { pwsid: 'A', polygons: [square] },
    { pwsid: 'B', polygons: [[[[20, 20], [30, 20], [30, 30], [20, 30], [20, 20]]], square] },
    { pwsid: 'C', polygons: [withHole] },
  ]
  assert.deepEqual(systemsAt([5, 5], areas).map((a) => a.pwsid), ['A', 'B'])
  assert.deepEqual(systemsAt([50, 50], areas), [])
})

test('projection keeps the shape inside the frame, north up', () => {
  const pts = flatPoints([square])
  assert.deepEqual(bounds(pts), [0, 0, 10, 10])
  const project = fitProjection([0, 0, 10, 10], 200, 100, 10)
  const [x0, yBottom] = project([0, 0])
  const [x1, yTop] = project([10, 10])
  assert.ok(yTop < yBottom, 'higher latitude is higher on screen')
  for (const v of [x0, x1]) assert.ok(v >= 10 && v <= 190)
  for (const v of [yTop, yBottom]) assert.ok(v >= 10 - 1e-9 && v <= 90 + 1e-9)
  assert.match(pathFor([square], project), /^M[\d.,L-]+Z$/)
})

test('a non-detect is never shown as a number', () => {
  assert.equal(fmtResult(undefined).text, 'not tested')
  assert.equal(fmtResult({ value: null, qualifier: 'Non-detect' }).text, '<LOD')
  assert.equal(fmtResult({ value: null, qualifier: 'No problem', reported_zero: true }).text, 'not detected')
  assert.equal(fmtResult({ value: null, qualifier: 'Unexplained' }).text, 'n/a')
  assert.equal(fmtResult({ value: 4.9, qualifier: 'No problem' }).cls, 'det')
  assert.equal(fmtResult({ value: 1.2, qualifier: 'Between LOD and LOQ' }).cls, 'trace')
})

test('dates, units and sample places read plainly', () => {
  assert.equal(fmtDate('2026-07-20'), 'Jul 20, 2026')
  assert.equal(fmtMonthYear('2020-07-15'), 'Jul 2020')
  assert.equal(unitLabel('PCI/L'), 'pCi/L')
  assert.equal(sourcePlace('Well'), 'untreated well water')
  assert.equal(sourcePlace('Distribution System'), 'tap sample')
})

test('checklist has one row per claim and survives commas and quotes', () => {
  const s = { name: 'ACME "WELL", INC', county: 'Marathon', pwsid: 'WI1', pws_id_dnr: '1', population: 40 }
  const empty = { overMcl: [], rising: [], falling: [], hazardOver: [], nitrateOver: [], leadCopper: [],
    staleLead: [], radOver: [], dbpOver: [], ecoli: [], leadLines: [], untested: [] }
  const f = { ...empty, overMcl: [{ s, w: { analyte: 'PFOA', value: 4.9, date: '2026-11-18' } }], untested: [s] }
  const summary = {
    epa_pfas: { superfund_pfas_sites: [{ name: 'OLD LANDFILL', county: 'Marathon', city: 'SPENCER', epa_id: 'WID1', npl_status: 'Final', url: 'https://example.test/site' }] },
    funding: { lists: [{ sfy: 2026, url: 'https://example.test/list.pdf' }], projects: [{ sfy: 2026, municipality: 'WESTON, VILLAGE OF', county: 'Marathon', project_number: '4935-05', description: '', program: 'EC', requested_cost: 6801998, loan_amount: 3400999, total_forgiveness: 3400999, ec_forgiveness: 3400999 }] },
    surface_water_pfas: [{ site: 'Snowden Lake', county: 'Oneida', year: 2023, pfos: 'Jul-27: 69.5', pfoa: 'Jul-27: 1620**', report_url: null }],
  }
  const rows = checklistRows(f, summary, 'https://example.test/app/')
  assert.equal(rows.length, 6)
  assert.ok(rows[5][6].includes('requested cost $6,801,998'))
  assert.equal(rows[3][1], 'Old Landfill')
  assert.ok(rows[4][6].includes('PFOA Jul-27: 1620**'), 'surface water result is passed through as typed')
  assert.equal(rows[1][6], 'Latest PFOA result 4.9 ng/L, sampled 2026-11-18')
  assert.equal(rows[1][8], 'https://example.test/app/#/search/WI1')
  const csv = toCsv(rows)
  assert.equal(csv.split('\r\n').length, 6)
  assert.ok(csv.includes('"Acme ""well"", Inc"') || csv.includes('""'), 'quotes are doubled')
})
