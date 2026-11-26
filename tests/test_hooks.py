"""Commitkennungen sind Teil der nachvollziehbaren Ticketbearbeitung."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from check_staged import validate_message


class HookTests(unittest.TestCase):
    def test_ticket_reference_required(self):
        for text in ('Änderung', 'KI-0: Änderung', 'KI-1 Änderung'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_message(text)

    def test_valid_reference_is_accepted(self):
        validate_message('KI-7: Prüfungen für Wiederaufnahme ergänzen')

    def test_coauthor_trailer_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_message('KI-7: Prüfung\n\nCo-Authored-By: Person')
