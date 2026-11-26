"""Einschätzung der Lauffähigkeit nach Architektur und Format (HELF-231)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from runtime import assess, load_rules
from catalogue import catalogue_row


class RuntimeTests(unittest.TestCase):
    def test_rules_name_their_sources_and_date(self):
        rules = load_rules()
        self.assertTrue(rules['stand'])
        self.assertTrue(all(runtime['source'] for runtime in rules['runtimes']))
        kinds = {runtime['kind'] for runtime in rules['runtimes']}
        self.assertEqual(kinds, {'mlx', 'gguf', 'torch'})

    def test_mac_format_with_known_type_runs_directly(self):
        result = assess({'model_type': 'llama', 'architectures': ['LlamaForCausalLM']}, {'BF16': 1}, ['mlx', 'safetensors'], 'mlx')
        self.assertEqual(result['verdict'], 'direct')
        self.assertIn('MLX', [entry['runtime'] for entry in result['runtimes']])

    def test_remapped_model_type_is_recognised(self):
        # mistral wird in der Laufzeit auf das llama-Modul abgebildet
        result = assess({'model_type': 'mistral', 'architectures': ['MistralForCausalLM']}, {'BF16': 1}, ['safetensors'], 'transformers', 10 * 1024 ** 3)
        mlx = [e for e in result['runtimes'] if e['runtime'].startswith('MLX')]
        self.assertEqual(len(mlx), 1)
        self.assertEqual(mlx[0]['verdict'], 'convertible')
        # Über PyTorch läuft es direkt; die Zusammenfassung nennt den schnelleren Weg über MLX
        self.assertEqual(result['verdict'], 'direct')
        self.assertIn('MLX wäre schneller', result['summary'])

    def test_fp8_weights_need_dequantisation_and_space(self):
        result = assess({'model_type': 'deepseek_v3', 'architectures': ['DeepseekV3ForCausalLM']}, {'F8_E4M3': 10, 'BF16': 1}, ['safetensors'], 'transformers', 100)
        self.assertEqual(result['verdict'], 'convertible')
        self.assertIn('FP8', result['steps'][0])
        self.assertEqual(result['extra_bytes'], 300)

    def test_gpu_only_quantisation_points_to_original(self):
        result = assess({'model_type': 'llama', 'architectures': ['LlamaForCausalLM'], 'quantization_config': {'quant_method': 'awq'}}, {}, ['safetensors'], 'transformers')
        self.assertEqual(result['verdict'], 'convertible')
        self.assertTrue(any('Ausgangsfassung' in step for step in result['steps']))

    def test_unknown_custom_code_stays_open_instead_of_port(self):
        # Eigener Code allein beweist keine Portierung
        result = assess({'model_type': 'nie_gesehen', 'architectures': ['NieGesehenForCausalLM'], 'auto_map': {'AutoModel': 'x.Model'}}, {}, ['safetensors', 'custom_code'], 'transformers')
        self.assertEqual(result['verdict'], 'unknown')
        self.assertIn('eigenen Modellcode', result['summary'])

    def test_unknown_standard_architecture_needs_port(self):
        result = assess({'model_type': 'nie_gesehen', 'architectures': ['NieGesehenForCausalLM']}, {}, ['safetensors'], 'transformers')
        self.assertEqual(result['verdict'], 'port')
        self.assertEqual(len(result['runtimes']), 3)

    def test_standard_encoder_runs_over_pytorch_with_hyphenated_type(self):
        result = assess({'model_type': 'xlm-roberta', 'architectures': ['XLMRobertaModel']}, {'F32': 1}, ['safetensors'], 'sentence-transformers')
        self.assertEqual(result['verdict'], 'direct')
        self.assertIn('PyTorch (Metal)', [e['runtime'] for e in result['runtimes'] if e['verdict'] == 'direct'])
        self.assertIn('PyTorch', result['summary'])

    def test_pytorch_weights_win_over_additional_onnx_export(self):
        result = assess({'model_type': 'xlm-roberta', 'architectures': ['XLMRobertaModel']}, {}, ['pytorch', 'onnx'], 'sentence-transformers')
        self.assertEqual(result['verdict'], 'direct')

    def test_mac_package_without_model_type_is_matched_by_name(self):
        result = assess({}, {}, ['mlx'], 'mlx', repo='mlx-community/parakeet-tdt-0.6b-v3')
        self.assertEqual(result['verdict'], 'direct')

    def test_mac_package_without_any_hint_stays_open(self):
        self.assertEqual(assess({}, {}, ['mlx'], 'mlx', repo='quelle/ohne-angaben')['verdict'], 'unknown')

    def test_missing_metadata_stays_open(self):
        self.assertEqual(assess({}, {}, [], '')['verdict'], 'unknown')

    def test_gguf_files_run_directly(self):
        self.assertEqual(assess({}, {}, ['gguf'], '')['verdict'], 'direct')

    def test_catalogue_row_carries_assessment(self):
        row = catalogue_row({'id': 'quelle/Modell-8B', 'config': {'model_type': 'qwen3', 'architectures': ['Qwen3ForCausalLM']},
                             'safetensors': {'total': 8e9, 'parameters': {'BF16': 8e9}}, 'tags': ['safetensors'], 'library_name': 'transformers'})
        self.assertIn(row['runtime_assessment']['verdict'], ('direct', 'convertible'))
        self.assertTrue(any(e['verdict'] == 'convertible' for e in row['runtime_assessment']['runtimes']))


if __name__ == '__main__':
    unittest.main()
