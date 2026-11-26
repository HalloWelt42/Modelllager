import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';

export default defineConfig({
  plugins: [svelte()],
  clearScreen: false,
  server: {
    port: 1437,
    strictPort: true,
    watch: { ignored: ['**/src-tauri/**', '**/worker/**'] },
  },
  envPrefix: ['VITE_', 'TAURI_ENV_'],
});
