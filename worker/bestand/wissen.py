"""Wissensbibliothek (KI-49): Herkunft der Anbieter und bekannte Grundmodelle, in wissen.toml im Datenordner.

Eine Wahrheit: die Datei. Fehlt sie, legt die App sie mit der Vorgabe an. Stuft der Nutzer in der App einen Anbieter
ein, schreibt die App die Datei neu (Kopfkommentar bleibt, eigene Kommentare darunter nicht).

Stufen der Herkunft: hersteller (Original), umwandler (bekannte Umwandler), dritte (unbekannte Dritte), eigen (eigene
Umwandlungen). Wer fehlt, gilt als unbekannter Dritter und ist "noch nicht eingestuft".
"""
import os
import tempfile
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path

STUFEN = ('hersteller', 'umwandler', 'dritte', 'eigen')
WAEHLBAR = ('hersteller', 'umwandler', 'dritte')

KOPF = '''# Wissensbibliothek des Modelllagers: Herkunft der Anbieter und bekannte Grundmodelle.
# Die App schreibt diese Datei neu, wenn du in der Ansicht Herkunft einen Anbieter einstufst.
#
# [herkunft]        Anbieter je Stufe: hersteller (Original), umwandler (bekannt), dritte (unbekannt), eigen (eigene
#                   Umwandlungen). Wer fehlt, gilt als unbekannter Dritter.
# [grundmodelle.X]  X ist der Vergleichsschlüssel (Name ohne Format und Stufe). name, hersteller, original (Hersteller/
#                   Repository) und auch (weitere Schlüssel, die zum selben Grundmodell gehören).
# ableitungen       Modelle mit eigenem Training (etwa Lightning): gleiches Grundmodell, aber kein Ersatz.
# selbst_erzeugbar  Formate, die das eigene Werkzeug aus dem Original erzeugen kann (mlx-lm, mflux, llama.cpp).
'''

VORGABE = KOPF + '''
ableitungen = ["bild/lightx2v--Qwen-Image-Edit-2511-Lightning"]
selbst_erzeugbar = ["MLX", "GGUF"]

[herkunft]
hersteller = ["ACE-Step", "BAAI", "OpenMOSS-Team", "Qwen", "alibaba-pai", "black-forest-labs", "deepseek-ai", "google",
  "jinaai", "meta-llama", "microsoft", "mistralai", "moonshotai", "openai", "pyannote", "speechbrain"]
umwandler = ["MaziyarPanahi", "TheBloke", "bartowski", "diffusers", "ggerganov", "gpustack", "hugging-quants",
  "lightx2v", "lmstudio-community", "mlx-community", "mradermacher", "prince-canuma", "unsloth"]
dritte = ["EnlistedGhost", "Kutches", "Phraios", "Pradhumn115", "Thireus", "Triangle104", "bobchenyx", "devin-lai",
  "dgrauet", "gafiatulin", "h31337", "reedmayhew", "slopshop", "tomassmolikdev", "vegeta03"]
eigen = ["comfyui", "coreml", "mflux"]

[grundmodelle.flux3imageklein]
name = "FLUX.3 image klein"
hersteller = "black-forest-labs"
original = "black-forest-labs/flux-3-image-klein"

[grundmodelle.kimik2]
name = "Kimi K2 Instruct"
hersteller = "moonshotai"
original = "moonshotai/Kimi-K2-Instruct"

[grundmodelle.qwen3235ba22b]
name = "Qwen3 235B A22B Instruct 2507"
hersteller = "Qwen"
original = "Qwen/Qwen3-235B-A22B-Instruct-2507"
auch = ["qwen3235ba22bthireusspecialsplit"]

[grundmodelle.qwenimageedit]
name = "Qwen Image Edit 2511"
hersteller = "Qwen"
original = "Qwen/Qwen-Image-Edit-2511"

[grundmodelle.mossimage]
name = "MOSS Image SFT"
hersteller = "OpenMOSS-Team"
original = "OpenMOSS-Team/MOSS-Image-SFT"

[grundmodelle.whisperpt]
name = "Whisper (PyTorch)"
hersteller = "openai"
original = "openai/whisper"
auch = ["whisperptsammlung"]

[grundmodelle.bgem3]
name = "BGE M3"
hersteller = "BAAI"
original = "BAAI/bge-m3"

[grundmodelle."qwen3tts12hz1.7b"]
name = "Qwen3 TTS 1.7B Base"
hersteller = "Qwen"
original = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"

[grundmodelle."qwen3tts12hz0.6b"]
name = "Qwen3 TTS 0.6B Base"
hersteller = "Qwen"
original = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
'''


@dataclass(frozen=True)
class Grundmodell:
    schluessel: str
    name: str = ''
    hersteller: str = ''
    original: str = ''
    auch: tuple[str, ...] = ()


@dataclass(frozen=True)
class Wissen:
    herkunft: dict = field(default_factory=dict)        # Anbieter -> Stufe
    grundmodelle: dict = field(default_factory=dict)    # Schlüssel -> Grundmodell
    ableitungen: tuple[str, ...] = ()
    selbst_erzeugbar: tuple[str, ...] = ('MLX', 'GGUF')
    datei: Path | None = None

    def stufe(self, anbieter):
        return self.herkunft.get(anbieter, 'dritte')

    def eingestuft(self, anbieter):
        return anbieter in self.herkunft

    def schluessel(self, familie):
        """Vergleichsschlüssel eines Grundmodells; "auch" führt abweichende Schreibweisen zusammen."""
        for g in self.grundmodelle.values():
            if familie in g.auch:
                return g.schluessel
        return familie


def lesen(ordner):
    datei = Path(ordner) / 'wissen.toml'
    if not datei.exists():
        datei.write_text(VORGABE, encoding='utf-8')
    return aus_text(datei.read_text(encoding='utf-8'), datei)


def aus_text(text, datei=None):
    try:
        d = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f'Die Wissensbibliothek wissen.toml ist nicht lesbar: {e}') from None
    herkunft = {}
    for stufe in STUFEN:
        for anbieter in d.get('herkunft', {}).get(stufe, []):
            herkunft[str(anbieter)] = stufe
    grundmodelle = {}
    for s, g in d.get('grundmodelle', {}).items():
        grundmodelle[s] = Grundmodell(s, g.get('name', ''), g.get('hersteller', ''), g.get('original', ''),
                                      tuple(g.get('auch', [])))
    return Wissen(herkunft, grundmodelle, tuple(d.get('ableitungen', [])),
                  tuple(d.get('selbst_erzeugbar', ['MLX', 'GGUF'])), datei)


def _liste(werte, einzug):
    """TOML-Liste aus Zeichenketten, umbrochen bei etwa 110 Zeichen."""
    teile = [_text(w) for w in werte]
    zeilen, zeile = [], '['
    for i, t in enumerate(teile):
        stueck = t + (', ' if i < len(teile) - 1 else '')
        if len(zeile) + len(stueck) > 110 and zeile != '[':
            zeilen.append(zeile.rstrip())
            zeile = einzug
        zeile += stueck
    return '\n'.join(zeilen + [zeile + ']'])


def _text(w):
    return '"' + str(w).replace('\\', '\\\\').replace('"', '\\"') + '"'


def _schluessel(s):
    return s if s.replace('-', '').replace('_', '').isalnum() else _text(s)


def als_text(w):
    z = [KOPF, f'ableitungen = {_liste(w.ableitungen, "  ")}', f'selbst_erzeugbar = {_liste(w.selbst_erzeugbar, "  ")}',
         '', '[herkunft]']
    for stufe in STUFEN:
        namen = sorted((a for a, s in w.herkunft.items() if s == stufe), key=str.lower)
        z.append(f'{stufe} = {_liste(namen, "  ")}')
    for g in w.grundmodelle.values():
        z += ['', f'[grundmodelle.{_schluessel(g.schluessel)}]']
        z += [f'{k} = {_text(v)}' for k, v in (('name', g.name), ('hersteller', g.hersteller), ('original', g.original)) if v]
        if g.auch:
            z.append(f'auch = {_liste(g.auch, "  ")}')
    return '\n'.join(z) + '\n'


def einstufen(w, anbieter, stufe):
    """Anbieter einstufen und die Datei schreiben (über eine Zwischendatei, nie halb geschrieben)."""
    if stufe not in WAEHLBAR:
        raise ValueError('Unbekannte Stufe der Herkunft.')
    if not anbieter or len(anbieter) > 120:
        raise ValueError('Unzulässiger Anbieter.')
    neu = replace(w, herkunft={**w.herkunft, anbieter: stufe})
    if w.datei:
        fd, zwischen = tempfile.mkstemp(dir=w.datei.parent, prefix='.wissen-', suffix='.toml')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(als_text(neu))
        os.replace(zwischen, w.datei)
    return neu
