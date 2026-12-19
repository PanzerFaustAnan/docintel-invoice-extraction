import { useEffect, useState } from 'react'
import { listDocuments } from '../api.js'

export function StatusBadge({ doc }) {
  if (doc.status === 'processing' || doc.status === 'queued') {
    return (
      <span className="progress" title={doc.stage || doc.status}>
        <span style={{ width: `${doc.progress}%` }} />
        <small>{doc.stage || doc.status} {doc.progress}%</small>
      </span>
    )
  }
  return <span className={`badge ${doc.status}`}>{doc.status}</span>
}

export default function DocumentList({ refreshKey, selectedId, onSelect }) {
  const [docs, setDocs] = useState([])
  const [filters, setFilters] = useState({ status: '', needs_review: '', supplier: '', q: '' })
  const [error, setError] = useState('')

  useEffect(() => {
    let timer
    let stopped = false
    async function load() {
      try {
        const result = await listDocuments(filters)
        if (stopped) return
        setDocs(result)
        setError('')
        // keep polling while something is still being processed
        if (result.some((d) => d.status === 'queued' || d.status === 'processing')) {
          timer = setTimeout(load, 2000)
        }
      } catch (e) {
        if (!stopped) setError(e.message)
      }
    }
    load()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [filters, refreshKey])

  const set = (key) => (e) => setFilters({ ...filters, [key]: e.target.value })

  return (
    <div className="card">
      <div className="filters">
        <select value={filters.status} onChange={set('status')}>
          <option value="">All statuses</option>
          <option value="queued">Queued</option>
          <option value="processing">Processing</option>
          <option value="done">Done</option>
          <option value="failed">Failed</option>
        </select>
        <select value={filters.needs_review} onChange={set('needs_review')}>
          <option value="">Any review state</option>
          <option value="true">Needs review</option>
          <option value="false">No review needed</option>
        </select>
        <input placeholder="Supplier" value={filters.supplier} onChange={set('supplier')} />
        <input placeholder="Keywords in text" value={filters.q} onChange={set('q')} />
      </div>
      {error && <p className="error">{error}</p>}
      <table>
        <thead>
          <tr><th>File</th><th>Status</th><th>Supplier</th><th>Invoice</th><th>Total</th><th>Review</th></tr>
        </thead>
        <tbody>
          {docs.map((d) => (
            <tr key={d.id} className={d.id === selectedId ? 'selected' : ''} onClick={() => onSelect(d.id)}>
              <td>{d.filename}</td>
              <td><StatusBadge doc={d} /></td>
              <td>{d.supplier_name || '—'}</td>
              <td>{d.invoice_number || '—'}</td>
              <td>{d.total != null ? `${d.total.toFixed(2)} ${d.currency || ''}` : '—'}</td>
              <td>{d.needs_review ? '⚠️' : d.status === 'done' ? '✓' : ''}</td>
            </tr>
          ))}
          {!docs.length && <tr><td colSpan="6" className="muted">No documents yet.</td></tr>}
        </tbody>
      </table>
    </div>
  )
}
