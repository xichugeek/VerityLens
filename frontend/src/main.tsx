import { createRoot } from 'react-dom/client'
import { StrictMode } from 'react'
import App from './App'
import './style.css'
import './layout.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
