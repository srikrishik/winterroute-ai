import { useEffect, useMemo, useState } from 'react'
import { request } from '../services/api'

export default function useRoads(listing, corridor) {
  const [attempt, setAttempt] = useState(0)
  const key = listing?.routes.map(route => route.id).join('/') || ''
  const [state, setState] = useState({})
  useEffect(() => {
    if (!key) return
    const controller = new AbortController()
    Promise.all(key.split('/').map(id => request(`/data/routes/${id}`, { signal: controller.signal })))
      .then(results => { if (!controller.signal.aborted) setState({ key, attempt, data: results.map(r => r.data) }) })
      .catch(error => { if (!controller.signal.aborted) setState({ key, attempt, error }) })
    return () => controller.abort()
  }, [key, attempt])
  const painted = useMemo(() => state.data?.map(r => ({ ...r, originName: corridor?.hub?.name?.replace(' Distribution Hub', ''),
    destinationName: corridor?.destination?.name })), [state.data, corridor])
  return { ...(state.key === key && state.attempt === attempt ? { ...state, data: painted } : { loading: Boolean(key) }),
    retry: () => setAttempt(n => n + 1) }
}
