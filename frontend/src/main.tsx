import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.tsx'
import './index.css'
import { initializeTheme } from '@/app/store/uiStore'

const disposeTheme = initializeTheme()
if (import.meta.hot) import.meta.hot.dispose(disposeTheme)

// Native required validation considers whitespace a non-empty value.
document.addEventListener('submit', (event) => {
  if (!(event.target instanceof HTMLFormElement)) return
  for (const field of event.target.elements) {
    if (!(field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement)) continue
    if (field instanceof HTMLInputElement && !['text', 'search', 'email', 'tel', 'url'].includes(field.type)) continue
    if (!field.required || !field.willValidate || field.value.trim()) continue
    event.preventDefault()
    event.stopPropagation()
    field.setCustomValidity('Please fill in this field.')
    field.reportValidity()
    field.setCustomValidity('')
    return
  }
}, true)

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)

// Auto-reload the page whenever the PWA Service Worker updates
if ('serviceWorker' in navigator) {
  let refreshing = false;
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (!refreshing) {
      refreshing = true;
      window.location.reload();
    }
  });
}
