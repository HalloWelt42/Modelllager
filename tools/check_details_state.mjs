// Prüft Klappbereiche (<details>) auf zwei Fehlerarten (KI-46).
//
// 1. Einseitiges `open={wert}`: Svelte 5 übersetzt es in `details.open = wert` innerhalb des gemeinsamen Effekts
//    aller dynamischen Angaben des Elements. Ändert sich irgendeine davon (Name, Anzahl, neu geladene Daten),
//    schreibt der Effekt `open` erneut und macht das Auf- oder Zuklappen des Nutzers rückgängig. Erlaubt sind ein
//    festes `open` ohne Wert und `bind:open` mit einem Zustand im Programm (src/lib/disclosure.ts).
// 2. Klappbereich in einer Liste ohne Schlüssel: `{#each liste as eintrag}` verwendet Elemente nach Position
//    wieder. Ändert sich die Liste, bleibt ein aufgeklappter Bereich an seiner Stelle stehen und gehört dann zu
//    einem anderen Eintrag. Jede umschließende Liste braucht einen Schlüssel: `{#each liste as eintrag (id)}`.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

function* svelteFiles(folder) {
  for (const name of readdirSync(folder)) {
    const path = join(folder, name);
    if (statSync(path).isDirectory()) yield* svelteFiles(path);
    else if (name.endsWith('.svelte')) yield path;
  }
}

/** Öffnende `{#each}`-Köpfe, die an der Stelle `end` noch nicht mit `{/each}` geschlossen sind. */
function openEachBlocks(source, end) {
  const stack = [];
  for (const match of source
    .slice(0, end)
    .matchAll(/\{#each\b[^}]*\}|\{\/each\}/g))
    if (match[0] === '{/each}') stack.pop();
    else stack.push(match[0]);
  return stack;
}

const isKeyed = (head) => /\)\s*\}$/.test(head.replace(/\s+/g, ' '));

const oneWay = [];
const unkeyed = [];
for (const path of svelteFiles('src')) {
  const source = readFileSync(path, 'utf8');
  for (const tag of source.matchAll(/<details\b[^>]*>/g)) {
    const place = `${relative('.', path)}:${source.slice(0, tag.index).split('\n').length}`;
    if (/(^|[^:\w])open\s*=\s*\{/.test(tag[0])) oneWay.push(place);
    for (const head of openEachBlocks(source, tag.index))
      if (!isKeyed(head))
        unkeyed.push(`${place} in ${head.replace(/\s+/g, ' ')}`);
  }
}
if (oneWay.length)
  console.error(
    'Einseitiges open={...} an <details> überschreibt das Klappen des Nutzers. Stattdessen bind:open mit ' +
      'einem Zustand im Programm verwenden (src/lib/disclosure.ts):\n  ' +
      oneWay.join('\n  '),
  );
if (unkeyed.length)
  console.error(
    'Klappbereich in einer Liste ohne Schlüssel; der Klappzustand wandert beim Ändern der Liste zu einem ' +
      'anderen Eintrag. Schlüssel ergänzen, etwa {#each liste as eintrag (eintrag.id)}:\n  ' +
      unkeyed.join('\n  '),
  );
if (oneWay.length || unkeyed.length) process.exit(1);
console.log(
  'Klappbereiche geprüft: kein einseitiges open={...}, jede umschließende Liste mit Schlüssel.',
);
