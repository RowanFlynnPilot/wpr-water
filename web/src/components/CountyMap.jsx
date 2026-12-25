import { useMemo, useState } from 'react'
import counties from '../assets/counties.json'

const W = 720
const H = 470
const PAD = 14

// Five-step single-hue ramp on the brand teal, light to dark. Sequential,
// because every measure here runs from "less" to "more".
const RAMP = ['#eaf2f0', '#bcd8d3', '#86b9b1', '#4f968c', '#2b655d']
const NO_DATA = '#f3f3f3'

// label: legend title. fmt: value shown on the county. note: what is counted.
export const MEASURES = {
  over: {
    label: 'Systems above the federal PFAS limit',
    fmt: (v) => String(v),
    note: 'Count of systems whose latest PFOA or PFOS result is above 4.0 ng/L.',
  },
  untested: {
    label: 'Share of systems never tested for PFAS',
    fmt: (v) => `${Math.round(v)}%`,
    note: 'Percent of public systems with no PFAS sample on record.',
  },
  unresolved: {
    label: 'Systems with unresolved violations',
    fmt: (v) => String(v),
    note: 'Count of systems with a violation that has no return-to-compliance date.',
  },
  nitrate: {
    label: 'Private wells over the nitrate standard',
    fmt: (v) => `${v.toFixed(1)}%`,
    note: 'Percent of voluntary private-well samples above 10 mg/L (UW–Stevens Point, since 1985).',
  },
  lead: {
    label: 'Lead service lines',
    fmt: (v) => v.toLocaleString('en-US'),
    note: 'Utility-owned lead service lines reported to the Public Service Commission, summed across the county’s regulated utilities. Customer-owned sides are counted separately and not included.',
  },
}

// Equirectangular with a cos(latitude) correction: accurate enough for an
// eight-county overview and needs no projection library.
function useProjection() {
  return useMemo(() => {
    const pts = counties.features.flatMap((f) => rings(f.geometry).flat())
    const lons = pts.map((p) => p[0])
    const lats = pts.map((p) => p[1])
    const [x0, x1, y0, y1] = [Math.min(...lons), Math.max(...lons), Math.min(...lats), Math.max(...lats)]
    const k = Math.cos((((y0 + y1) / 2) * Math.PI) / 180)
    const scale = Math.min((W - 2 * PAD) / ((x1 - x0) * k), (H - 2 * PAD) / (y1 - y0))
    const ox = (W - (x1 - x0) * k * scale) / 2
    const oy = (H - (y1 - y0) * scale) / 2
    return ([lon, lat]) => [ox + (lon - x0) * k * scale, oy + (y1 - lat) * scale]
  }, [])
}

function rings(geometry) {
  return geometry.type === 'Polygon' ? geometry.coordinates : geometry.coordinates.flat()
}

function centroid(points) {
  const n = points.length
  return [points.reduce((s, p) => s + p[0], 0) / n, points.reduce((s, p) => s + p[1], 0) / n]
}

/**
 * values: { [county]: number | null } for the active measure
 * sites:  [{ name, lon, lat, sources, drinking_water_affected }]
 * waters: [{ site, year, lon, lat, pfos, pfoa }] — DNR surface water samplings
 */
export default function CountyMap({ measure, values, sites = [], waters = [], selected, onSelect }) {
  const project = useProjection()
  const [hover, setHover] = useState(null)
  const m = MEASURES[measure]

  const nums = Object.values(values).filter((v) => v != null)
  const max = Math.max(...nums, 0)
  const step = (v) => (max === 0 ? 0 : Math.min(RAMP.length - 1, Math.floor((v / max) * RAMP.length)))

  return (
    <div className="county-map">
      <svg viewBox={`0 0 ${W} ${H}`} role="group" aria-label={`Map: ${m.label}, by county`}>
        {/* the selected county is drawn last so neighbours don't paint over its outline */}
        {[...counties.features]
          .sort((a, b) => (a.properties.name === selected) - (b.properties.name === selected))
          .map((f) => {
          const name = f.properties.name
          const v = values[name]
          const d = rings(f.geometry)
            .map((r) => 'M' + r.map((p) => project(p).map((n) => n.toFixed(1)).join(',')).join('L') + 'Z')
            .join('')
          const [cx, cy] = centroid(rings(f.geometry)[0].map(project))
          const s = v == null ? -1 : step(v)
          const dark = s >= 3
          const isSel = selected === name
          return (
            <g
              key={name}
              role="button"
              tabIndex={0}
              aria-pressed={isSel}
              aria-label={`${name} County: ${v == null ? 'no data' : m.fmt(v)}. ${isSel ? 'Selected.' : 'Select to filter the board.'}`}
              onClick={() => onSelect(isSel ? null : name)}
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), onSelect(isSel ? null : name))}
              style={{ cursor: 'pointer' }}
            >
              <path
                d={d}
                fill={s < 0 ? NO_DATA : RAMP[s]}
                stroke={isSel ? '#111' : '#fff'}
                strokeWidth={isSel ? 2.5 : 1.5}
                strokeLinejoin="round"
              />
              <text x={cx} y={cy - 4} textAnchor="middle" className="cm-name" fill={dark ? '#fff' : '#111'}>
                {name}
              </text>
              <text x={cx} y={cy + 15} textAnchor="middle" className="cm-value" fill={dark ? '#fff' : '#111'}>
                {v == null ? '—' : m.fmt(v)}
              </text>
            </g>
          )
        })}
        {/* Surface water samplings: small hollow dots, drawn under the PFAS
            sites. Mouse-only on purpose: the same rows are a table on the
            Findings tab, and 98 extra tab stops would bury the counties. */}
        {waters.map((w) => {
          const [x, y] = project([w.lon, w.lat])
          return (
            <g
              key={w.site + w.year}
              aria-hidden="true"
              onMouseEnter={() => setHover({ water: w, x, y })}
              onMouseLeave={() => setHover(null)}
            >
              <circle cx={x} cy={y} r={7} fill="transparent" />
              <circle cx={x} cy={y} r={3} fill="#fff" stroke="#111" strokeWidth="1.2" />
            </g>
          )
        })}
        {sites.map((site) => {
          const [x, y] = project([site.lon, site.lat])
          const dwa = site.drinking_water_affected === 'YES'
          return (
            <g
              key={site.name}
              onMouseEnter={() => setHover({ site, x, y })}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover({ site, x, y })}
              onBlur={() => setHover(null)}
              tabIndex={0}
              role="img"
              aria-label={`PFAS site: ${site.name}. Source: ${site.sources || 'unknown'}.${dwa ? ' DNR flags drinking water affected.' : ''}`}
            >
              <circle cx={x} cy={y} r={11} fill="transparent" />
              <circle cx={x} cy={y} r={5} fill={dwa ? '#cf2e2e' : '#111'} stroke="#fff" strokeWidth="1.5" />
            </g>
          )
        })}
      </svg>

      {hover && (
        <div
          className="chart-tip"
          style={{
            left: `${(hover.x / W) * 100}%`,
            top: `${(hover.y / H) * 100}%`,
            transform: `translate(${hover.x > W * 0.7 ? 'calc(-100% - 10px)' : '10px'}, -50%)`,
          }}
        >
          {hover.water ? (
            <>
              <div className="t-head">Surface water, {hover.water.year}</div>
              <div style={{ fontWeight: 700 }}>{hover.water.site}</div>
              <div className="t-rows">
                <div>PFOS: {hover.water.pfos} ng/L</div>
                <div>PFOA: {hover.water.pfoa} ng/L</div>
              </div>
            </>
          ) : (
            <>
              <div className="t-head">DNR PFAS site</div>
              <div style={{ fontWeight: 700 }}>{hover.site.name}</div>
              <div className="t-rows">
                <div>Source: {hover.site.sources || 'unknown'}</div>
                <div>Affects: {hover.site.media || '—'}</div>
              </div>
            </>
          )}
        </div>
      )}

      <div className="cm-legend">
        <span className="cm-legend-title">{m.label}</span>
        <span className="cm-ramp" aria-hidden="true">
          <span>fewer</span>
          {RAMP.map((c) => (
            <i key={c} style={{ background: c }} />
          ))}
          <span>more</span>
        </span>
        {sites.length > 0 && (
          <span className="cm-dots">
            <i style={{ background: '#111' }} /> PFAS site under DNR investigation
            <i style={{ background: '#cf2e2e', marginLeft: 12 }} /> drinking water affected
          </span>
        )}
        {waters.length > 0 && (
          <span className="cm-dots">
            <i style={{ background: '#fff', boxShadow: 'inset 0 0 0 1.5px #111' }} /> river or lake DNR sampled
            for PFAS (results on the Findings tab)
          </span>
        )}
      </div>
      <p className="subhead" style={{ margin: '6px 0 0' }}>
        {m.note} Each county shows its own figure; shading compares the eight counties with each
        other and is not a safety rating.
      </p>
    </div>
  )
}
