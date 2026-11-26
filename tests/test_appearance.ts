import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizeAppearance, nextScale, resolveTheme, readAppearance, writeAppearance, appearanceAction} from '../src/lib/appearance.ts';

test('Beschädigte oder ungültige Darstellung verhindert den Start nicht', () => {
  assert.deepEqual(readAppearance({getItem: () => '{kaputt'}), {mode:'system',scale:100});
  assert.deepEqual(normalizeAppearance({mode:'fremd',scale:NaN}), {mode:'system',scale:100});
  assert.equal(normalizeAppearance({scale:1000}).scale,200);
  assert.equal(normalizeAppearance({scale:-1}).scale,80);
});
test('Gespeicherte Auswahl übersteht einen Neustart', () => {
  let data='';
  const storage={setItem: (_key: string, value: string) => { data=value; }, getItem: () => data};
  assert.equal(writeAppearance({mode:'dark',scale:150},storage),true);
  assert.deepEqual(readAppearance(storage),{mode:'dark',scale:150});
});
test('Gesperrter Speicher lässt die Sitzung bedienbar', () => {
  assert.equal(writeAppearance({mode:'light',scale:125},{setItem: () => {throw new Error('gesperrt');}}),false);
  assert.deepEqual(readAppearance({getItem: () => {throw new Error('gesperrt');}}),{mode:'system',scale:100});
});
test('Schriftgrenzen und Zwischengrößen bleiben erreichbar', () => {
  assert.equal(nextScale(80,-1),80); assert.equal(nextScale(200,1),200);
  assert.equal(nextScale(112,1),125); assert.equal(nextScale(120,-1),112);
});
test('Fester Modus übersteuert das System, System folgt Änderungen', () => {
  assert.equal(resolveTheme('light',true),'light'); assert.equal(resolveTheme('dark',false),'dark');
  assert.equal(resolveTheme('system',true),'dark'); assert.equal(resolveTheme('system',false),'light');
});
test('Menü und Fußleiste verwenden dieselbe Zustandslogik', () => {
  const start={mode:'dark' as const,scale:125};
  assert.deepEqual(appearanceAction(start,'font-increase'),{mode:'dark',scale:140});
  assert.deepEqual(appearanceAction(start,'font-decrease'),{mode:'dark',scale:112});
  assert.deepEqual(appearanceAction(start,'font-reset'),{mode:'dark',scale:100});
  assert.deepEqual(appearanceAction(start,'theme-system'),{mode:'system',scale:125});
  assert.equal(appearanceAction(start,'library'),start);
});
