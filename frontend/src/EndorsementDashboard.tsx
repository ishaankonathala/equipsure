import { useCallback, useEffect, useMemo, useState } from 'react'
import { apiFetch } from './api'

interface Props { token: string; onUnauthorized: () => void }
interface Endorsement {
  id: string; endorsement_reference: string; policy_id: string; policy_number: string | null;
  requested_by_user_id: string; customer_email: string | null; business_name: string | null; assigned_reviewer_id: string | null; assigned_reviewer_email?: string | null; modification_type: string; status: string; reason: string;
  requested_changes: Record<string, unknown>; premium_inputs: Record<string, unknown>;
  current_policy_version: number; original_premium: string; indicative_revised_premium: string;
  final_revised_premium: string | null; premium_adjustment: string | null; effective_date: string;
  reviewer_comments: string | null; rejection_reason: string | null; additional_information: string | null;
  customer_response: string | null; events?: { previous_status: string | null; new_status: string; explanation: string; created_at: string }[]
}
interface PolicyDetail { status: string; sum_insured: string; coverage_level: string; annual_premium: string; current_version: number; equipment: { description: string; category: string; sum_insured: string; age_years: number }[]; clauses: { clause_id: string; title: string; summary: string }[] }
interface Summary { total: number; submitted: number; under_review: number; additional_information_required: number; approved: number; rejected: number; recent: Endorsement[] }

export default function EndorsementDashboard({ token, onUnauthorized }: Props) {
  const [items, setItems] = useState<Endorsement[]>([])
  const [summary, setSummary] = useState<Summary>({ total: 0, submitted: 0, under_review: 0, additional_information_required: 0, approved: 0, rejected: 0, recent: [] })
  const [selectedId, setSelectedId] = useState('')
  const [detail, setDetail] = useState<Endorsement | null>(null)
  const [policyDetail, setPolicyDetail] = useState<PolicyDetail | null>(null)
  const [filter, setFilter] = useState('')
  const [query, setQuery] = useState('')
  const [note, setNote] = useState('')
  const [reason, setReason] = useState('')
  const [info, setInfo] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const selected = useMemo(() => detail ?? items.find((item) => item.id === selectedId) ?? null, [detail, items, selectedId])

  const load = useCallback(async (detailId = selectedId) => {
    setError('')
    try {
      const params = new URLSearchParams()
      if (filter) params.set('status', filter)
      if (query.trim()) params.set('query', query.trim())
      const response = await apiFetch(`/api/ops/endorsements?${params.toString()}`, {}, token)
      if (response.status === 401) { onUnauthorized(); return }
      const data = await response.json() as { items?: Endorsement[]; summary?: Summary; detail?: string }
      if (!response.ok) throw new Error(data.detail ?? 'Could not load endorsement requests.')
      setItems(data.items ?? [])
      setSummary(data.summary ?? { total: 0, submitted: 0, under_review: 0, additional_information_required: 0, approved: 0, rejected: 0, recent: [] })
      if (detailId) {
        const detailResponse = await apiFetch(`/api/endorsements/${encodeURIComponent(detailId)}`, {}, token)
        if (detailResponse.ok) {
          const detailData = await detailResponse.json() as Endorsement
          setDetail(detailData)
          const policyResponse = await apiFetch(`/api/policies/${encodeURIComponent(detailData.policy_id)}`, {}, token)
          if (policyResponse.ok) setPolicyDetail(await policyResponse.json() as PolicyDetail)
        }
      } else if (data.items?.length) { setSelectedId(data.items[0].id); setDetail(null) }
    } catch (err) { setError(err instanceof Error ? err.message : 'API unreachable') }
  }, [filter, query, token, onUnauthorized, selectedId])

  useEffect(() => {
    const refresh = async () => { await load('') }
    void refresh()
  }, [load])

  const action = async (path: string, body: Record<string, unknown>) => {
    if (!selected) return
    setBusy(true); setError(''); setMessage('')
    try {
      const response = await apiFetch(`/api/ops/endorsements/${encodeURIComponent(selected.id)}/${path}`, { method: 'POST', body: JSON.stringify(body) }, token)
      if (response.status === 401) { onUnauthorized(); return }
      const data = await response.json() as Endorsement & { detail?: string }
      if (!response.ok) throw new Error(data.detail ?? 'Action failed.')
      setMessage(`${data.endorsement_reference} updated to ${data.status}.`)
      setNote(''); setInfo(''); setReason('')
      setDetail(null)
      setPolicyDetail(null)
      await load(selected.id)
    } catch (err) { setError(err instanceof Error ? err.message : 'API unreachable') }
    finally { setBusy(false) }
  }

  const approve = () => {
    if (!selected) return
    const inputs = selected.premium_inputs as { annual_premium_difference?: string; estimated_endorsement_adjustment?: string; proration_method?: string }
    const confirmed = window.confirm(
      `Confirm approval and apply this endorsement?\n\nPolicy: ${selected.policy_number}\nType: ${selected.modification_type.replaceAll('_', ' ')}\nChanges: ${JSON.stringify(selected.requested_changes)}\nAnnual premium: ₹${selected.original_premium} → ₹${selected.indicative_revised_premium}\nPremium difference: ₹${inputs.annual_premium_difference ?? 'recalculated on approval'}\nEstimated remaining-term adjustment: ₹${inputs.estimated_endorsement_adjustment ?? selected.premium_adjustment}\nEffective: ${selected.effective_date}\nRule: ${inputs.proration_method ?? 'REMAINING_DAYS'}\n\nThe backend recalculates before applying. This does not collect or refund money.`
    )
    if (confirmed) void action('approve', { confirm: true, note })
  }

  return <section className="es-card">
    <div className="es-card-header"><h2>Policy Management · Endorsements</h2></div>
    <div style={{ display: 'flex', gap: 18, flexWrap: 'wrap' }}><span>Total: {summary.total}</span><span>Pending: {summary.submitted}</span><span>Under review: {summary.under_review}</span><span>More information: {summary.additional_information_required}</span><span>Approved/applied: {summary.approved}</span><span>Rejected: {summary.rejected}</span></div>
    <div style={{ display: 'flex', gap: 8, margin: '14px 0' }}>
      <input aria-label="Search endorsements" placeholder="Search reference, policy or customer" value={query} onChange={(event) => setQuery(event.target.value)} />
      <select aria-label="Filter status" value={filter} onChange={(event) => setFilter(event.target.value)}><option value="">All statuses</option>{['SUBMITTED','UNDER_REVIEW','ADDITIONAL_INFORMATION_REQUIRED','APPLIED','REJECTED','WITHDRAWN'].map((s) => <option key={s}>{s}</option>)}</select>
      <button type="button" className="es-btn-secondary" onClick={() => void load()}>Refresh</button>
    </div>
    {error && <p role="alert" className="es-error">{error}</p>}{message && <p role="status">{message}</p>}
    <h3>Recently submitted requests</h3>{summary.recent.length === 0 ? <p>No recent endorsement requests.</p> : <ul>{summary.recent.map((item) => <li key={item.id}>{item.endorsement_reference} · {item.policy_number} · {item.status.replaceAll('_', ' ')}</li>)}</ul>}
    {items.length === 0 ? <p>No endorsement requests match this view.</p> : <div style={{ overflowX: 'auto' }}><table className="es-table" style={{ width: '100%' }}><thead><tr><th>Reference</th><th>Policy</th><th>Customer / business</th><th>Modification</th><th>Current annual premium</th><th>Requested annual premium</th><th>Status</th><th>Reviewer</th><th>Action</th></tr></thead><tbody>{items.map((item) => <tr key={item.id}><td>{item.endorsement_reference}</td><td>{item.policy_number}</td><td>{item.customer_email}<br />{item.business_name}</td><td>{item.modification_type.replaceAll('_', ' ')}</td><td>₹{item.original_premium}</td><td>₹{item.indicative_revised_premium}</td><td>{item.status.replaceAll('_', ' ')}</td><td>{item.assigned_reviewer_email ?? 'Unassigned'}</td><td><button className="es-btn-secondary" type="button" onClick={() => { setSelectedId(item.id); setDetail(null); setPolicyDetail(null); void load(item.id) }}>Review</button></td></tr>)}</tbody></table></div>}
    {selected && <section className="es-card" style={{ marginTop: 18 }}><div className="es-card-header"><h3>{selected.endorsement_reference} · {selected.status}</h3></div>
      {policyDetail && <><h4>Current policy at review</h4><p>{policyDetail.status} · Version {policyDetail.current_version} · {policyDetail.coverage_level} · ₹{policyDetail.sum_insured} sum insured · ₹{policyDetail.annual_premium} annual premium</p><ul>{policyDetail.equipment.map((item, index) => <li key={`${item.description}-${index}`}>{item.description} ({item.category}) · age {item.age_years} · ₹{item.sum_insured} insured</li>)}</ul><details><summary>Applicable demo clauses</summary><ul>{policyDetail.clauses.map((clause) => <li key={clause.clause_id}><b>{clause.clause_id} · {clause.title}</b>: {clause.summary}</li>)}</ul></details></>}
      <p>Policy {selected.policy_number} · Policy version at request: {selected.current_policy_version} · Effective date: {selected.effective_date}</p>
      <p><b>Modification:</b> {selected.modification_type.replaceAll('_', ' ')} · <b>Reason:</b> {selected.reason}</p>
      <p><b>Requested changes:</b> <code>{JSON.stringify(selected.requested_changes)}</code></p>
      <details><summary>Original policy snapshot and premium calculation</summary><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{JSON.stringify(selected.premium_inputs, null, 2)}</pre></details>
      <p><b>Annual premium:</b> ₹{selected.original_premium} → ₹{selected.indicative_revised_premium} · <b>Indicative adjustment:</b> ₹{selected.premium_adjustment}</p>
      {selected.additional_information && <p><b>Information requested:</b> {selected.additional_information}</p>}
      {selected.customer_response && <p><b>Customer response:</b> {selected.customer_response}</p>}
      {selected.rejection_reason && <p><b>Rejection reason:</b> {selected.rejection_reason}</p>}
      <label>Reviewer note<textarea value={note} onChange={(event) => setNote(event.target.value)} rows={2} maxLength={2000} /></label>
      {selected.status === 'SUBMITTED' && <p><button className="es-btn-secondary" disabled={busy} onClick={() => void action('review', { note })}>Start review</button></p>}
      {['UNDER_REVIEW', 'ADDITIONAL_INFORMATION_REQUIRED'].includes(selected.status) && <>
        <label>Request information from customer<textarea value={info} onChange={(event) => setInfo(event.target.value)} rows={2} maxLength={2000} /></label>
        <p><button className="es-btn-secondary" disabled={busy || !info.trim()} onClick={() => void action('request-information', { message: info })}>Request additional information</button></p>
      </>}
      {selected.status === 'UNDER_REVIEW' && <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button className="es-btn-primary" disabled={busy} onClick={approve}>Confirm and apply approval</button>
        <input aria-label="Rejection reason" placeholder="Mandatory rejection reason" value={reason} onChange={(event) => setReason(event.target.value)} />
        <button className="es-btn-secondary" disabled={busy || !reason.trim()} onClick={() => void action('reject', { reason })}>Reject request</button>
      </div>}
      <h4>Endorsement audit history</h4><ol>{selected.events?.map((event, index) => <li key={`${event.new_status}-${index}`}>{event.previous_status ?? 'New'} → {event.new_status} · {event.explanation} · {new Date(event.created_at).toLocaleString()}</li>)}</ol>
      <p><small>Approval recalculates pricing and applies the policy version in one database transaction. Premium adjustment is illustrative and no payment or refund is made.</small></p>
    </section>}
  </section>
}
