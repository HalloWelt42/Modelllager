// Isolierte Gestaltungsprüfung mit künstlichem Bestand, ohne native Funktionen.
import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
export default defineConfig({
  root,
  plugins: [{ name:'pruefbestand', enforce:'pre', resolveId(source, importer) {
    if (!importer || source.includes('?')) return;
    if (resolve(dirname(importer),source).replace(/\.ts$/,'') === resolve(root,'src/lib/api')) return resolve(root,'tools/ui_preview_api.ts');
  } }, svelte()],
  server:{host:'127.0.0.1',port:1438,strictPort:true},
});
