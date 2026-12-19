import { useState } from 'react'
import DocumentDetail from './components/DocumentDetail.jsx'
import DocumentList from './components/DocumentList.jsx'
import SearchPanel from './components/SearchPanel.jsx'
import UploadPanel from './components/UploadPanel.jsx'

export default function App() {
  const [tab, setTab] = useState('documents')
  const [selectedId, setSelectedId] = useState(null)
  const [refreshKey, setRefreshKey] = useState(0) // bump to reload the list

  const open = (id) => {
    setSelectedId(id)
    setTab('documents')
  }

  return (
    <div className="app">
      <header>
        <h1>Document Intelligence</h1>
        <nav>
          <button className={tab === 'documents' ? 'active' : ''} onClick={() => setTab('documents')}>Documents</button>
          <button className={tab === 'search' ? 'active' : ''} onClick={() => setTab('search')}>Search</button>
        </nav>
      </header>

      {tab === 'documents' ? (
        <main className="columns">
          <section>
            <UploadPanel onUploaded={() => setRefreshKey((k) => k + 1)} />
            <DocumentList refreshKey={refreshKey} selectedId={selectedId} onSelect={setSelectedId} />
          </section>
          <section>
            {selectedId ? (
              <DocumentDetail id={selectedId} onChanged={() => setRefreshKey((k) => k + 1)} />
            ) : (
              <p className="muted">Select a document to see its extracted data.</p>
            )}
          </section>
        </main>
      ) : (
        <main>
          <SearchPanel onOpen={open} />
        </main>
      )}
    </div>
  )
}
