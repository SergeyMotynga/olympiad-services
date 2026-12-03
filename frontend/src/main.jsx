import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router'
import '@fontsource-variable/onest'
import { App } from './App.jsx'
import './styles.css'

createRoot(document.getElementById('root')).render(<BrowserRouter><App /></BrowserRouter>)
