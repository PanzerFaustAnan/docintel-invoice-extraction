import { useState } from 'react'
import { search } from '../api.js'

export default function SearchPanel({ onOpen }) {
  const [q, setQ] = useState('')
  const [mode, setMode] = useState('keyword')
  const [hits, setHits] = useState(null)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    try {
      setError('')
      setHits(await search(q, mode))
    } catch (e) {
      setError(e.message)
    }
  }

  return (
    <div className="card">
      <form className="filters" onSubmit={submit}>
        <input className="grow" placeholder={mode === 'keyword' ? 'e.g. toner invoice 2041' : 'e.g. medical gloves bought last month'}
               value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="keyword">Keyword</option>
          <option value="semantic">Semantic (meaning)</option>
        </select>
        <button type="submit" disabled={q.length < 2}>Search</button>
      </form>
      {error && <p className="error">{error}</p>}
      {hits && !hits.length && <p className="muted">No results.</p>}
      {hits && hits.map((h, i) => (
        <div key={i} className="hit" onClick={() => onOpen(h.document_id)}>
          <b>{h.filename}</b> · page {h.page_no} · score {h.score}
          {/* keyword snippets mark matches with <b>; the text comes from our own database */}
          <p dangerouslySetInnerHTML={{ __html: h.snippet.replace(/</g, '&lt;').replace(/&lt;(\/?)b>/g, '<$1b>') }} />
        </div>
      ))}
    </div>
  )
}
