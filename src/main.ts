import { mount } from 'svelte';
import '@fontsource/barlow/400.css';
import '@fontsource/barlow/500.css';
import '@fontsource/barlow/600.css';
import '@fontsource/barlow/700.css';
import '@fortawesome/fontawesome-free/css/all.min.css';
import './bestand.css';
import App from './App.svelte';
import { readAppearance, applyAppearance } from './lib/appearance';

// ?schrift=200 in der Adresse nur für diese Ansicht (Ansichtsprüfung), ohne zu speichern
const schrift = Number(new URLSearchParams(location.search).get('schrift'));
const darstellung = readAppearance();
applyAppearance(
  schrift
    ? { ...darstellung, scale: Math.min(200, Math.max(80, schrift)) }
    : darstellung,
);

mount(App, { target: document.getElementById('app')! });
