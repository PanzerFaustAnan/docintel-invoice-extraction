import { useEffect, useState } from 'react'
import { correctDocument, getDocument, getDocumentText, reprocessDocument } from '../api.js'
import { StatusBadge } from './DocumentList.jsx'

const FIELDS = [
  ['invoice_number', 'Invoice number', 'text'],
  ['invoice_date', 'Invoice date', 'date'],
  ['supplier_name', 'Supplier', 'text'],
  ['customer_name', 'Customer', 'text'],
  ['subtotal', 'Subtotal', 'number'],
  ['tax', 'Tax', 'number'],
  ['total', 'Total', 'number'],
  ['currency', 'Currency', 'text'],
]

export default function DocumentDetail({ id, onChanged }) {
  const [doc, setDoc] = useState(null)
  const [form, setForm] = useState({})
  const [pages, setPages] = useState(null)
  const [message, setMessage] = useState('')

  useEffect(() => {
    let timer
    let stopped = false
    setPages(null)
    setMessage('')
    async function load() {
      const d = await getDocument(id)
      if (stopped) return
      setDoc(d)
      setForm(d.extraction || {})
      if (d.status === 'queued' || d.status === 'processing') timer = setTimeout(load, 2000)
    }
    load().catch((e) => setMessage(e.message))
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [id])

  if (!doc) return <p className="muted">Loading…</p>

  async function save() {
    const changed = {}
    for (const [name, , type] of FIELDS) {
      const value = form[name] === '' ? null : type === 'number' && form[name] != null ? Number(form[name]) : form[name]
      if (value !== (doc.extraction?.[name] ?? null)) changed[name] = value
    }
    if (!Object.keys(changed).length) return setMessage('Nothing changed')
    try {
      const updated = await correctDocument(id, changed)
      setDoc(updated)
      setForm(updated.extraction)
      setMessage('Saved and re-validated')
      onChanged()
    } catch (e) {
      setMessage(`Save failed: ${e.message}`)
    }
  }

  async function reprocess() {
    try {
      await reprocessDocument(id)
      setDoc({ ...doc, status: 'queued', progress: 0 })
      onChanged()
      setTimeout(() => getDocument(id).then(setDoc), 2000)
    } catch (e) {
      setMessage(e.message)
    }
  }

  const errors = doc.issues.filter((i) => i.severity === 'error')
  const warnings = doc.issues.filter((i) => i.severity === 'warning')

  return (
    <div className="card detail">
      <h2>{doc.filename}</h2>
      <p>
        <StatusBadge doc={doc} /> · {doc.page_count ?? '?'} page(s)
        {doc.processing_ms != null && ` · ${(doc.processing_ms / 1000).toFixed(1)} s`}
        {doc.needs_review && <span className="badge review">needs review</span>}
      </p>
      {doc.error && <p className="error">{doc.error}</p>}
      {(doc.status === 'failed' || doc.status === 'done') && (
        <button className="secondary" onClick={reprocess}>Reprocess</button>
      )}
      {message && <p className="muted">{message}</p>}

      {doc.extraction && (
        <>
          <h3>Extracted fields</h3>
          <div className="fields">
            {FIELDS.map(([name, label, type]) => (
              <label key={name}>
                <span>{label} <small className={`status ${doc.field_status?.[name]}`}>{doc.field_status?.[name]}</small></span>
                <input type={type} step="0.01" value={form[name] ?? ''}
                       onChange={(e) => setForm({ ...form, [name]: e.target.value })} />
              </label>
            ))}
          </div>
          <button onClick={save}>Save corrections</button>

          <h3>Line items</h3>
          <table>
            <thead><tr><th>Description</th><th>Qty</th><th>Unit price</th><th>Amount</th></tr></thead>
            <tbody>
              {doc.extraction.line_items.map((item, i) => (
                <tr key={i}><td>{item.description}</td><td>{item.quantity ?? '—'}</td>
                  <td>{item.unit_price ?? '—'}</td><td>{item.amount ?? '—'}</td></tr>
              ))}
              {!doc.extraction.line_items.length && <tr><td colSpan="4" className="muted">None found</td></tr>}
            </tbody>
          </table>
        </>
      )}

      {doc.issues.length > 0 && (
        <>
          <h3>Validation ({errors.length} errors, {warnings.length} warnings)</h3>
          <ul className="issues">
            {doc.issues.map((issue, i) => (
              <li key={i} className={issue.severity}><b>{issue.field}</b>: {issue.message}</li>
            ))}
          </ul>
        </>
      )}

      <h3>History</h3>
      <ul className="events">
        {doc.events.map((e, i) => (
          <li key={i}><small>{new Date(e.created_at).toLocaleTimeString()}</small> {e.event}
            {e.detail && <code>{JSON.stringify(e.detail)}</code>}</li>
        ))}
      </ul>

      <button className="secondary" onClick={() => getDocumentText(id).then(setPages)}>Show extracted text</button>
      {pages && pages.map((p) => (
        <details key={p.page_no}>
          <summary>Page {p.page_no} {p.label ? `(${p.label})` : ''} · {p.method}</summary>
          <pre>{p.text}</pre>
        </details>
      ))}
    </div>
  )
}
