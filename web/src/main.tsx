import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { startMobileTables } from './mobile'
import { applyTheme } from './theme'
import './styles.css'

applyTheme()
startMobileTables()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
