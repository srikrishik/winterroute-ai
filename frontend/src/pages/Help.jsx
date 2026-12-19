import { Badge, Heading, KeyValue, Load, Panel } from '../components/UI'

export default function Help({ shared }) {
  return <>
    <Heading section="SUPPORT" title="Help & data guide" copy="Understand the workflow, data sources, and limits behind each recommendation."/>
    <div className="two-columns">
      <Panel title="Operator workflow" subtitle="From corridor observation to an approved plan"><ol className="guide-list">
        <li><a href="#routes">Inspect route intelligence</a> for forecast coverage, alternatives and modeled delay.</li>
        <li><a href="#shipments">Set shipment targets</a> and confirm <a href="#fleet">vehicle capacities and availability</a>.</li>
        <li><a href="#optimization">Generate a plan</a>, then check assigned counts, unassigned demand and <a href="#analytics">trade-offs</a>.</li>
        <li><a href="#replanning">Create a live proposal</a>, acknowledge required reviews, and approve or reject explicitly. Lock dispatched trips before revising the roster.</li>
      </ol></Panel>
      <Panel title="Local connection" action={<a className="button" href="#status">Open diagnostics</a>}>
        <Load resource={shared.health} label="API health">{health => <dl className="details">
          <KeyValue label="Backend"><Badge tone="low">{health.status}</Badge></KeyValue>
          <KeyValue label="Environment">{health.environment}</KeyValue><KeyValue label="Database">{health.database}</KeyValue>
          <KeyValue label="Planning session">{shared.session}</KeyValue></dl>}</Load>
        <div className="panel-note">The local planning session is stored in this browser. Use a distinct session for training or verification.</div>
      </Panel>
    </div>
    <Panel title="Sources and assumptions">
      <div className="guide-sections">
        <section><h3>Road geometry and basemap</h3><p>FOSSGIS provides OSRM car routes based on © OpenStreetMap contributors. Truck access and restrictions need independent checks. Public tiles load for the interactive view. Offline geometry uses the prepared routes.</p><p><a href="https://routing.openstreetmap.de/about.html" target="_blank" rel="noreferrer">FOSSGIS routing policy</a> · <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap ODbL and attribution</a> · <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noreferrer">Fix the map</a> · <a href="https://operations.osmfoundation.org/policies/tiles/" target="_blank" rel="noreferrer">OSM tile usage policy</a></p></section>
        <section><h3>Forecast age</h3><p>Weather data by Open-Meteo. WinterRoute AI derives forecast exposure, risk bands and modeled ETAs. Stale forecasts trigger review. Expired or missing inputs can leave an ETA incomplete. Free hosted API access is for qualifying non-commercial use.</p><p><a href="https://open-meteo.com/en/docs" target="_blank" rel="noreferrer">Open-Meteo documentation</a> · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">Weather data licence (CC BY 4.0)</a> · <a href="https://open-meteo.com/en/terms" target="_blank" rel="noreferrer">Open-Meteo hosted API terms</a></p></section>
        <section><h3>Observed winter weather</h3><p>Source NOAA National Centers for Environmental Information (NCEI) GHCNh. WinterRoute AI derives coverage, low-visibility and fog frequencies, hotspots and historical replay inputs from five winter periods. Near-road estimates have limited geographic support.</p><p><a href="https://registry.opendata.aws/noaa-ghcnh/" target="_blank" rel="noreferrer">NOAA GHCNh dataset and attribution</a> · <a href="https://creativecommons.org/publicdomain/zero/1.0/" target="_blank" rel="noreferrer">NOAA data licence (CC0 1.0)</a></p></section>
        <section><h3>Risk and optimization</h3><p>Weather bands and reductions are modeling assumptions. ETA consumes baseline travel progressively across hourly forecasts. CP-SAT enforces capacity, availability and any mandatory shipment deadline. Soft targets contribute to modeled lateness. A feasible plan may have unassigned shipments.</p></section>
      </div>
    </Panel>
    <Panel title="Troubleshooting">
      <div className="guide-sections">
        <section><h3>Connection or missing snapshot</h3><p>Check the diagnostics screen. Ensure DynamoDB Local and SAM are running and that Vite points to the active SAM port. Publish the complete corridor snapshot using the repository runbook, then reload the workbench.</p></section>
        <section><h3>Stale or conflicting edits</h3><p>Reload logistics before editing again. If inputs changed after a proposal, create a new proposal from the latest roster. Locked trips must keep their assigned records.</p></section>
        <section><h3>Review resources</h3><p>Use the local README and Phase 4 runbook for setup and replay verification. This project does not operate a staffed support channel.</p></section>
      </div>
    </Panel>
  </>
}
