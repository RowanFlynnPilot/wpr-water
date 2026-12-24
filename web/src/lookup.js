// Address -> water system. Two steps, both explicit about what leaves the page:
//   1. The typed address goes to the U.S. Census Bureau geocoder (JSONP; the
//      service sends no CORS headers). Nothing else receives it.
//   2. The point is tested against EPA service-area shapes shipped with the
//      widget, entirely in the browser.

const GEOCODER = 'https://geocoding.geo.census.gov/geocoder/locations/onelineaddress'

let seq = 0

export function geocode(address) {
  return new Promise((resolve, reject) => {
    const cb = `__wprGeocode${++seq}`
    const script = document.createElement('script')
    const done = (fn, arg) => {
      clearTimeout(timer)
      delete window[cb]
      script.remove()
      fn(arg)
    }
    const timer = setTimeout(() => done(reject, new Error('The address service did not answer.')), 20000)
    window[cb] = (data) => {
      const m = data?.result?.addressMatches?.[0]
      done(resolve, m ? { lon: m.coordinates.x, lat: m.coordinates.y, matched: m.matchedAddress } : null)
    }
    script.onerror = () => done(reject, new Error('The address service could not be reached.'))
    const q = new URLSearchParams({
      address,
      benchmark: 'Public_AR_Current',
      format: 'jsonp',
      callback: cb,
    })
    script.src = `${GEOCODER}?${q}`
    document.head.appendChild(script)
  })
}

// Ray casting. ring: [[lon, lat], ...]
function inRing([x, y], ring) {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i]
    const [xj, yj] = ring[j]
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

// polygon: [outerRing, ...holes]
export function inPolygon(point, polygon) {
  return inRing(point, polygon[0]) && !polygon.slice(1).some((hole) => inRing(point, hole))
}

/** Service areas containing the point. areas: [{pwsid, sourced, polygons}] */
export function systemsAt(point, areas) {
  return areas.filter((a) => a.polygons.some((poly) => inPolygon(point, poly)))
}
