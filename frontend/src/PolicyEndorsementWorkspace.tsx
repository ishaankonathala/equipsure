import { useEffect, useMemo, useState } from 'react'
import { apiFetch } from './api'

interface Props { policyId: string; token: string; onUnauthorized: () => void; onUpdated: () => void }
interface Equipment { id: string; category: string; description: string; serial_number: string | null; sum_insured: string; age_years: number }
interface Version { id: string; version_number: number; endorsement_id: string | null; sum_insured: string; coverage_level: string; annual_premium: string; effective_from: string; snapshot: Record<string, unknown> }
interface PolicyDetail { id: string; policy_number: string; status: string; start_date: string; end_date: string; annual_premium: string; sum_insured: string; coverage_level: string; deductible_amount: string; current_version: number; equipment: Equipment[]; available_equipment: { id: string; category: string; description: string; serial_number: string | null }[]; clauses: { clause_id: string; title: string; summary: string }[]; versions: Version[] }
interface Preview { current_sum_insured: string; revised_sum_insured: string; current_coverage_level: string; revised_coverage_level: string; current_annual_premium: string; revised_annual_premium: string; annual_premium_difference: string; estimated_endorsement_adjustment: string; adjustment_type: string; effective_date: string; proration_method: string; remaining_days: number; policy_term_days: number; indicative_only: boolean }
const types = ['INCREASE_SUM_INSURED', 'DECREASE_SUM_INSURED', 'UPGRADE_COVERAGE', 'DOWNGRADE_COVERAGE', 'UPDATE_EQUIPMENT', 'ADD_EQUIPMENT', 'REMOVE_EQUIPMENT']
const categories = ['REFRIGERATION', 'COOKING', 'MACHINERY', 'HVAC', 'ELECTRICAL', 'OTHER']

export default function PolicyEndorsementWorkspace({ policyId, token, onUnauthorized, onUpdated }: Props) {
  const [policy, setPolicy] = useState<PolicyDetail | null>(null)
  const [loadError, setLoadError] = useState('')
  const [kind, setKind] = useState(types[0])
  const [sum, setSum] = useState('')
  const [coverage, setCoverage] = useState('STANDARD')
  const [equipmentId, setEquipmentId] = useState('')
  const [existingEquipmentId, setExistingEquipmentId] = useState('')
  const [description, setDescription] = useState('')
  const [category, setCategory] = useState('REFRIGERATION')
  const [age, setAge] = useState('0')
  const [serialNumber, setSerialNumber] = useState('')
  const [reason, setReason] = useState('')
  const [effectiveDate, setEffectiveDate] = useState(new Date().toISOString().slice(0, 10))
  const [preview, setPreview] = useState<Preview | null>(null)
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  const selectedEquipment = useMemo(() => policy?.equipment.find((item) => item.id === equipmentId) ?? null, [policy, equipmentId])

  useEffect(() => {
    let live = true
    void apiFetch(`/api/policies/${encodeURIComponent(policyId)}`, {}, token)
      .then(async (response) => {
        if (response.status === 401) { onUnauthorized(); return }
        if (!response.ok) throw new Error('Could not load policy details.')
        const data = await response.json() as PolicyDetail
        if (live) {
          setPolicy(data)
          setEquipmentId(data.equipment[0]?.id ?? '')
          setSum(data.sum_insured)
          setCoverage(data.coverage_level)
        }
      })
      .catch((error: unknown) => { if (live) setLoadError(error instanceof Error ? error.message : 'Could not load policy details.') })
    return () => { live = false }
  }, [policyId, token, onUnauthorized])

  const changes = (): Record<string, string | number> => {
    if (kind.includes('SUM_INSURED')) return { sum_insured: sum }
    if (kind.includes('COVERAGE')) return { coverage_level: coverage }
    if (kind === 'UPDATE_EQUIPMENT') return {
      equipment_id: equipmentId,
      description: description || selectedEquipment?.description || '',
      category: category || selectedEquipment?.category || '',
      age_years: Number(age || selectedEquipment?.age_years || 0),
      serial_number: serialNumber || selectedEquipment?.serial_number || '',
    }
    if (kind === 'ADD_EQUIPMENT') return existingEquipmentId
      ? { existing_equipment_id: existingEquipmentId, age_years: Number(age), sum_insured: sum }
      : { description, category, age_years: Number(age), sum_insured: sum, serial_number: serialNumber }
    return { equipment_id: equipmentId }
  }

  const runPreview = async () => {
    setBusy(true); setMessage(''); setPreview(null)
    try {
      const response = await apiFetch(`/api/policies/${encodeURIComponent(policyId)}/endorsements/preview`, {
        method: 'POST', body: JSON.stringify({ modification_type: kind, requested_changes: changes(), effective_date: effectiveDate }),
      }, token)
      if (response.status === 401) { onUnauthorized(); return }
      const body = await response.json() as Preview & { detail?: string }
      if (!response.ok) throw new Error(body.detail ?? 'Could not calculate premium preview.')
      setPreview(body)
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Could not reach the API.') }
    finally { setBusy(false) }
  }

  const submit = async () => {
    if (!preview || !reason.trim()) { setMessage('Calculate a preview and provide a reason before submitting.'); return }
    const confirmed = window.confirm(`Submit this policy change for review?\n\nAnnual premium: ₹${preview.current_annual_premium} → ₹${preview.revised_annual_premium}\nEstimated remaining-term adjustment: ₹${preview.estimated_endorsement_adjustment}\n\nThe estimate is indicative and requires OPS/Admin approval.`)
    if (!confirmed) return
    setBusy(true); setMessage('')
    try {
      const createResponse = await apiFetch(`/api/policies/${encodeURIComponent(policyId)}/endorsements`, {
        method: 'POST', body: JSON.stringify({ modification_type: kind, requested_changes: changes(), reason: reason.trim(), effective_date: effectiveDate }),
      }, token)
      if (createResponse.status === 401) { onUnauthorized(); return }
      const created = await createResponse.json() as { id?: string; detail?: string }
      if (!createResponse.ok || !created.id) throw new Error(created.detail ?? 'Could not create endorsement request.')
      const submitResponse = await apiFetch(`/api/endorsements/${encodeURIComponent(created.id)}/submit`, {
        method: 'POST', body: JSON.stringify({ note: 'Customer confirmed the modification request.' }),
      }, token)
      if (submitResponse.status === 401) { onUnauthorized(); return }
      const submitted = await submitResponse.json() as { endorsement_reference?: string; detail?: string }
      if (!submitResponse.ok) throw new Error(submitted.detail ?? 'Request saved but could not be submitted. You can retry from My Requests.')
      setMessage(`Your policy modification request ${submitted.endorsement_reference ?? ''} has been submitted successfully. It is pending review by our insurance operations team.`)
      setPreview(null); setReason(''); onUpdated()
    } catch (error) { setMessage(error instanceof Error ? error.message : 'Could not reach the API.') }
    finally { setBusy(false) }
  }

  if (loadError) return <p role="alert" className="es-error">{loadError}</p>
  if (!policy) return <p role="status">Loading policy details…</p>

  const isEquipmentEdit = kind === 'UPDATE_EQUIPMENT' || kind === 'ADD_EQUIPMENT'
  return <section className="es-card" style={{ marginTop: 16 }}>
    <div className="es-card-header"><h3>{policy.policy_number} · Policy details</h3><span>Version {policy.current_version}</span></div>
    <p>Status: {policy.status} · {policy.start_date} to {policy.end_date}</p>
    <p>Sum insured: ₹{policy.sum_insured} · Coverage: {policy.coverage_level} · Annual premium: ₹{policy.annual_premium}</p>
    <h4>Covered equipment</h4>
    <ul>{policy.equipment.map((item) => <li key={item.id}>{item.description} ({item.category}) · ₹{item.sum_insured} · age {item.age_years} years</li>)}</ul>
    {policy.clauses.length > 0 && <details><summary>Policy clauses</summary><ul>{policy.clauses.map((clause) => <li key={clause.clause_id}><b>{clause.clause_id} · {clause.title}:</b> {clause.summary}</li>)}</ul></details>}

    <h4>Request policy modification</h4>
    <p>Changes are estimates until an OPS/Admin reviewer approves them. You cannot directly edit an issued policy or its premium.</p>
    <div style={{ display: 'grid', gap: 12, maxWidth: 640 }}>
      <label>Modification type <select value={kind} disabled={policy.status !== 'ACTIVE'} onChange={(event) => {
        const next = event.target.value
        setKind(next); setPreview(null)
        if (next === 'ADD_EQUIPMENT') { setSum(''); setDescription(''); setSerialNumber(''); setExistingEquipmentId('') }
        if (next === 'UPDATE_EQUIPMENT' && selectedEquipment) { setDescription(selectedEquipment.description); setCategory(selectedEquipment.category); setAge(String(selectedEquipment.age_years)); setSerialNumber(selectedEquipment.serial_number ?? '') }
        if (next === 'UPGRADE_COVERAGE') setCoverage(policy.coverage_level === 'BASIC' ? 'STANDARD' : 'COMPREHENSIVE')
        if (next === 'DOWNGRADE_COVERAGE') setCoverage(policy.coverage_level === 'COMPREHENSIVE' ? 'STANDARD' : 'BASIC')
      }}>{types.filter((value) => !(value === 'UPGRADE_COVERAGE' && policy.coverage_level === 'COMPREHENSIVE') && !(value === 'DOWNGRADE_COVERAGE' && policy.coverage_level === 'BASIC')).map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select></label>
      {(kind.includes('SUM_INSURED') || kind === 'ADD_EQUIPMENT') && <label>{kind === 'ADD_EQUIPMENT' ? 'New equipment sum insured (₹)' : 'Requested total sum insured (₹)'}<input type="number" min="1" step="0.01" value={sum} onChange={(event) => { setSum(event.target.value); setPreview(null) }} /></label>}
      {kind === 'ADD_EQUIPMENT' && policy.available_equipment.length > 0 && <label>Add equipment record<select value={existingEquipmentId} onChange={(event) => { setExistingEquipmentId(event.target.value); setPreview(null) }}><option value="">Create a new equipment record</option>{policy.available_equipment.map((item) => <option key={item.id} value={item.id}>{item.description} ({item.category}){item.serial_number ? ` · ${item.serial_number}` : ''}</option>)}</select><small>Choose an existing business item to avoid creating a duplicate.</small></label>}
      {kind.includes('COVERAGE') && <label>Requested coverage <select value={coverage} onChange={(event) => { setCoverage(event.target.value); setPreview(null) }}>{['BASIC', 'STANDARD', 'COMPREHENSIVE'].filter((value) => kind === 'UPGRADE_COVERAGE' ? ['BASIC', 'STANDARD', 'COMPREHENSIVE'].indexOf(value) > ['BASIC', 'STANDARD', 'COMPREHENSIVE'].indexOf(policy.coverage_level) : ['BASIC', 'STANDARD', 'COMPREHENSIVE'].indexOf(value) < ['BASIC', 'STANDARD', 'COMPREHENSIVE'].indexOf(policy.coverage_level)).map((value) => <option key={value}>{value}</option>)}</select><small>Current coverage: {policy.coverage_level}</small></label>}
      {(kind === 'UPDATE_EQUIPMENT' || kind === 'REMOVE_EQUIPMENT') && <label>Covered equipment <select value={equipmentId} onChange={(event) => {
        const nextId = event.target.value; setEquipmentId(nextId); setPreview(null)
        const nextEquipment = policy.equipment.find((item) => item.id === nextId)
        if (kind === 'UPDATE_EQUIPMENT' && nextEquipment) { setDescription(nextEquipment.description); setCategory(nextEquipment.category); setAge(String(nextEquipment.age_years)); setSerialNumber(nextEquipment.serial_number ?? '') }
      }}>{policy.equipment.map((item) => <option key={item.id} value={item.id}>{item.description}</option>)}</select></label>}
      {isEquipmentEdit && (kind !== 'ADD_EQUIPMENT' || !existingEquipmentId) && <>
        {kind === 'UPDATE_EQUIPMENT' && <p>Current: {selectedEquipment?.description} · {selectedEquipment?.category} · age {selectedEquipment?.age_years}</p>}
        <label>Equipment description<input maxLength={200} value={description} onChange={(event) => { setDescription(event.target.value); setPreview(null) }} placeholder={kind === 'UPDATE_EQUIPMENT' ? selectedEquipment?.description : 'Commercial coffee machine'} /></label>
        <label>Equipment category<select value={category} onChange={(event) => { setCategory(event.target.value); setPreview(null) }}>{categories.map((value) => <option key={value}>{value}</option>)}</select></label>
        <label>Equipment age (years)<input type="number" min="0" max="100" step="1" value={age} onChange={(event) => { setAge(event.target.value); setPreview(null) }} /></label>
      </>}
      {kind === 'ADD_EQUIPMENT' && existingEquipmentId && <p>Selected business equipment: {policy.available_equipment.find((item) => item.id === existingEquipmentId)?.description}. No master equipment details will be changed.</p>}
      {kind === 'UPDATE_EQUIPMENT' && <label>Serial number (optional)<input maxLength={100} value={serialNumber} onChange={(event) => { setSerialNumber(event.target.value); setPreview(null) }} /></label>}
      {kind === 'ADD_EQUIPMENT' && !existingEquipmentId && <label>Serial number (optional)<input maxLength={100} value={serialNumber} onChange={(event) => { setSerialNumber(event.target.value); setPreview(null) }} /></label>}
      {kind === 'ADD_EQUIPMENT' && existingEquipmentId && <label>Equipment age (years)<input type="number" min="0" max="100" step="1" value={age} onChange={(event) => { setAge(event.target.value); setPreview(null) }} /></label>}
      <label>Effective date<input type="date" min={new Date().toISOString().slice(0, 10)} max={policy.end_date} value={effectiveDate} onChange={(event) => { setEffectiveDate(event.target.value); setPreview(null) }} /></label>
      <label>Reason<textarea maxLength={2000} required value={reason} onChange={(event) => setReason(event.target.value)} rows={3} /></label>
      <button type="button" className="es-btn-secondary" disabled={busy} onClick={() => void runPreview()}>{busy ? 'Working…' : 'Calculate indicative premium'}</button>
    </div>
    {policy.status !== 'ACTIVE' && <p role="alert">Only active policies within their coverage period can be modified.</p>}
    {preview && <div className="es-card" style={{ marginTop: 14 }}><h4>Modification preview</h4>
      <p>Sum insured: ₹{preview.current_sum_insured} → ₹{preview.revised_sum_insured}</p>
      <p>Coverage: {preview.current_coverage_level} → {preview.revised_coverage_level}</p>
      <p>Annual premium: ₹{preview.current_annual_premium} → ₹{preview.revised_annual_premium} (difference ₹{preview.annual_premium_difference})</p>
      <p>Indicative remaining-term adjustment: ₹{preview.estimated_endorsement_adjustment} ({preview.adjustment_type.replaceAll('_', ' ').toLowerCase()})</p>
      <small>Demo rule: {preview.proration_method}, {preview.remaining_days} of {preview.policy_term_days} policy days. This is not a charge or refund.</small>
      <p><button type="button" className="es-btn-primary" disabled={busy || !reason.trim()} onClick={() => void submit()}>Review and submit request</button></p>
    </div>}
    {message && <p role="status">{message}</p>}
    <h4>Policy version history</h4>
    <ol>{policy.versions.map((version) => <li key={version.id}>Version {version.version_number} · {version.effective_from} · {version.coverage_level} · ₹{version.sum_insured} insured · annual premium ₹{version.annual_premium}{version.endorsement_id ? ` · endorsement ${version.endorsement_id}` : ' · original policy'}</li>)}</ol>
  </section>
}
