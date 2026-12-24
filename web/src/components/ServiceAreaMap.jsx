import { useEffect, useMemo, useState } from 'react'
import { loadServiceAreas } from '../api.js'
import counties from '../assets/counties.json'
import { bounds, fitProjection, flatPoints, pathFor, polygonsOf } from '../geo.js'
import { titleCase } from '../format.js'

const W = 520
const H = 300

function overlaps([ax0, ay0, ax1, ay1], [bx0, by0, bx1, by1]) {
  return ax0 <= bx1 && bx0 <= ax1 && ay0 <= by1 && by0 <= ay1
}

/** A system's service area, with neighbouring systems and county lines for context. */
export default function ServiceAreaMap({ system, systems, onSelect }) {
  const [areas, setAreas] = useState(null)
  useEffect(() => {
    loadServiceAreas().then(setAreas).catch(() => setAreas([]))
  }, [])

  const view = useMemo(() => {
    const mine = areas?.find((a) => a.pwsid === system.pwsid)
    if (!mine) return null
    const [x0, y0, x1, y1] = bounds(flatPoints(mine.polygons))
    // show roughly twice the system's own extent, and never less than ~6 km
    const mx = Math.max((x1 - x0) * 0.55, 0.04)
    const my = Math.max((y1 - y0) * 0.55, 0.03)
    const box = [x0 - mx, y0 - my, x1 + mx, y1 + my]
    const project = fitProjection(box, W, H, 0)
    const neighbours = areas
      .filter((a) => a.pwsid !== mine.pwsid && overlaps(bounds(flatPoints(a.polygons)), box))
      .map((a) => ({ area: a, system: systems.find((s) => s.pwsid === a.pwsid) }))
      .filter((n) => n.system)
    return { mine, project, neighbours }
  }, [areas, system.pwsid, systems])

  if (!view) return null
  const { mine, project, neighbours } = view

  return (
    <figure className="area-map">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Approximate service area of ${titleCase(system.name)}`}>
        <rect width={W} height={H} fill="#f7f7f7" />
        {counties.features.map((f) => (
          <path key={f.properties.name} d={pathFor(polygonsOf(f.geometry), project)} fill="none" stroke="#bbb" strokeWidth="1" strokeDasharray="4 3" />
        ))}
        {neighbours.map(({ area, system: n }) => (
          <path
            key={n.pwsid}
            d={pathFor(area.polygons, project)}
            fill="#dddddd"
            stroke="#fff"
            strokeWidth="1"
            fillRule="evenodd"
            role="button"
            tabIndex={0}
            aria-label={`Neighbouring system: ${titleCase(n.name)}. Open its page.`}
            style={{ cursor: 'pointer' }}
            onClick={() => onSelect(n.pwsid)}
            onKeyDown={(e) => e.key === 'Enter' && onSelect(n.pwsid)}
          >
            <title>{titleCase(n.name)}</title>
          </path>
        ))}
        <path d={pathFor(mine.polygons, project)} fill="#3a867c" fillOpacity="0.85" stroke="#2b655d" strokeWidth="1.5" fillRule="evenodd" />
      </svg>
      <figcaption>
        <span className="am-key" style={{ background: '#3a867c' }} /> {titleCase(system.name)}
        {neighbours.length > 0 && (
          <>
            <span className="am-key" style={{ background: '#ddd', marginLeft: 14 }} /> neighbouring systems
            (select one to open it)
          </>
        )}
        <span className="am-note">
          {mine.sourced
            ? 'Boundary supplied by the utility. Dashed lines are county borders.'
            : 'Boundary is an EPA estimate, not a utility map. Dashed lines are county borders.'}
        </span>
      </figcaption>
    </figure>
  )
}
