import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    strictPort: true,
    host: true,
    // Vite checks the Host header against this list for dev-server security;
    // ngrok's free domains are random per session, so allow the whole suffix
    // instead of hardcoding one tunnel URL.
    allowedHosts: ['.ngrok-free.app', '.ngrok-free.dev', '.ngrok.app'],
  },
});
