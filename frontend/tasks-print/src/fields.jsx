import { useEffect, useRef } from 'react'
import { Search } from 'lucide-react'
const mathPattern = /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$[^$\n]+?\$)/g

function Formula({ source }) {
  const ref = useRef(null)
  useEffect(() => {
    let active = true
    const displayMode = source.startsWith('$$') || source.startsWith('\\[')
    const delimiter = source.length > 2 && (displayMode || source.startsWith('\\')) ? 2 : 1
    import('katex').then(({ default: katex }) => {
      if (active) katex.render(source.slice(delimiter, -delimiter), ref.current, {
        displayMode, throwOnError: false, trust: false, maxExpand: 100, maxSize: 10,
      })
    }).catch(() => {
      if (active) ref.current.textContent = source
    })
    return () => { active = false }
  }, [source])
  return <span key={source} ref={ref}>{source}</span>
}

export function MathText({ children }) {
  return <span className="math-text">{children.split(mathPattern).map((part, index) =>
    index % 2 ? <Formula key={index} source={part} /> : part,
  )}</span>
}

export function TaskSearch({ value, onChange }) {
  return <label className="search"><Search size={18} aria-hidden="true" />
    <span className="visually-hidden">Поиск задач</span>
    <input type="search" value={value} onChange={(event) => onChange(event.target.value)} placeholder="Поиск по условию или ответу" />
  </label>
}

export function Dialog({ children, label, onClose, busy }) {
  const dialog = useRef(null)
  useEffect(() => { dialog.current.showModal() }, [])
  return <dialog ref={dialog} aria-labelledby={label} onCancel={(event) => {
    event.preventDefault()
    if (!busy) onClose()
  }}>
    {children}
  </dialog>
}

export function Pages({ catalog }) {
  if (catalog.loading || (!catalog.previous && !catalog.next)) return null
  return <div className="panel-heading">
    <button type="button" className="secondary" disabled={!catalog.previous} onClick={catalog.previous || undefined}>Назад</button>
    <span>Страница {catalog.page}</span>
    <button type="button" className="secondary" disabled={!catalog.next} onClick={catalog.next || undefined}>Далее</button>
  </div>
}
