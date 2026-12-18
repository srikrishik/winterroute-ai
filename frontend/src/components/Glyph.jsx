const icons = {
  dashboard: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  route: 'M8 19H5a3 3 0 1 1 0-6h14a3 3 0 1 0 0-6h-3M8 19a2 2 0 1 0 4 0 2 2 0 0 0-4 0ZM12 7a2 2 0 1 0 4 0 2 2 0 0 0-4 0Z',
  history: 'M4 12a8 8 0 1 1 2.3 5.7M4 5v7h7m1-5v5l3 2',
  package: 'M3 7l9-4 9 4v10l-9 4-9-4Zm0 0 9 4 9-4m-9 4v10M7 5l10 4',
  truck: 'M3 5h12v12H3zM15 9h4l3 4v4h-7M7 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4Zm12 0a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z',
  spark: 'm13 2-8 12h6l-1 8 9-12h-6z',
  cloud: 'M7 17a5 5 0 0 1 0-10 6 6 0 0 1 11 2 4 4 0 0 1 0 8H7Z',
  refresh: 'M20 10a8 8 0 1 0-1 7M20 4v6h-6',
  chart: 'M3 3v18h18M8 16v-4m5 4V6m5 10V9',
  help: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20Zm-3-13a3 3 0 1 1 4.5 2.6c-1.5.9-1.5 1.4-1.5 2.4m0 4h.01',
  collapse: 'M4 5h16v14H4zM9 5v14m7-10-3 3 3 3',
  menu: 'M4 6h16M4 12h16M4 18h16',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  plus: 'M12 5v14M5 12h14',
  close: 'm6 6 12 12m0-12L6 18',
  pin: 'M19 10c0 5-7 10-7 10s-7-5-7-10a7 7 0 0 1 14 0Zm-7 2a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z',
  shield: 'M12 3l8 3v6c0 4-5 8-8 9-3-1-8-5-8-9V6Zm-4 9 3 3 5-6',
  alert: 'm12 3 10 18H2Zm0 6v5m0 3h.01',
  clock: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20Zm0-16v6l4 2',
  chevron: 'm9 6 6 6-6 6',
  wind: 'M3 8h13a3 3 0 1 0-3-3M3 12h17a2 2 0 1 1-2 2M3 16h10a3 3 0 1 1-3 3',
}
export default function Glyph({ name, size = 19, className }) {
  return <svg className={className} aria-hidden="true" width={size} height={size} viewBox="0 0 24 24"
    fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
    <path d={icons[name] || icons.pin} />
  </svg>
}
