import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// W trybie deweloperskim żądania /api (REST i WebSocket) trafiają do serwera SIB na porcie 8000.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': { target: 'http://localhost:8000', ws: true } },
  },
})
