import { useEffect, useRef, useState } from 'react'
import { request } from '../services/api'

export default function useResource(path, token, body) {
  const key = body ? JSON.stringify(body) : ''
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState({ loading: Boolean(path) })
  const latest = useRef('')
  const id = `${path}|${token}|${key}|${attempt}`
  latest.current = id
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    request(path, { body: key ? JSON.parse(key) : undefined, signal: controller.signal })
      .then(data => { if (!controller.signal.aborted && latest.current === id) setState({ id, data }) })
      .catch(error => { if (!controller.signal.aborted && latest.current === id) setState({ id, error }) })
    return () => controller.abort()
  }, [path, key, id])
  return {
    ...(state.id === id ? state : { loading: Boolean(path) }),
    retry: () => setAttempt(n => n + 1),
  }
}
