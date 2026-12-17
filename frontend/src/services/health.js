const base = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/+$/, '')

export async function getHealth(signal) {
  const response = await fetch(base + '/health', { signal, cache: 'no-store' })
  const report = await response.json()
  if (report?.service !== 'WinterRoute AI' ||
      !['local', 'cloud'].includes(report.environment) ||
      !Number.isFinite(Date.parse(report.checked_at))) {
    throw new Error('Unexpected health response')
  }
  if (response.status === 503 && report.status === 'degraded' && report.database === 'unavailable') {
    return report
  }
  if (response.status !== 200 || report.status !== 'ok' || report.database !== 'reachable') {
    throw new Error('Invalid health state')
  }
  return report
}
