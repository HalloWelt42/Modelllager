<script lang="ts">
  // Wissensbibliothek pflegen (KI-49): Anbieter einstufen (schreibt wissen.toml), Grundmodelle mit Original ansehen.
  import type { Bestand } from './typen.ts';
  import { farbe, FACH, groesse, STUFEN, WAEHLBAR } from './sicht.ts';
  import { zustand } from './zustand.svelte.ts';

  let {
    bestand,
    reiter = $bindable('anbieter'),
    markiert = '',
    zu,
  }: {
    bestand: Bestand;
    reiter?: 'anbieter' | 'grundmodelle';
    markiert?: string; // Anbieter, von dessen Karte der Klick kam: hervorgehoben und ins Bild gerollt
    zu: () => void;
  } = $props();

  $effect(() => {
    if (!markiert || reiter !== 'anbieter') return;
    document
      .querySelector(
        `.ml-anbieter-zeile[data-anbieter="${CSS.escape(markiert)}"]`,
      )
      ?.scrollIntoView({ block: 'center' });
  });

  type Anbieter = {
    name: string;
    anzahl: number;
    bytes: number;
    stufe: keyof typeof STUFEN;
    eingestuft: boolean;
  };
  const anbieter = $derived.by(() => {
    const m = new Map<string, Anbieter>();
    for (const k of bestand.karten) {
      if (!k.anbieter) continue;
      const a = m.get(k.anbieter) ?? {
        name: k.anbieter,
        anzahl: 0,
        bytes: 0,
        stufe: k.stufe,
        eingestuft: k.eingestuft,
      };
      a.anzahl++;
      a.bytes += k.bytes;
      m.set(k.anbieter, a);
    }
    return [...m.values()].sort((a, b) => b.bytes - a.bytes);
  });
  const abschnitte = $derived([
    {
      titel: 'Noch nicht eingestuft',
      zeichen: 'fa-circle-dot',
      hinweis: 'gelten als unbekannte Dritte',
      liste: anbieter.filter((a) => !a.eingestuft),
    },
    ...WAEHLBAR.map((s) => ({
      titel: STUFEN[s].lang,
      zeichen: STUFEN[s].zeichen,
      hinweis: '',
      liste: anbieter.filter((a) => a.eingestuft && a.stufe === s),
    })),
  ]);
  const eigene = $derived(anbieter.filter((a) => a.stufe === 'eigen'));
  const grundmodelle = $derived(
    [...bestand.grundmodelle].sort(
      (a, b) => b.ids.length - a.ids.length || b.bytes - a.bytes,
    ),
  );
</script>

<h2 class="ml-herkunft-kopf">
  <i class="fa-solid fa-book-bookmark"></i>Herkunft
</h2>
<div class="ml-segment" aria-label="Ansicht">
  <button
    class:aktiv={reiter === 'anbieter'}
    onclick={() => (reiter = 'anbieter')}
    ><i class="fa-solid fa-users"></i>Anbieter</button
  >
  <button
    class:aktiv={reiter === 'grundmodelle'}
    onclick={() => (reiter = 'grundmodelle')}
    ><i class="fa-solid fa-code-branch"></i>Grundmodelle</button
  >
</div>

<div class="ml-herkunft-liste">
  {#if reiter === 'anbieter'}
    {#each abschnitte as a (a.titel)}
      {#if a.liste.length}
        <div class="ml-abschnitt">
          <h3>
            <i class="fa-solid {a.zeichen}"></i>{a.titel}<span
              class="ml-chip ml-zahl">{a.liste.length}</span
            >{#if a.hinweis}<span class="klein">{a.hinweis}</span>{/if}
          </h3>
          {#each a.liste as x (x.name)}
            <div
              class="ml-anbieter-zeile"
              class:markiert={x.name === markiert}
              data-anbieter={x.name}
            >
              <span class="ml-herkunft gross {x.stufe}" aria-hidden="true"
                ><i class="fa-solid {STUFEN[x.stufe].zeichen}"></i></span
              >
              <span
                ><div class="titel">{x.name}</div>
                <div class="klein ml-zahl">
                  {x.anzahl}
                  {x.anzahl === 1 ? 'Modell' : 'Modelle'} · {groesse(x.bytes)}
                </div></span
              >
              <div class="ml-segment" aria-label="Stufe für {x.name}">
                {#each WAEHLBAR as s (s)}
                  <button
                    class:aktiv={x.eingestuft && x.stufe === s}
                    onclick={() => zustand.einstufen(x.name, s)}
                    ><i class="fa-solid {STUFEN[s].zeichen}"></i>{STUFEN[s]
                      .name}</button
                  >
                {/each}
              </div>
            </div>
          {/each}
        </div>
      {/if}
    {/each}
    {#if eigene.length}
      <div class="ml-abschnitt">
        <h3>
          <i class="fa-solid fa-hammer"></i>Eigene Umwandlungen<span
            class="ml-chip ml-zahl">{eigene.length}</span
          >
        </h3>
        <div class="ml-chips">
          {#each eigene as x (x.name)}<span class="ml-chip"
              ><span class="ml-herkunft klein eigen" aria-hidden="true"
                ><i class="fa-solid fa-hammer"></i></span
              >{x.name} · {x.anzahl}</span
            >{/each}
        </div>
      </div>
    {/if}
  {:else}
    <div class="ml-abschnitt">
      {#each grundmodelle as g (g.schluessel)}
        <div class="ml-grund-zeile" style="--fa:{farbe(g.f)}">
          <span class="symbol"
            ><i class="fa-solid {FACH[g.f]?.zeichen ?? 'fa-cube'}"></i></span
          >
          <span
            ><div class="titel">{g.name}</div>
            <div class="klein">
              {g.original || (g.bekannt ? g.hersteller : 'automatisch erkannt')}
            </div></span
          >
          <span class="ml-chips"
            >{#if g.originalFehlt}<span class="ml-chip hinweis"
                >Original fehlt</span
              >{:else if g.originalDa}<span class="ml-chip da">Original da</span
              >{/if}<span class="ml-chip ml-zahl">{g.ids.length} Fassungen</span
            ></span
          >
        </div>
      {/each}
    </div>
  {/if}
</div>

<div class="knoepfe">
  <button class="ml-knopf" onclick={zu}>Schließen</button>
</div>
