import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import '@fontsource-variable/onest'
import 'katex/dist/katex.min.css'
import { App } from './App.jsx'
import './styles.css'

createRoot(document.getElementById('root')).render(
  <BrowserRouter basename={import.meta.env.BASE_URL}><App /></BrowserRouter>,
)
