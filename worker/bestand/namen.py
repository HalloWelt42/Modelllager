"""Anzeige aus dem Ordnernamen der Ablage: Fähigkeit, Anbieter, Name ohne Format, Marken, Familie.

Stufen (Quantisierung) kommen bevorzugt aus den Dateien: bei GGUF aus den Dateinamen der Gewichte (ein Ordner kann
mehrere Stufen enthalten), bei MLX und safetensors aus config.json; sonst aus dem Ordnernamen.
"""
import json
import re

FORMATE = {'.gguf': 'GGUF', '.safetensors': 'safetensors', '.bin': 'bin', '.pt': 'PyTorch', '.pth': 'PyTorch',
           '.onnx': 'ONNX', '.ckpt': 'ckpt', '.npz': 'npz'}
GEWICHTE = frozenset(FORMATE)

QUANT = re.compile(r'(?i)(?:^|[-_.])((?:mx)?fp\d+|bf16|\d+bit|q\d(?:_k)?(?:_[a-z0-9]+)?|iq\d\w*|mixed|dwq|ggml)(?=$|[-_.])')


def zerlegen(ziel):
    """'text/Anbieter--Modell' -> ('text', 'Anbieter', 'Modell')."""
    faehigkeit, _, ordner = ziel.partition('/')
    anbieter, _, modell = ordner.partition('--')
    if not modell:
        anbieter, modell = '', ordner
    return faehigkeit, anbieter, modell.replace('--', ' ')


def format_von(dateiname):
    return FORMATE.get(_endung(dateiname))


def ist_gewicht(dateiname):
    return _endung(dateiname) in GEWICHTE


def _endung(name):
    i = name.rfind('.')
    return name[i:].lower() if i >= 0 else ''


# Stufe in Dateinamen von GGUF-Gewichten, etwa Q4_K_M, IQ2_XXS, TQ1_0, Q8_0, FP16, BF16
QUANT_DATEI = re.compile(r'(?i)(?:^|[-_./])((?:t|i)?q\d(?:_[a-z0-9]+)*|bf16|f(?:p)?16|f(?:p)?32)(?=$|[-_.])')
TEIL = re.compile(r'-\d{5}-of-\d{5}$')


def anzeige_stufe(s):
    """Q4_K_M -> 'Q4 K M'; F16 und FP16 -> 'fp16'; BF16 -> 'bf16'."""
    klein = s.lower()
    if klein[0] in 'qit':
        return s.replace('_', ' ').upper()
    return {'f16': 'fp16', 'f32': 'fp32'}.get(klein, klein)


def stufen_aus_dateien(namen):
    """Stufen der GGUF-Gewichte eines Ordners in Reihenfolge des Auftretens (Projektoren für Bilder zählen nicht)."""
    gefunden = []
    for n in namen:
        if _endung(n) != '.gguf' or 'mmproj' in n.lower():
            continue
        stamm = TEIL.sub('', n[:-5])
        treffer = [m.group(1) for m in QUANT_DATEI.finditer(stamm)]
        if treffer:
            s = anzeige_stufe(treffer[-1])
            if s not in gefunden:
                gefunden.append(s)
    return gefunden


def stufe_aus_config(text):
    """(Bits der Quantisierung, Datentyp) aus config.json. Die Bits (MLX) sind verlässlich; der Datentyp nennt oft das
    ursprüngliche Modell statt der Datei und gilt darum nur, wenn der Name keine Stufe trägt."""
    try:
        d = json.loads(text)
    except (ValueError, TypeError):
        return '', ''
    q = d.get('quantization') or d.get('quantization_config') or {}
    bits = f'{q["bits"]}bit' if isinstance(q, dict) and q.get('bits') else ''
    typ = str(d.get('torch_dtype') or d.get('dtype') or '')
    return bits, {'bfloat16': 'bf16', 'float16': 'fp16', 'float32': 'fp32'}.get(typ, '')


def marken(modell, anbieter, formate, stufen=(), datentyp=''):
    """Format und Stufe als kurze Marken, etwa ['MLX', '8bit'] oder ['GGUF', 'Q4 K M']."""
    ergebnis = []
    gross = modell.upper()
    if 'GGUF' in gross or formate.get('GGUF'):
        ergebnis.append('GGUF')
    elif 'MLX' in gross or anbieter in ('mlx-community', 'mflux'):
        ergebnis.append('MLX')
    elif formate.get('CoreML') or 'coreml' in anbieter.lower():
        ergebnis.append('CoreML')
    elif formate:
        haupt = max(formate, key=formate.get)
        ergebnis.append({'bin': 'ggml' if 'whisper.cpp' in modell else 'PyTorch', 'npz': 'MLX'}.get(haupt, haupt))
    if stufen:   # aus den Dateien: die Wahrheit, auch mehrere je Ordner
        return ergebnis + [s for s in stufen if s not in ergebnis]
    im_namen = [m.group(1) for m in QUANT.finditer(modell) if m.group(1).lower() != 'ggml']
    if im_namen:
        s = im_namen[-1]
        ergebnis.append(s.replace('_', ' ').upper() if s[0] in 'qQiI' else s.lower())
    elif datentyp:
        ergebnis.append(datentyp)
    return ergebnis


def kurzname(modell):
    """Name ohne Format- und Stufenangaben (die stehen als Marken daneben)."""
    n = re.sub(r'(?i)[-_.](gguf|mlx)(?=$|[-_.])', '', modell)
    n = QUANT.sub('', n)
    n = re.sub(r'(?i)[-_](quality)$', '', n).strip('-_. ')
    return n or modell


def familie(modell):
    """Vergleichsschlüssel für ähnliche Modelle (Katalog: 'ähnliches da')."""
    n = kurzname(modell).lower()
    n = re.sub(r'[-_. ](instruct|it|chat|hf|base|sft|turbo|lightning|v\d+(\.\d+)?|\d{4})(?=$|[-_. ])', '', n)
    return re.sub(r'[^a-z0-9.]+', '', n)
