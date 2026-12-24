// Shared map geometry. Equirectangular with a cos(latitude) correction:
// accurate enough at county scale and needs no projection library.

/** [[lon, lat], ...] for every vertex of a GeoJSON-style polygon list. */
export const flatPoints = (polygons) => polygons.flatMap((poly) => poly.flat())

/** Projection fitting bounds [x0, y0, x1, y1] (lon/lat) into w x h with padding. */
export function fitProjection([x0, y0, x1, y1], w, h, pad) {
  const k = Math.cos((((y0 + y1) / 2) * Math.PI) / 180)
  const scale = Math.min((w - 2 * pad) / ((x1 - x0) * k), (h - 2 * pad) / (y1 - y0))
  const ox = (w - (x1 - x0) * k * scale) / 2
  const oy = (h - (y1 - y0) * scale) / 2
  return ([lon, lat]) => [ox + (lon - x0) * k * scale, oy + (y1 - lat) * scale]
}

export function bounds(points) {
  const xs = points.map((p) => p[0])
  const ys = points.map((p) => p[1])
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]
}

/** SVG path for a list of polygons, each [outerRing, ...holes]. */
export function pathFor(polygons, project) {
  return polygons
    .flatMap((poly) => poly)
    .map((ring) => 'M' + ring.map((p) => project(p).map((n) => n.toFixed(1)).join(',')).join('L') + 'Z')
    .join('')
}

/** GeoJSON geometry -> polygon list. */
export const polygonsOf = (geometry) =>
  geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
