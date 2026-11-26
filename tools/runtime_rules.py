"""Regeldatei der Lauffähigkeit aus installierten Laufzeiten erzeugen (HELF-231).

Liest unterstützte Modelltypen und Architekturen direkt aus den installierten Paketen,
statt sie von Hand zu pflegen, und schreibt worker/runtime_rules.json mit Fassung und Stand.

    python3 tools/runtime_rules.py --site-packages <Pfad zu site-packages mit mlx_lm> --llama-cpp <llama.cpp-Ordner>
"""
import argparse
import ast
import datetime
import json
import re
import subprocess
from importlib.metadata import PathDistribution
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'worker/runtime_rules.json'


def version(site, package):
    found = sorted(site.glob(package.replace('-', '_') + '-*.dist-info'))
    return PathDistribution(found[-1]).version if found else 'unbekannt'


def module_names(folder):
    """Modelltypen sind die Modulnamen im Modellordner der Laufzeit (Datei oder Paket)."""
    names = set()
    for entry in folder.iterdir():
        stem = entry.stem if entry.suffix == '.py' else entry.name if entry.is_dir() else ''
        if stem and not stem.startswith('_'):
            names.add(stem)
    return sorted(names)


def remapping(source):
    """MODEL_REMAPPING der Laufzeit: Modelltyp in der config.json -> Modul der Laufzeit."""
    tree = ast.parse(source.read_text(encoding='utf-8'))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', '') == 'MODEL_REMAPPING' for t in node.targets):
            return {k: v for k, v in ast.literal_eval(node.value).items() if isinstance(k, str) and isinstance(v, str)}
    return {}


def converter_architectures(script):
    """Architekturklassen, die der GGUF-Umwandler registriert (@ModelBase.register("...ForCausalLM", ...))."""
    text = script.read_text(encoding='utf-8')
    found = set()
    for call in re.findall(r'@ModelBase\.register\(([^)]*)\)', text):
        found.update(re.findall(r'"([A-Za-z0-9_]+)"', call))
    return sorted(found)


def git_state(folder):
    try:
        return subprocess.check_output(['git', '-C', str(folder), 'log', '-1', '--format=%h %cd', '--date=short'], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return 'unbekannt'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--site-packages', required=True, type=Path)
    parser.add_argument('--llama-cpp', required=True, type=Path)
    args = parser.parse_args()
    site, llama = args.site_packages, args.llama_cpp
    runtimes = []
    for package, module, label in (('mlx-lm', 'mlx_lm', 'MLX'), ('mlx-vlm', 'mlx_vlm', 'MLX (Bild und Text)'),
                                   ('mlx-audio', 'mlx_audio', 'MLX (Ton)')):
        base = site / module
        if not base.is_dir():
            raise SystemExit(f'{module} fehlt unter {site}')
        if module == 'mlx_audio':
            types = sorted({name for part in ('stt', 'tts') for name in module_names(base / part / 'models')})
            remap = {}
        else:
            types, remap = module_names(base / 'models'), remapping(base / 'utils.py')
        runtimes.append({'id': module, 'name': label, 'kind': 'mlx', 'source': f'{package} {version(site, package)}',
                         'model_types': types, 'remapping': remap})
    # PyTorch mit Metal (MPS) führt Standardarchitekturen aus transformers ohne Umwandlung aus, langsamer als MLX.
    if (site / 'transformers/models').is_dir():
        runtimes.append({'id': 'torch', 'name': 'PyTorch (Metal)', 'kind': 'torch',
                         'source': f'transformers {version(site, "transformers")}, PyTorch {version(site, "torch")}',
                         'model_types': module_names(site / 'transformers/models'), 'remapping': {}})
    script = llama / 'convert_hf_to_gguf.py'
    runtimes.append({'id': 'gguf', 'name': 'GGUF-Laufzeit', 'kind': 'gguf',
                     'source': f'llama.cpp-Umwandler {git_state(llama)}', 'architectures': converter_architectures(script)})
    rules = {'stand': datetime.date.today().isoformat(), 'runtimes': runtimes}
    TARGET.write_text(json.dumps(rules, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('Regeldatei geschrieben:', TARGET, '-', ', '.join(r['source'] for r in runtimes))


if __name__ == '__main__':
    main()
