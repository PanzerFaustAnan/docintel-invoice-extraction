import { useState } from 'react'
import { uploadFiles } from '../api.js'

const ACCEPT = '.pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv'

export default function UploadPanel({ onUploaded }) {
  const [files, setFiles] = useState([])
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')

  async function submit(event) {
    event.preventDefault()
    if (!files.length) return
    setBusy(true)
    setMessage('')
    try {
      const result = await uploadFiles(files)
      const rejected = result.rejected.map((r) => `${r.filename} (${r.reason})`).join(', ')
      setMessage(`${result.accepted.length} uploaded` + (rejected ? `. Rejected: ${rejected}` : ''))
      setFiles([])
      event.target.reset()
      onUploaded()
    } catch (error) {
      setMessage(`Upload failed: ${error.message}`)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="card upload" onSubmit={submit}>
      <input type="file" multiple accept={ACCEPT} onChange={(e) => setFiles([...e.target.files])} />
      <button type="submit" disabled={busy || !files.length}>
        {busy ? 'Uploading…' : `Upload ${files.length || ''}`}
      </button>
      {message && <p className="muted">{message}</p>}
    </form>
  )
}
