import { useEffect, useState } from 'react'
import { getHealth } from '../services/health'

export function useHealth() {
  const [attempt, setAttempt] = useState(0)
  const [state, setState] = useState({ status: 'loading' })

  useEffect(() => {
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 30000)
    let current = true
    getHealth(controller.signal)
      .then(report => { if (current) setState(report) })
      .catch(() => { if (current) setState({ status: 'offline' }) })
      .finally(() => clearTimeout(timeout))
    return () => {
      current = false
      clearTimeout(timeout)
      controller.abort()
    }
  }, [attempt])

  return [state, () => {
    setState({ status: 'loading' })
    setAttempt(n => n + 1)
  }]
}
