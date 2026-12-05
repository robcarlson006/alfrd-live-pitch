import { defineConfig, type ProxyOptions } from 'vite';
import react from '@vitejs/plugin-react';

const api: ProxyOptions = {
  target: 'http://localhost:8000',
  changeOrigin: true,
  configure(proxy) {
    proxy.prependListener('error', (error, _request, response) => {
      if (!('writeHead' in response) || response.headersSent) return;
      if (!['ECONNREFUSED', 'EHOSTUNREACH', 'ENETUNREACH'].includes((error as NodeJS.ErrnoException).code ?? '')) return;
      response.writeHead(503, { 'Content-Type': 'application/json', 'X-CloseOS-Offline': '1' });
      response.end(JSON.stringify({ detail: 'CloseOS API is unreachable' }));
    });
  },
};

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true, proxy: { '/api': api } },
  preview: { port: 5173, strictPort: true, proxy: { '/api': api } },
});
