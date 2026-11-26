// Prüft Ereigniswege mit dem tatsächlich gesperrten nativen Fensteradapter.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { dirname, join } from 'node:path';
import vm from 'node:vm';

const host = execFileSync('rustc', ['-vV'], { encoding: 'utf8' }).match(/^host: (.+)$/m)[1];
const metadata = JSON.parse(execFileSync('cargo', ['metadata', '--offline', '--locked', '--filter-platform', host, '--format-version', '1', '--manifest-path', 'src-tauri/Cargo.toml'], { maxBuffer: 8 * 1024 * 1024 }));
const adapter = metadata.packages.find((entry) => entry.name === 'tauri');
const script = readFileSync(join(dirname(adapter.manifest_path), 'src/window/scripts/drag.js'), 'utf8').replace('__TEMPLATE_os_name__', '"macos"');
const capability = JSON.parse(readFileSync('src-tauri/capabilities/default.json', 'utf8'));
assert.ok(capability.windows.includes('main'));
assert.ok(capability.permissions.includes('core:window:allow-start-dragging'), 'Die Fensterberechtigung zum Verschieben fehlt.');

class Element {
  constructor(tagName, attributes = {}) { this.tagName = tagName; this.attributes = attributes; }
  hasAttribute(name) { return name in this.attributes; }
  getAttribute(name) { return this.attributes[name] ?? null; }
}
const listeners = {};
const commands = [];
vm.runInNewContext(script, {
  HTMLElement: Element,
  document: { addEventListener: (name, handler) => { listeners[name] = handler; } },
  window: { __TAURI_INTERNALS__: { invoke: (command) => { commands.push(command); } } },
});
const source = readFileSync('src/App.svelte', 'utf8');
assert.match(source, /class="ml-kopf"\s+data-tauri-drag-region="deep"/);
const toolbar = new Element('HEADER', { 'data-tauri-drag-region': 'deep' });
const title = new Element('H1', { 'data-tauri-drag-region': '' });
const button = new Element('BUTTON');
function press(path, buttonNumber = 0) {
  commands.length = 0;
  listeners.mousedown({ button: buttonNumber, detail: 1, composedPath: () => path, preventDefault() {}, stopImmediatePropagation() {} });
  return [...commands];
}
assert.deepEqual(press([toolbar]), ['plugin:window|start_dragging']);
assert.deepEqual(press([title, toolbar]), ['plugin:window|start_dragging']);
assert.deepEqual(press([new Element('SPAN'), toolbar]), ['plugin:window|start_dragging']);
assert.deepEqual(press([new Element('I'), button, toolbar]), []);
assert.deepEqual(press([new Element('INPUT'), toolbar]), []);
assert.deepEqual(press([toolbar], 2), []);
console.log('Fensterverschieben geprüft: Berechtigung, freie Leiste, Titel, dekorative Elemente, Schaltflächen, Eingaben und rechte Maustaste.');
