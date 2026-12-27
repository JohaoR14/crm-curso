import React from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './app/App';
import { ConfirmDialog } from './components/ConfirmDialog';
import './styles/fonts.css';
import './styles/tokens.css';
import './styles/components.css';

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
    <ConfirmDialog />
  </React.StrictMode>,
);
