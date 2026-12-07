import { useEffect, useState } from 'react'
import { apiFetch } from './api'
import ComparePanel from './ComparePanel'
import PolicyEndorsementWorkspace from './PolicyEndorsementWorkspace'
import EndorsementRequestsPanel from './EndorsementRequestsPanel'

interface CustomerPortalProps {
  token: string
  role: string
  onUnauthorized: () => void
}

type TabType = 'QUOTE' | 'POLICIES' | 'ENDORSEMENTS' | 'COMPARE' | 'RULES'

interface QuoteLine {
  label: string
  amount: string
}

interface QuoteResponse {
  id: string
  equipment_category: string
  equipment_description: string
  sum_insured: string | number
  age_years: number
  cover: string
  total: string | number
  lines: QuoteLine[]
  status: string
}

interface PurchaseResponse {
  quote_id: string
  policy_id: string
  policy_number: string
  payment_reference: string
  simulated: boolean
  status: string
}

interface PolicyItem {
  id: string
  policy_number: string
  status: string
  start_date: string
  end_date: string
  premium_amount: string | number
  coverage_limit: string | number
  deductible_amount: string | number
  coverage_level?: string
}

interface ClauseItem {
  clause_id: string
  category: string
  title: string
  summary: string
  source_reference: string
  is_fictional: boolean
}

function parseErrorMessage(
  res: Response,
  body: unknown,
): string {
  if (res.status === 403 || res.status === 404) {
    return 'Not available for your account.'
  }
  if (typeof body === 'object' && body !== null && 'detail' in body) {
    const detail = (body as Record<string, unknown>).detail
    if (typeof detail === 'string') {
      return detail
    }
  }
  return 'Request failed.'
}

export default function CustomerPortal({
  token,
  role,
  onUnauthorized,
}: CustomerPortalProps) {
  const [activeTab, setActiveTab] = useState<TabType>('QUOTE')

  // --- Tab 1: Get Quote state ---
  const [equipmentCategory, setEquipmentCategory] = useState('REFRIGERATION')
  const [equipmentDescription, setEquipmentDescription] = useState('')
  const [sumInsured, setSumInsured] = useState('')
  const [ageYears, setAgeYears] = useState('0')
  const [cover, setCover] = useState('BASIC')
  const [quoteLoading, setQuoteLoading] = useState(false)
  const [quoteError, setQuoteError] = useState<string | null>(null)
  const [createdQuote, setCreatedQuote] = useState<QuoteResponse | null>(null)

  // Purchase state
  const [purchasing, setPurchasing] = useState(false)
  const [purchaseError, setPurchaseError] = useState<string | null>(null)
  const [purchaseResult, setPurchaseResult] = useState<PurchaseResponse | null>(null)

  // --- Tab 2: My Policies state ---
  const [policies, setPolicies] = useState<PolicyItem[]>([])
  const [policiesLoading, setPoliciesLoading] = useState(false)
  const [policiesError, setPoliciesError] = useState<string | null>(null)
  const [downloadingId, setDownloadingId] = useState<string | null>(null)
  const [downloadError, setDownloadError] = useState<string | null>(null)
  const [selectedPolicyId, setSelectedPolicyId] = useState('')

  // --- Tab 4: Policy Rules state ---
  const [clauses, setClauses] = useState<ClauseItem[]>([])
  const [clausesLoading, setClausesLoading] = useState(false)
  const [clausesError, setClausesError] = useState<string | null>(null)

  // Load policies when opening My Policies tab
  useEffect(() => {
    if (activeTab !== 'POLICIES') {
      return
    }
    let active = true

    const fetchPolicies = async () => {
      setPoliciesLoading(true)
      setPoliciesError(null)
      try {
        const res = await apiFetch('/api/policies', {}, token)
        if (!active) return

        if (res.status === 401) {
          onUnauthorized()
          return
        }

        if (!res.ok) {
          let body: unknown = null
          try {
            body = await res.json()
          } catch {
            // ignore
          }
          if (active) {
            setPoliciesError(parseErrorMessage(res, body))
          }
          return
        }

        const data: unknown = await res.json()
        if (active) {
          if (Array.isArray(data)) {
            setPolicies(data as PolicyItem[])
          } else {
            setPoliciesError('Request failed.')
          }
        }
      } catch {
        if (active) {
          setPoliciesError('API unreachable')
        }
      } finally {
        if (active) {
          setPoliciesLoading(false)
        }
      }
    }

    void fetchPolicies()
    return () => {
      active = false
    }
  }, [activeTab, token, onUnauthorized])

  // Load clauses when opening Policy Rules tab
  useEffect(() => {
    if (activeTab !== 'RULES') {
      return
    }
    let active = true

    const fetchClauses = async () => {
      setClausesLoading(true)
      setClausesError(null)
      try {
        const res = await apiFetch('/api/clauses', {}, token)
        if (!active) return

        if (res.status === 401) {
          onUnauthorized()
          return
        }

        if (!res.ok) {
          let body: unknown = null
          try {
            body = await res.json()
          } catch {
            // ignore
          }
          if (active) {
            setClausesError(parseErrorMessage(res, body))
          }
          return
        }

        const data: unknown = await res.json()
        if (active) {
          if (Array.isArray(data)) {
            setClauses(data as ClauseItem[])
          } else {
            setClausesError('Request failed.')
          }
        }
      } catch {
        if (active) {
          setClausesError('API unreachable')
        }
      } finally {
        if (active) {
          setClausesLoading(false)
        }
      }
    }

    void fetchClauses()
    return () => {
      active = false
    }
  }, [activeTab, token, onUnauthorized])

  // Handle quote submit
  const handleQuoteSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setQuoteLoading(true)
    setQuoteError(null)
    setCreatedQuote(null)
    setPurchaseResult(null)
    setPurchaseError(null)

    const parsedAge = parseInt(ageYears, 10)
    if (isNaN(parsedAge) || parsedAge < 0) {
      setQuoteError('Age must be a whole number of 0 or more.')
      setQuoteLoading(false)
      return
    }

    try {
      const res = await apiFetch(
        '/api/quotes',
        {
          method: 'POST',
          body: JSON.stringify({
            equipment_category: equipmentCategory,
            equipment_description: equipmentDescription,
            sum_insured: sumInsured,
            age_years: parsedAge,
            cover: cover,
          }),
        },
        token,
      )

      if (res.status === 401) {
        onUnauthorized()
        return
      }

      if (!res.ok) {
        let body: unknown = null
        try {
          body = await res.json()
        } catch {
          // ignore
        }
        setQuoteError(parseErrorMessage(res, body))
        return
      }

      const data: unknown = await res.json()
      if (typeof data === 'object' && data !== null && 'id' in data) {
        setCreatedQuote(data as QuoteResponse)
      } else {
        setQuoteError('Request failed.')
      }
    } catch {
      setQuoteError('API unreachable')
    } finally {
      setQuoteLoading(false)
    }
  }

  // Handle buy quote
  const handlePurchase = async () => {
    if (!createdQuote) return
    setPurchasing(true)
    setPurchaseError(null)

    try {
      const res = await apiFetch(
        `/api/quotes/${encodeURIComponent(createdQuote.id)}/purchase`,
        { method: 'POST' },
        token,
      )

      if (res.status === 401) {
        onUnauthorized()
        return
      }

      if (!res.ok) {
        let body: unknown = null
        try {
          body = await res.json()
        } catch {
          // ignore
        }
        setPurchaseError(parseErrorMessage(res, body))
        return
      }

      const data: unknown = await res.json()
      if (
        typeof data === 'object' &&
        data !== null &&
        'policy_number' in data &&
        'payment_reference' in data
      ) {
        setPurchaseResult(data as PurchaseResponse)
      } else {
        setPurchaseError('Request failed.')
      }
    } catch {
      setPurchaseError('API unreachable')
    } finally {
      setPurchasing(false)
    }
  }

  // Handle download document
  const handleDownloadDocument = async (policy: PolicyItem) => {
    setDownloadingId(policy.id)
    setDownloadError(null)

    try {
      const res = await apiFetch(
        `/api/policies/${encodeURIComponent(policy.id)}/document`,
        {},
        token,
      )

      if (res.status === 401) {
        onUnauthorized()
        return
      }

      if (!res.ok) {
        let body: unknown = null
        try {
          body = await res.json()
        } catch {
          // ignore
        }
        setDownloadError(parseErrorMessage(res, body))
        return
      }

      const blob = await res.blob()
      const url = window.URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `${policy.policy_number}.html`
      document.body.appendChild(a)
      a.click()
      document.body.removeChild(a)
      window.URL.revokeObjectURL(url)
    } catch {
      setDownloadError('API unreachable')
    } finally {
      setDownloadingId(null)
    }
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
      <header>
        <h2>Customer portal (simulated)</h2>
        <p style={{ margin: '4px 0 0 0', color: 'var(--text-muted, #6b7280)' }}>
          Simulated quotes and policies for demonstration only.
        </p>
      </header>

      {/* Tabs navigation */}
      <nav
        style={{
          display: 'flex',
          gap: '8px',
          borderBottom: '1px solid var(--border-color, #e5e7eb)',
          paddingBottom: '8px',
        }}
      >
        <button
          type="button"
          className={activeTab === 'QUOTE' ? 'es-btn-primary' : 'es-btn-secondary'}
          onClick={() => setActiveTab('QUOTE')}
        >
          Get Quote
        </button>
        <button
          type="button"
          className={activeTab === 'POLICIES' ? 'es-btn-primary' : 'es-btn-secondary'}
          onClick={() => setActiveTab('POLICIES')}
        >
          My Policies
        </button>
        {role === 'POLICYHOLDER' && <button
          type="button"
          className={activeTab === 'ENDORSEMENTS' ? 'es-btn-primary' : 'es-btn-secondary'}
          onClick={() => setActiveTab('ENDORSEMENTS')}
        >My Modification Requests</button>}
        <button
          type="button"
          className={activeTab === 'COMPARE' ? 'es-btn-primary' : 'es-btn-secondary'}
          onClick={() => setActiveTab('COMPARE')}
        >
          Compare
        </button>
        <button
          type="button"
          className={activeTab === 'RULES' ? 'es-btn-primary' : 'es-btn-secondary'}
          onClick={() => setActiveTab('RULES')}
        >
          Policy Rules
        </button>
      </nav>

      {/* Tab 1: Get Quote */}
      {activeTab === 'QUOTE' && (
        <section className="es-card">
          <div className="es-card-header">
            <h3>Get a Quote</h3>
          </div>
          <form
            onSubmit={handleQuoteSubmit}
            style={{ display: 'flex', flexDirection: 'column', gap: '14px', maxWidth: '500px' }}
          >
            <div>
              <label htmlFor="quote-category" style={{ display: 'block', fontWeight: 600, marginBottom: '4px' }}>
                Equipment Category
              </label>
              <select
                id="quote-category"
                value={equipmentCategory}
                onChange={(e) => setEquipmentCategory(e.target.value)}
                disabled={quoteLoading}
                style={{ width: '100%', padding: '8px', borderRadius: '4px', border: '1px solid #ccc' }}
              >
                <option value="REFRIGERATION">REFRIGERATION</option>
                <option value="COOKING">COOKING</option>
                <option value="MACHINERY">MACHINERY</option>
                <option value="HVAC">HVAC</option>
                <option value="ELECTRICAL">ELECTRICAL</option>
                <option value="OTHER">OTHER</option>
              </select>
            </div>

            <div>
              <label htmlFor="quote-description" style={{ display: 'block', fontWeight: 600, marginBottom: '4px' }}>
                Equipment Description
              </label>
              <input
                id="quote-description"
                type="text"
                required
                value={equipmentDescription}
                onChange={(e) => setEquipmentDescription(e.target.value)}
                placeholder="e.g. Commercial Double-Door Freezer"
                disabled={quoteLoading}
                style={{ width: '100%', padding: '8px', borderRadius: '4px', border: '1px solid #ccc' }}
              />
            </div>

            <div>
              <label htmlFor="quote-sum-insured" style={{ display: 'block', fontWeight: 600, marginBottom: '4px' }}>
                Sum Insured (₹)
              </label>
              <input
                id="quote-sum-insured"
                type="text"
                required
                value={sumInsured}
                onChange={(e) => setSumInsured(e.target.value)}
                placeholder="e.g. 50000.00"
                disabled={quoteLoading}
                style={{ width: '100%', padding: '8px', borderRadius: '4px', border: '1px solid #ccc' }}
              />
            </div>

            <div>
              <label htmlFor="quote-age-years" style={{ display: 'block', fontWeight: 600, marginBottom: '4px' }}>
                Age in Years
              </label>
              <input
                id="quote-age-years"
                type="number"
                min="0"
                step="1"
                required
                value={ageYears}
                onChange={(e) => setAgeYears(e.target.value)}
                disabled={quoteLoading}
                style={{ width: '100%', padding: '8px', borderRadius: '4px', border: '1px solid #ccc' }}
              />
            </div>

            <div>
              <label htmlFor="quote-cover" style={{ display: 'block', fontWeight: 600, marginBottom: '4px' }}>
                Cover Level
              </label>
              <select
                id="quote-cover"
                value={cover}
                onChange={(e) => setCover(e.target.value)}
                disabled={quoteLoading}
                style={{ width: '100%', padding: '8px', borderRadius: '4px', border: '1px solid #ccc' }}
              >
                <option value="BASIC">BASIC</option>
                <option value="STANDARD">STANDARD</option>
                <option value="COMPREHENSIVE">COMPREHENSIVE</option>
              </select>
            </div>

            <button
              type="submit"
              className="es-btn-primary"
              disabled={quoteLoading}
              style={{ alignSelf: 'flex-start' }}
            >
              {quoteLoading ? 'Calculating…' : 'Calculate Quote'}
            </button>
          </form>

          {quoteLoading && <p style={{ marginTop: '14px' }}>Processing quote request…</p>}

          {quoteError !== null && (
            <p role="alert" className="es-error" style={{ marginTop: '14px' }}>
              {quoteError}
            </p>
          )}

          {createdQuote !== null && (
            <div style={{ marginTop: '24px', borderTop: '1px solid #e5e7eb', paddingTop: '16px' }}>
              <h4>Quote Breakdown</h4>
              <table className="es-table" style={{ width: '100%', maxWidth: '500px', margin: '12px 0' }}>
                <thead>
                  <tr>
                    <th style={{ textAlign: 'left' }}>Item</th>
                    <th style={{ textAlign: 'right' }}>Amount (₹)</th>
                  </tr>
                </thead>
                <tbody>
                  {createdQuote.lines.map((line, idx) => (
                    <tr key={idx}>
                      <td>{line.label}</td>
                      <td style={{ textAlign: 'right' }}>{line.amount}</td>
                    </tr>
                  ))}
                  <tr style={{ fontWeight: 'bold', borderTop: '2px solid #ccc' }}>
                    <td>Total Premium</td>
                    <td style={{ textAlign: 'right' }}>{String(createdQuote.total)}</td>
                  </tr>
                </tbody>
              </table>

              {!purchaseResult && (
                <div>
                  <button
                    type="button"
                    className="es-btn-primary"
                    onClick={handlePurchase}
                    disabled={purchasing}
                  >
                    {purchasing ? 'Purchasing…' : 'Buy this policy'}
                  </button>
                  {purchaseError !== null && (
                    <p role="alert" className="es-error" style={{ marginTop: '8px' }}>
                      {purchaseError}
                    </p>
                  )}
                </div>
              )}

              {purchaseResult !== null && (
                <div style={{ marginTop: '16px', padding: '12px', background: 'var(--status-ok-bg, #ecfdf5)', borderRadius: '4px' }}>
                  <p style={{ fontWeight: 600, margin: '0 0 6px 0', color: 'var(--status-ok-text, #065f46)' }}>
                    Policy purchased successfully!
                  </p>
                  <p style={{ margin: '4px 0' }}>Policy number: {purchaseResult.policy_number}</p>
                  <p style={{ margin: '4px 0' }}>
                    Simulated payment reference: {purchaseResult.payment_reference} (simulated)
                  </p>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Tab 2: My Policies */}
      {activeTab === 'POLICIES' && (
        <section className="es-card">
          <div className="es-card-header">
            <h3>My Policies</h3>
          </div>

          {policiesLoading && <p>Loading policies…</p>}

          {policiesError !== null && (
            <p role="alert" className="es-error">
              {policiesError}
            </p>
          )}

          {downloadError !== null && (
            <p role="alert" className="es-error">
              {downloadError}
            </p>
          )}

          {!policiesLoading && policiesError === null && policies.length === 0 && (
            <p>No policies found for your business.</p>
          )}

          {!policiesLoading && policies.length > 0 && (
            <div style={{ overflowX: 'auto' }}>
              <table className="es-table" style={{ width: '100%' }}>
                <thead>
                  <tr>
                    <th>Policy Number</th>
                    <th>Status</th>
                    <th>Start Date</th>
                    <th>End Date</th>
                    <th>Coverage Limit (₹)</th>
                    <th>Deductible (₹)</th>
                    <th>Coverage</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {policies.map((p) => (
                    <tr key={p.id}>
                      <td style={{ fontWeight: 600 }}>{p.policy_number}</td>
                      <td>{p.status}</td>
                      <td>{p.start_date}</td>
                      <td>{p.end_date}</td>
                      <td>{String(p.coverage_limit)}</td>
                      <td>{String(p.deductible_amount)}</td>
                      <td>{p.coverage_level ?? 'BASIC'}</td>
                      <td>
                        {role === 'POLICYHOLDER' && <button
                          type="button"
                          className="es-btn-primary"
                          onClick={() => setSelectedPolicyId(p.id)}
                        >Policy details / modify</button>}{' '}
                        <button
                          type="button"
                          className="es-btn-secondary"
                          onClick={() => handleDownloadDocument(p)}
                          disabled={downloadingId === p.id}
                        >
                          {downloadingId === p.id ? 'Downloading…' : 'Download document'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {selectedPolicyId && <>
            <button type="button" className="es-btn-secondary" onClick={() => setSelectedPolicyId('')}>Close policy details</button>
            <PolicyEndorsementWorkspace
              policyId={selectedPolicyId}
              token={token}
              onUnauthorized={onUnauthorized}
              onUpdated={() => {
                void apiFetch('/api/policies', {}, token).then((response) => response.json()).then((rows: PolicyItem[]) => setPolicies(rows)).catch(() => setPoliciesError('Could not refresh policies.'))
                setActiveTab('ENDORSEMENTS')
              }}
            />
          </>}
        </section>
      )}

      {activeTab === 'ENDORSEMENTS' && role === 'POLICYHOLDER' && (
        <EndorsementRequestsPanel token={token} onUnauthorized={onUnauthorized} />
      )}

      {/* Tab 3: Compare */}
      {activeTab === 'COMPARE' && (
        <ComparePanel token={token} onUnauthorized={onUnauthorized} />
      )}

      {/* Tab 4: Policy Rules */}
      {activeTab === 'RULES' && (
        <section className="es-card">
          <div className="es-card-header">
            <h3>Policy Rules</h3>
          </div>

          <p style={{ fontStyle: 'italic', color: 'var(--text-muted, #6b7280)', marginBottom: '14px' }}>
            These clauses are fictional, non-binding demo rules.
          </p>

          {clausesLoading && <p>Loading policy rules…</p>}

          {clausesError !== null && (
            <p role="alert" className="es-error">
              {clausesError}
            </p>
          )}

          {!clausesLoading && clausesError === null && clauses.length === 0 && (
            <p>No policy clauses available.</p>
          )}

          {!clausesLoading && clauses.length > 0 && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              {clauses.map((c) => (
                <div
                  key={c.clause_id}
                  style={{
                    padding: '12px 16px',
                    border: '1px solid var(--border-color, #e5e7eb)',
                    borderRadius: '6px',
                    background: 'var(--bg-card, #ffffff)',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '6px' }}>
                    <span style={{ fontWeight: 700, color: 'var(--accent-primary, #4f46e5)' }}>
                      {c.clause_id}
                    </span>
                    <span
                      style={{
                        fontSize: '0.75rem',
                        padding: '2px 6px',
                        background: '#f3f4f6',
                        borderRadius: '4px',
                        fontWeight: 600,
                      }}
                    >
                      {c.category}
                    </span>
                    <strong style={{ marginLeft: '4px' }}>{c.title}</strong>
                  </div>
                  <p style={{ margin: '0 0 6px 0', fontSize: '0.92rem' }}>{c.summary}</p>
                  <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--text-muted, #6b7280)' }}>
                    Source: {c.source_reference}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  )
}
