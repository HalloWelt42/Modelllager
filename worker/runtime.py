"""Lauffähigkeit auf dem Mac nach Architektur und Format einschätzen, aus Metadaten, ohne Lauftest (HELF-231).

Die unterstützten Modelltypen und Architekturen stammen aus runtime_rules.json, die tools/runtime_rules.py
aus installierten Laufzeiten erzeugt. Speicherbedarf spielt hier keine Rolle; den bewertet der Katalog getrennt.
"""
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

ORDER = {'direct': 0, 'convertible': 1, 'port': 2, 'unknown': 3}
#: Quantisierungen, deren Gewichte die Mac-Umwandler nicht lesen; sie brauchen die unquantisierte Ausgangsfassung.
GPU_ONLY_QUANT = {'gptq', 'awq', 'bitsandbytes', 'exl2', 'hqq', 'aqlm', 'marlin', 'eetq'}


def rules_path():
    # Im gebündelten Prozess liegen Datendateien im Entpackordner, im Quelltext neben diesem Modul.
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'runtime_rules.json'


@lru_cache(maxsize=1)
def load_rules():
    try:
        return json.loads(rules_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'stand': '', 'runtimes': []}


def weight_format(tags, library):
    tags = {str(tag).lower() for tag in tags or []}
    if 'gguf' in tags: return 'gguf'
    if 'mlx' in tags or library == 'mlx': return 'mlx'
    # Originalgewichte (safetensors oder PyTorch) gehen einer zusätzlich angebotenen ONNX-Fassung vor.
    if tags & {'safetensors', 'pytorch', 'diffusers'} or library in ('transformers', 'diffusers', 'sentence-transformers', 'timm'):
        return 'safetensors'
    if 'onnx' in tags: return 'onnx'
    return ''


def quantization(config, dtypes):
    """Art der Quantisierung der veröffentlichten Gewichte: '', 'fp8' oder eine nur für Grafikkarten lesbare Methode."""
    quant = config.get('quantization_config') if isinstance(config.get('quantization_config'), dict) else {}
    method = str(quant.get('quant_method') or '').lower()
    if any(str(name).upper().startswith('F8') for name in dtypes or {}) or method in ('fp8', 'fbgemm_fp8') or \
            (method == 'compressed-tensors' and 'float' in json.dumps(quant).lower()):
        return 'fp8'
    return method if method in GPU_ONLY_QUANT or method == 'compressed-tensors' else ''


def type_from_name(repo, rules):
    """Mac-Pakete ohne Modelltyp (etwa Spracherkennung) über einen Namensteil einem Laufzeitmodul zuordnen."""
    tokens = {token for token in re.split(r'[-_./]', repo.lower()) if len(token) >= 4}
    for runtime in rules.get('runtimes', []):
        if runtime['kind'] == 'mlx':
            found = tokens & set(runtime.get('model_types', []))
            if found:
                return sorted(found)[0]
    return ''


def assess(config=None, dtypes=None, tags=None, library='', weight_bytes=None, repo=''):
    """Einschätzung je Laufzeit und gesamt. Rückgabe passt zu RuntimeAssessment der Oberfläche."""
    config = config if isinstance(config, dict) else {}
    rules = load_rules()
    basis = 'Grundlage: Metadaten der Quelle, Regelstand ' + (rules.get('stand') or 'unbekannt') + '.'
    fmt = weight_format(tags, library)
    model_type = str(config.get('model_type') or '').lower().replace('-', '_')
    architectures = [a for a in config.get('architectures') or [] if isinstance(a, str)]
    architecture = architectures[0] if architectures else None
    custom = bool(config.get('auto_map')) or 'custom_code' in {str(t).lower() for t in tags or []}
    quant = quantization(config, dtypes)
    if not model_type and fmt == 'mlx':
        model_type = type_from_name(repo, rules)
    if not model_type and not architecture and fmt != 'gguf':
        return {'verdict': 'unknown', 'architecture': None, 'runtimes': [], 'steps': [], 'extra_bytes': None, 'basis': basis,
                'summary': 'Die Quelle nennt weder Modelltyp noch Architektur; ohne diese Angaben ist keine Einschätzung möglich.'}
    entries, steps = [], []
    for runtime in rules.get('runtimes', []):
        if runtime['kind'] == 'mlx':
            target = runtime.get('remapping', {}).get(model_type, model_type)
            known = bool(model_type) and target in runtime.get('model_types', [])
            if fmt == 'mlx' and known:
                entries.append((runtime, 'direct', 'Bereits im Mac-Format, Modelltyp ' + model_type + ' bekannt.'))
            elif known and fmt in ('safetensors', ''):
                entries.append((runtime, 'convertible', 'Modelltyp ' + model_type + ' wird unterstützt; Umwandlung in das Mac-Format.'))
        elif runtime['kind'] == 'torch':
            known = bool(model_type) and model_type in runtime.get('model_types', [])
            if known and fmt in ('safetensors', '') and not quant:
                entries.append((runtime, 'direct', 'Modelltyp ' + model_type + ' läuft über PyTorch mit Metal, langsamer als MLX.'))
        elif runtime['kind'] == 'gguf':
            known = bool(architecture) and architecture in runtime.get('architectures', [])
            if fmt == 'gguf':
                entries.append((runtime, 'direct', 'GGUF-Dateien liegen bereits vor.'))
            elif known and fmt in ('safetensors', ''):
                entries.append((runtime, 'convertible', 'Architektur ' + architecture + ' wird vom Umwandler unterstützt.'))
    # Je Art nur die beste Laufzeit nennen, damit MLX nicht dreifach erscheint.
    best = {}
    for runtime, verdict, reason in entries:
        kind = runtime['kind']
        if kind not in best or ORDER[verdict] < ORDER[best[kind]['verdict']]:
            best[kind] = {'runtime': runtime['name'], 'verdict': verdict, 'reason': reason + ' (' + runtime['source'] + ')'}
    listed = list(best.values())
    if quant in GPU_ONLY_QUANT or quant == 'compressed-tensors':
        for entry in listed:
            if entry['verdict'] == 'convertible':
                entry['reason'] = 'Gewichte in einer Quantisierung für Grafikkarten (' + quant + '); die unquantisierte Ausgangsfassung umwandeln.'
    if not listed and custom:
        # Eigener Code allein beweist keine Portierung; ob er ohne Nvidia-Rechenkerne läuft, zeigt erst ein Versuch.
        return {'verdict': 'unknown', 'architecture': architecture or model_type or None, 'runtimes': [], 'steps': [], 'extra_bytes': None, 'basis': basis,
                'summary': 'Bringt eigenen Modellcode mit, den keine installierte Laufzeit kennt. Ob er auf dem Mac läuft, zeigt erst ein Versuch.'}
    if not listed:
        listed = [{'runtime': 'MLX', 'verdict': 'port', 'reason': 'Modelltyp ' + (model_type or 'unbekannt') + ' ist in keiner installierten MLX-Laufzeit vorhanden.'},
                  {'runtime': 'GGUF-Laufzeit', 'verdict': 'port', 'reason': 'Architektur ' + (architecture or 'unbekannt') + ' wird vom Umwandler nicht unterstützt.'},
                  {'runtime': 'PyTorch (Metal)', 'verdict': 'port', 'reason': 'Modelltyp ' + (model_type or 'unbekannt') + ' ist in transformers nicht enthalten.'}]
    verdict = min((entry['verdict'] for entry in listed), key=ORDER.get)
    extra = None
    if any(entry['verdict'] == 'convertible' for entry in listed):
        if quant == 'fp8':
            steps.append('FP8-Gewichte nach bf16 entquantisieren.')
            extra = int(weight_bytes * 3) if weight_bytes else None  # bf16-Zwischenstand (doppelt) plus Ergebnis
        elif quant:
            steps.append('Unquantisierte Ausgangsfassung des Modells beschaffen (siehe Basismodell).')
        steps += ['In das Zielformat umwandeln.', 'Verkleinern (quantisieren) und das Ergebnis prüfen.']
        if extra is None and weight_bytes and not quant:
            extra = int(weight_bytes)
    only_torch = verdict == 'direct' and all(e['verdict'] != 'direct' or e['runtime'].startswith('PyTorch') for e in listed)
    summary = {'direct': 'Läuft auf dem Mac ohne Umwandlung.',
               'convertible': 'Läuft nach einer Umwandlung auf dem Mac.',
               'port': 'Keine installierte Laufzeit kennt diese Architektur; ein Betrieb bräuchte eine Portierung.'}[verdict]
    if only_torch:
        summary = 'Läuft ohne Umwandlung über PyTorch mit Metal.' + (' Eine Umwandlung nach MLX wäre schneller.' if any(e['verdict'] == 'convertible' and e['runtime'].startswith('MLX') for e in listed) else '')
    if verdict == 'convertible' and quant == 'fp8':
        summary = 'Gewichte liegen als FP8 vor; vor dem Umwandeln ist ein Entquantisieren nötig.'
    return {'verdict': verdict, 'architecture': architecture or model_type or None, 'summary': summary,
            'runtimes': listed, 'steps': steps, 'extra_bytes': extra, 'basis': basis}
