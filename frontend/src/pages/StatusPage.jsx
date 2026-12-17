import Icon from '../components/Icon'
import { useHealth } from '../hooks/useHealth'

const states = {
  loading: ['Checking connection…', 'Waiting for a response from the health endpoint.', 'bg-blue-500 motion-safe:animate-pulse'],
  ok: ['Backend connected', 'The API responded and the database read succeeded.', 'bg-emerald-500'],
  degraded: ['Database unavailable', 'The API responded, but the database check failed.', 'bg-amber-500'],
  offline: ['Connection failed', 'Could not verify the backend. Check the API and try again.', 'bg-rose-500'],
}

export default function StatusPage() {
  const [health, retry] = useHealth()
  const [title, description, indicator] = states[health.status]
  const pending = health.status === 'loading'
  const local = health.environment === 'local'
  const details = [
    ['server', 'Runtime', health.environment && (local ? 'AWS SAM Local' : 'AWS Lambda')],
    ['database', 'Database', health.database && (health.database === 'reachable'
      ? (local ? 'DynamoDB Local' : 'Amazon DynamoDB') : 'Unavailable')],
    ['clock', 'Checked at', health.checked_at && new Date(health.checked_at).toLocaleTimeString('en-GB', { timeZoneName: 'short' })],
  ]

  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-4xl flex-col justify-center px-5 py-10 sm:px-10">
      <header className="mb-7 flex items-center justify-between">
        <div className="flex items-center gap-2.5 text-xl font-bold tracking-tight sm:text-2xl">
          <img width="39" height="39" src="/mark.svg" alt="" />
          <span>WinterRoute <span className="text-blue-600">AI</span></span>
        </div>
        <div className="flex items-center gap-2 text-xs font-medium text-slate-600 sm:text-sm">
          <Icon name="pulse" className="hidden sm:block" /> System status
        </div>
      </header>

      <section className="overflow-hidden rounded-3xl bg-white shadow-[0_18px_55px_-22px_#24508a44] ring-1 ring-slate-200">
        <img aria-hidden="true" className="h-48 w-full object-cover sm:h-auto" src="/winter.svg" alt="" />
        <div className="p-6 sm:px-10 sm:py-9">
          <div className="flex flex-wrap items-center justify-between gap-6">
            <div role="status" aria-live="polite">
              <h1 className="flex items-center gap-3 text-2xl font-semibold tracking-tight sm:text-3xl">
                <span className={`mx-1 size-3 rounded-full outline-5 outline-current/5 ${indicator}`} />
                {title}
              </h1>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{description}</p>
            </div>
            <button onClick={retry} disabled={pending}
              className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-blue-600 px-5 py-3 text-sm font-semibold text-white transition hover:bg-blue-700 focus-visible:outline-3 focus-visible:outline-offset-4 focus-visible:outline-blue-600 disabled:cursor-wait disabled:bg-blue-500 sm:w-auto">
              <Icon name="refresh" className={pending ? 'motion-safe:animate-spin' : ''} />
              {pending ? 'Checking' : health.status === 'ok' ? 'Check again' : 'Retry'}
            </button>
          </div>
          <dl className="mt-7 grid gap-4 border-t border-slate-200 pt-6 sm:grid-cols-3 sm:gap-6">
            {details.map(([icon, label, value]) => (
              <div key={label} className="flex items-center justify-between sm:block">
                <dt className="flex items-center gap-2 text-sm text-slate-500"><Icon name={icon} />{label}</dt>
                <dd className="text-sm font-semibold tabular-nums sm:mt-2 sm:text-base">{value || '—'}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>
    </main>
  )
}
