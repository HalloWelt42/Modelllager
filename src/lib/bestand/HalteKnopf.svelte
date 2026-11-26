<script lang="ts">
  // Riskante Aktionen lösen erst nach langem Drücken aus: der Balken im Knopf füllt sich, erst wenn er voll ist,
  // läuft die Aktion. Ein kurzer Klick erklärt nur. Maus, Finger, Leertaste und Eingabetaste wirken gleich.
  import { zustand } from './zustand.svelte.ts';

  let {
    text,
    zeichen,
    ausloesen,
    gesperrt = false,
    art = 'warnung',
    ms = 1200,
  }: {
    text: string;
    zeichen: string;
    ausloesen: () => void;
    gesperrt?: boolean;
    art?: 'warnung' | 'primaer';
    ms?: number;
  } = $props();

  let haelt = $state(false);
  let uhr = 0;
  let eben = false;

  function start() {
    if (gesperrt) return;
    ende();
    haelt = true;
    uhr = window.setTimeout(() => {
      haelt = false;
      eben = true;
      window.setTimeout(() => (eben = false), 400);
      ausloesen();
    }, ms);
  }
  function ende() {
    clearTimeout(uhr);
    haelt = false;
  }
  function klick() {
    if (!gesperrt && !eben)
      zustand.melden(
        'fa-hand-pointer',
        'Gedrückt halten, bis der Balken voll ist.',
      );
  }
  function taste(ev: KeyboardEvent) {
    if (ev.key !== ' ' && ev.key !== 'Enter') return;
    ev.preventDefault();
    if (!ev.repeat) start();
  }
</script>

<button
  class="ml-knopf {art} ml-halten"
  class:haelt
  style="--halten-ms:{ms}ms"
  disabled={gesperrt}
  data-titel="<b>Gedrückt halten</b><br>Erst wenn der Balken voll ist, startet die Aktion. So löst ein versehentlicher Klick nichts aus."
  onpointerdown={(ev) => ev.button === 0 && start()}
  onpointerup={ende}
  onpointerleave={ende}
  onpointercancel={ende}
  onkeydown={taste}
  onkeyup={ende}
  onclick={klick}
  ><span class="fuellung"></span><span class="inhalt"
    ><i class="fa-solid {zeichen}"></i>{text}</span
  ></button
>
