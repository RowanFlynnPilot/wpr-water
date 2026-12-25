import { useState } from 'react'
import { loadServiceAreas } from '../api.js'
import { geocode, systemsAt } from '../lookup.js'
import { fmtNum, titleCase } from '../format.js'

// The system a reader opened from a lookup, remembered in this browser only:
// the system id, never the address. Storage can be unavailable (private
// windows, an embedding page that blocks it); then nothing is remembered.
const SAVED_KEY = 'wpr-water-system'
const storage = {
  get() {
    try {
      return window.localStorage.getItem(SAVED_KEY)
    } catch {
      return null
    }
  },
  set(id) {
    try {
      id ? window.localStorage.setItem(SAVED_KEY, id) : window.localStorage.removeItem(SAVED_KEY)
    } catch {
      /* not remembered */
    }
  },
}

export default function AddressLookup({ systems, onSelect }) {
  const [address, setAddress] = useState('')
  const [state, setState] = useState({ status: 'idle' })
  const [savedId, setSavedId] = useState(storage.get)
  const saved = systems.find((s) => s.pwsid === savedId)
  const remember = (id) => {
    storage.set(id)
    setSavedId(id)
  }

  async function locate(getPoint) {
    setState({ status: 'working' })
    try {
      const [point, areas] = await Promise.all([getPoint(), loadServiceAreas()])
      if (!point) {
        setState({ status: 'nomatch' })
        return
      }
      const hits = systemsAt([point.lon, point.lat], areas)
        .map((a) => ({ area: a, system: systems.find((s) => s.pwsid === a.pwsid) }))
        .filter((h) => h.system)
      // the geocoder answers in capitals; keep the state abbreviation that way
      const matched = point.here ? 'your current location' : titleCase(point.matched).replace(/, Wi\b/, ', WI')
      setState({ status: 'done', matched, hits })
    } catch (e) {
      setState({ status: 'error', message: e.message })
    }
  }

  const byAddress = (e) => {
    e.preventDefault()
    if (address.trim().length < 5) return
    locate(() => geocode(address.trim()))
  }

  const byLocation = () =>
    locate(
      () =>
        new Promise((resolve, reject) =>
          navigator.geolocation.getCurrentPosition(
            (p) => resolve({ lon: p.coords.longitude, lat: p.coords.latitude, here: true }),
            () => reject(new Error('Your browser did not share a location.'))
          )
        )
    )

  return (
    <div className="lookup">
      {saved && (
        <p className="lookup-saved">
          Your water system:{' '}
          <button className="linklike" onClick={() => onSelect(saved.pwsid)}>
            <strong>{titleCase(saved.name)}</strong>
          </button>{' '}
          ·{' '}
          <button className="linklike" onClick={() => remember(null)}>
            forget
          </button>
        </p>
      )}
      <h3>Find your water system by address</h3>
      <form onSubmit={byAddress} className="lookup-form">
        <label htmlFor="lookup-address" className="lookup-label">
          Street address, city and state
        </label>
        <div className="lookup-row">
          <input
            id="lookup-address"
            className="search-input"
            type="text"
            autoComplete="street-address"
            placeholder="e.g. 407 Grant St, Wausau, WI"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
          <button type="submit" className="btn" disabled={state.status === 'working'}>
            Find
          </button>
          {'geolocation' in navigator && (
            <button type="button" className="btn ghost" onClick={byLocation} disabled={state.status === 'working'}>
              Use my location
            </button>
          )}
        </div>
      </form>

      <div aria-live="polite">
        {state.status === 'working' && <p className="subhead">Looking that up…</p>}
        {state.status === 'error' && (
          <p className="note warn">{state.message} You can still search by system or city name below.</p>
        )}
        {state.status === 'nomatch' && (
          <p className="note warn">
            The Census Bureau&rsquo;s address service did not recognize that address. Check the
            spelling and include the city and &ldquo;WI&rdquo;, or search by name below.
          </p>
        )}
        {state.status === 'done' && state.hits.length > 0 && (
          <>
            <p className="subhead" style={{ margin: '10px 0 6px' }}>
              {state.matched.charAt(0).toUpperCase() + state.matched.slice(1)} falls inside{' '}
              {state.hits.length === 1 ? 'this service area' : 'these service areas'}:
            </p>
            <ul className="result-list">
              {state.hits.map(({ area, system }) => (
                <li key={system.pwsid}>
                  <button
                    onClick={() => {
                      remember(system.pwsid)
                      onSelect(system.pwsid)
                    }}
                  >
                    <span className="result-name">{titleCase(system.name)}</span>
                    <span className="result-meta">
                      serves {fmtNum(system.population)} ·{' '}
                      {area.sourced ? 'boundary from the utility' : 'boundary estimated by EPA'}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <p className="note">
              Service-area boundaries are approximate, and most here are EPA estimates rather than
              utility maps. Your water bill names your supplier for certain.
            </p>
          </>
        )}
        {state.status === 'done' && state.hits.length === 0 && (
          <p className="note">
            <strong>No community water system boundary covers {state.matched}.</strong>{' '}
            That usually means a private well, which no regulator tests — see the note on private
            wells below. It can also mean a small system EPA has not mapped, or an address outside
            the eight counties this tool covers.
          </p>
        )}
      </div>
      <p className="lookup-privacy">
        Your address is sent to the U.S. Census Bureau&rsquo;s geocoder to find its coordinates and
        to no one else; the match against service areas happens in your browser. Wausau Pilot
        &amp; Review does not receive or store it. If you open a result, this browser remembers
        which water system it was — not your address — until you choose &ldquo;forget&rdquo;.
      </p>
    </div>
  )
}
