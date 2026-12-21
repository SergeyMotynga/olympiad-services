import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'

export function useCatalog(enabled = true) {
  const [catalog, setCatalog] = useState({ tasks: [], loading: enabled })
  const [revision, setRevision] = useState(0)
  const [search, setQuery] = useState('')
  const [cursors, setCursors] = useState([])
  const after = cursors.at(-1)
  const reload = useCallback(() => setRevision((value) => value + 1), [])

  function setSearch(value) {
    setCursors([])
    setQuery(value)
  }

  useEffect(() => {
    if (!enabled) return
    const request = new AbortController()
    setCatalog({ tasks: [], loading: true })
    const timer = setTimeout(() => {
      api.tasks(request.signal, search.trim(), after).then(
        (tasks) => { if (!request.signal.aborted) setCatalog({ tasks: tasks.slice(0, 50), hasNext: tasks.length > 50 }) },
        (error) => { if (!request.signal.aborted) setCatalog({ tasks: [], error }) },
      )
    }, search ? 180 : 0)
    return () => {
      clearTimeout(timer)
      request.abort()
    }
  }, [enabled, revision, search, after])

  return {
    ...catalog, reload, search, setSearch,
    page: cursors.length + 1,
    previous: after && (() => setCursors(cursors.slice(0, -1))),
    next: catalog.hasNext && (() => setCursors([...cursors, catalog.tasks.at(-1).id])),
  }
}
