import { useCallback, useEffect, useState } from 'react'
import { api } from './api.js'

export function useCatalog(enabled = true) {
  const [catalog, setCatalog] = useState({ tasks: [], loading: enabled })
  const [revision, setRevision] = useState(0)
  const reload = useCallback(() => setRevision((value) => value + 1), [])

  useEffect(() => {
    if (!enabled) return
    const request = new AbortController()
    setCatalog((current) => ({ ...current, loading: true, error: undefined }))
    api.tasks(request.signal).then(
      (tasks) => { if (!request.signal.aborted) setCatalog({ tasks }) },
      (error) => { if (!request.signal.aborted) setCatalog({ tasks: [], error }) },
    )
    return () => request.abort()
  }, [enabled, revision])

  function save(task) {
    setCatalog((current) => ({
      tasks: current.tasks.some(({ id }) => id === task.id)
        ? current.tasks.map((item) => item.id === task.id ? task : item)
        : [task, ...current.tasks],
    }))
  }

  function remove(taskId) {
    setCatalog((current) => ({ tasks: current.tasks.filter(({ id }) => id !== taskId) }))
  }

  return { ...catalog, reload, save, remove }
}

export function matchingTasks(tasks, search) {
  const query = search.trim().toLocaleLowerCase('ru')
  return tasks.filter(({ statement, answer }) => [statement, answer].some((text) => text.toLocaleLowerCase('ru').includes(query)))
}
