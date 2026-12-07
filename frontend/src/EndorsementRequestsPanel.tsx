import { useCallback, useEffect, useState } from 'react'
import { apiFetch } from './api'

interface Props { token: string; onUnauthorized: () => void }
interface Item { id: string; endorsement_reference: string; policy_number: string | null; modification_type: string; status: string; reason: string; requested_changes: Record<string, unknown>; original_premium: string; indicative_revised_premium: string; final_revised_premium: string | null; premium_adjustment: string | null; reviewer_comments: string | null; rejection_reason: string | null; additional_information: string | null; customer_response: string | null; events?: { previous_status: string | null; new_status: string; explanation: string; created_at: string }[] }

export default function EndorsementRequestsPanel({ token, onUnauthorized }: Props) {
  const [items, setItems] = useState<Item[]>([])
  const [selected, setSelected] = useState<Item | null>(null)
  const [selectedId, setSelectedId] = useState('')
  const [response, setResponse] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      const result = await apiFetch('/api/endorsements/my-requests', {}, token)
      if (result.status === 401) { onUnauthorized(); return }
      const body = await result.json() as Item[] & { detail?: string }
      if (!result.ok) throw new Error((body as unknown as { detail?: string }).detail ?? 'Could not load requests.')
      setItems(body)
      if (selectedId) {
        const detail = await apiFetch(`/api/endorsements/${encodeURIComponent(selectedId)}`, {}, token)
        if (detail.ok) setSelected(await detail.json() as Item)
      }
    } catch (err) { setError(err instanceof Error ? err.message : 'API unreachable') }
  }, [token, onUnauthorized, selectedId])

  useEffect(() => {
    const refresh = async () => { await load() }
    void refresh()
  }, [load])

  const act = async (path: string, payload: Record<string, string>) => {
    if (!selected) return
    setBusy(true); setError(''); setMessage('')
    try {
      const result = await apiFetch(`/api/endorsements/${encodeURIComponent(selected.id)}/${path}`, { method: 'POST', body: JSON.stringify(payload) }, token)
      if (result.status === 401) { onUnauthorized(); return }
      const body = await result.json() as Item & { detail?: string }
      if (!result.ok) throw new Error(body.detail ?? 'Could not update this request.')
      setMessage(`${body.endorsement_reference} is now ${body.status.replaceAll('_', ' ')}.`)
      setSelected(body); setResponse(''); await load()
    } catch (err) { setError(err instanceof Error ? err.message : 'API unreachable') }
    finally { setBusy(false) }
  }

  return <section className="es-card">
    <div className="es-card-header"><h3>My Policy Modification Requests</h3><button className="es-btn-secondary" type="button" onClick={() => void load()}>Refresh</button></div>
    {error && <p role="alert" className="es-error">{error}</p>}{message && <p role="status">{message}</p>}
    {items.length === 0 ? <p>You have no policy modification requests.</p> : <div style={{ overflowX: 'auto' }}><table className="es-table" style={{ width: '100%' }}><thead><tr><th>Reference</th><th>Policy</th><th>Modification</th><th>Status</th><th>Action</th></tr></thead><tbody>{items.map((item) => <tr key={item.id}><td>{item.endorsement_reference}</td><td>{item.policy_number}</td><td>{item.modification_type.replaceAll('_', ' ')}</td><td>{item.status.replaceAll('_', ' ')}</td><td><button className="es-btn-secondary" onClick={() => { setSelected(item); setSelectedId(item.id); void apiFetch(`/api/endorsements/${encodeURIComponent(item.id)}`, {}, token).then((res) => res.json()).then((data: Item) => setSelected(data)) }}>View details</button></td></tr>)}</tbody></table></div>}
    {selected && <section className="es-card" style={{ marginTop: 16 }}><div className="es-card-header"><h4>{selected.endorsement_reference} · {selected.status.replaceAll('_', ' ')}</h4></div>
      <p>Policy: {selected.policy_number} · Change: {selected.modification_type.replaceAll('_', ' ')}</p>
      <p>Reason: {selected.reason}</p><p>Requested details: <code>{JSON.stringify(selected.requested_changes)}</code></p>
      <p>Annual premium: ₹{selected.original_premium} → indicative ₹{selected.indicative_revised_premium}{selected.final_revised_premium ? ` · final ₹${selected.final_revised_premium}` : ''}</p>
      {selected.reviewer_comments && <p>OPS comments: {selected.reviewer_comments}</p>}
      {selected.rejection_reason && <p>Rejection reason: {selected.rejection_reason}</p>}
      {selected.additional_information && <p>Information requested: {selected.additional_information}</p>}
      {selected.status === 'ADDITIONAL_INFORMATION_REQUIRED' && <><label>Your response<textarea rows={3} maxLength={2000} value={response} onChange={(event) => setResponse(event.target.value)} /></label><p><button className="es-btn-primary" disabled={busy || !response.trim()} onClick={() => void act('additional-information', { message: response })}>Send information to reviewer</button></p></>}
      {selected.status === 'DRAFT' && <p><button className="es-btn-primary" disabled={busy} onClick={() => void act('submit', { note: 'Customer confirmed the modification request.' })}>Submit request for review</button></p>}
      {['DRAFT', 'SUBMITTED', 'UNDER_REVIEW', 'ADDITIONAL_INFORMATION_REQUIRED'].includes(selected.status) && <button className="es-btn-secondary" disabled={busy} onClick={() => { if (window.confirm('Withdraw this policy modification request?')) void act('withdraw', { note: 'Withdrawn by policyholder.' }) }}>Withdraw request</button>}
      <h4>Request history</h4><ol>{selected.events?.map((event, index) => <li key={`${event.new_status}-${index}`}>{event.previous_status ?? 'New'} → {event.new_status} · {event.explanation} · {new Date(event.created_at).toLocaleString()}</li>)}</ol>
    </section>}
  </section>
}
