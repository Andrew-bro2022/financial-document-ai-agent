import { ServerResponse } from 'node:http';
import { defineConfig } from 'vite';

export default defineConfig({
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
        configure(proxy) {
          proxy.on('error', (_error, _request, response) => {
            if (response instanceof ServerResponse && !response.headersSent && !response.writableEnded) {
              response.writeHead(502).end();
            }
          });
        },
      },
    },
  },
});
