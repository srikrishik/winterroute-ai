import { useState } from 'react'
import { pathWith, request, num } from '../services/api'
import Glyph from '../components/Glyph'
import { Badge, Empty, Feedback, Heading, Load, Metric, Panel, Table } from '../components/UI'

const EMPTY_SHIPMENT = { id: '', weight_kg: '', priority: 'medium', delivery_target_min: '', delivery_deadline_min: '' }
const EMPTY_VEHICLE = { id: '', type: '', capacity_kg: '', available_after_min: 0 }
const bare = {
  vehicles: row => ({ id: row.id, type: row.type, capacity_kg: Number(row.capacity_kg), available_after_min: Number(row.available_after_min) }),
  shipments: row => ({ id: row.id, weight_kg: Number(row.weight_kg), priority: row.priority, delivery_target_min: Number(row.delivery_target_min),
    ...(row.delivery_deadline_min ? { delivery_deadline_min: Number(row.delivery_deadline_min) } : {}) }),
}

export default function Management({ shared, kind }) {
  const fleet = kind === 'vehicles'
  const label = fleet ? 'vehicle' : 'shipment'
  const source = shared.logistics
  const [editor, setEditor] = useState(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const approved = shared.approved.data
  const locks = new Set(approved?.locked_shipment_ids || [])
  const lockedTrips = approved?.approved?.result?.optimized?.plan?.trips?.filter(t => t.shipment_ids.some(id => locks.has(id))) || []
  const protectedIds = new Set(lockedTrips.flatMap(t => fleet ? [t.vehicle_id] : t.shipment_ids))

  function open(roster, row, deleting = false) {
    setError(null); setMessage('')
    setEditor({ row: row || (fleet ? EMPTY_VEHICLE : EMPTY_SHIPMENT), original: row?.id, roster, deleting })
  }
  const update = (key, value) => setEditor(old => ({ ...old, row: { ...old.row, [key]: value } }))
  async function save(event) {
    event.preventDefault()
    setBusy(true); setError(null)
    const payload = { expected_revision: editor.roster.revision }
    for (const category of ['vehicles', 'shipments']) payload[category] = editor.roster[category].map(bare[category])
    if (editor.deleting) payload[kind] = payload[kind].filter(v => v.id !== editor.original)
    else if (editor.original) payload[kind] = payload[kind].map(v => v.id === editor.original ? bare[kind](editor.row) : v)
    else payload[kind].push(bare[kind](editor.row))
    try {
      const result = await request(pathWith('/data/logistics', { planning_session: shared.session }), { method: 'PUT', body: payload })
      setMessage(`${editor.row.id} ${editor.deleting ? 'removed' : 'saved'} to logistics revision ${result.data.revision}.`)
      setEditor(null); shared.refresh()
    } catch (failure) { setError(failure) } finally { setBusy(false) }
  }

  return <>
    <Heading section="OPERATIONS" title={fleet ? 'Fleet management' : 'Shipment management'}
      copy={fleet ? 'Manage vehicle capacity and availability for this planning session.' : 'Manage weights, priorities, and delivery targets for the corridor.'}>
      <button className="button primary" disabled={!source.data || busy} onClick={() => open(source.data.data)}><Glyph name="plus" size={17}/>Add {label}</button>
    </Heading>
    <Feedback>{message}</Feedback>
    <Load resource={source} label={kind}>{response => {
      const roster = response.data
      const rows = roster[kind]
      return <>
        <div className="metric-grid three">
          <Metric title={fleet ? 'Vehicles' : 'Shipments'} value={num(rows.length)} hint="Session-scoped simulated records" icon={fleet ? 'truck' : 'package'}/>
          <Metric title={fleet ? 'Available capacity' : 'Total demand'} value={`${num(fleet ? roster.total_capacity_kg : roster.total_demand_kg)} kg`} hint="Single-corridor planning" icon="chart" tone="violet"/>
          <Metric title="Logistics revision" value={roster.revision} hint={roster.revision ? 'Latest saved inputs' : 'Prepared demonstration inputs'} icon="history" tone="blue"/>
        </div>
        {editor && <Panel title={editor.deleting ? `Remove ${editor.row.id}?` : editor.original ? `Edit ${editor.row.id}` : `New ${label}`}
          action={<button className="icon-button" aria-label="Close edit form" onClick={() => setEditor(null)} disabled={busy}><Glyph name="close"/></button>}>
          <form onSubmit={save} className="edit-form">
            {editor.deleting ? <p>This removes the record from future plans. Existing approved trips keep their recorded inputs.</p> :
              <div className="form-grid"><label>Record ID<input autoFocus required value={editor.row.id} readOnly={Boolean(editor.original)} maxLength={64}
                pattern="[A-Za-z0-9][A-Za-z0-9\-]*" onChange={e => update('id', e.target.value)}/></label>
              {fleet ? <>
                <label>Vehicle type<input required maxLength={80} value={editor.row.type} onChange={e => update('type', e.target.value)}/></label>
                <label>Capacity (kg)<input type="number" required min="1" max="100000" value={editor.row.capacity_kg} onChange={e => update('capacity_kg', e.target.value)}/></label>
                <label>Available after (min)<input type="number" required min="0" max="10080" value={editor.row.available_after_min} onChange={e => update('available_after_min', e.target.value)}/></label>
              </> : <>
                <label>Weight (kg)<input type="number" required min="1" max="100000" value={editor.row.weight_kg} onChange={e => update('weight_kg', e.target.value)}/></label>
                <label>Priority<select value={editor.row.priority} onChange={e => update('priority', e.target.value)}><option>low</option><option>medium</option><option>high</option></select></label>
                <label>Delivery target (min)<input type="number" required min="1" max="10080" value={editor.row.delivery_target_min} onChange={e => update('delivery_target_min', e.target.value)}/></label>
                <label>Mandatory deadline (min, optional)<input type="number" min="1" max="10080" value={editor.row.delivery_deadline_min ?? ''} onChange={e => update('delivery_deadline_min', e.target.value)}/></label>
              </>}
            </div>}
            <Feedback error={error}/>
            <div className="form-actions"><button type="button" className="button" disabled={busy} onClick={() => setEditor(null)}>Cancel</button>
              {error?.status === 409 && <button type="button" className="button" onClick={() => { setEditor(null); shared.refresh() }}>Reload logistics</button>}
              <button className={`button ${editor.deleting ? 'danger-button' : 'primary'}`} disabled={busy}>{busy ? 'Saving…' : editor.deleting ? 'Confirm removal' : `Save ${label}`}</button></div>
          </form>
        </Panel>}
        <Panel title={fleet ? 'Vehicle roster' : 'Shipment roster'} subtitle="Edits affect new plans. Locked trips retain all vehicle and shipment commitments."
          action={<Badge tone="violet">Simulated</Badge>}>
          {!rows.length ? <Empty>No {kind} in this session. Add a record to continue.</Empty> :
            <Table headers={fleet ? ['ID', 'Type', 'Capacity', 'Available after', 'Actions'] : ['ID', 'Weight', 'Priority', 'Soft target / deadline', 'Actions']}>
              {rows.map(row => <tr key={row.id}><td><strong>{row.id}</strong></td>
                {fleet ? <><td>{row.type}</td><td>{num(row.capacity_kg)} kg</td><td>{num(row.available_after_min)} min</td></> :
                  <><td>{num(row.weight_kg)} kg</td><td><Badge tone={row.priority}>{row.priority}</Badge></td><td>{num(row.delivery_target_min)} min
                    {row.delivery_deadline_min && <small className="table-sub">Mandatory by {num(row.delivery_deadline_min)} min</small>}</td></>}
                <td><div className="cell-actions">{protectedIds.has(row.id) ? <Badge tone="moderate">Locked trip</Badge> :
                  <><button className="button compact" type="button" aria-label={`Edit ${row.id}`} onClick={() => open(roster, row)}>Edit</button>
                    <button className="button compact ghost" type="button" aria-label={`Remove ${row.id}`} onClick={() => open(roster, row, true)}>Remove</button></>}</div></td>
              </tr>)}
            </Table>}
        </Panel>
      </>
    }}</Load>
  </>
}
