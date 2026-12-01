"""Synthetic service preparation + real DOCX rendering, with no live data access."""
import copy
import hashlib
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from docx import Document

import server
import violation_protocol_docx as generator
from declension import DeclensionResult


MANUAL = "Ручне обґрунтування УО — перший абзац.\nДругий абзац збережено без доповнень."


class P49TwoManualWarningTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        generator.ensure_runtime_templates()
        source = Document(generator.TEMPLATES["warning"])
        paragraphs = list(source.paragraphs)
        start = next(i for i, p in enumerate(paragraphs)
                     if "{{#if decision.civil_code_basis" in p.text)
        end = next(i for i in range(start + 1, len(paragraphs))
                   if "{{/if}}" in paragraphs[i].text)
        for paragraph in paragraphs[start:end + 1]:
            paragraph._p.getparent().remove(paragraph._p)
        self.runtime = self.root / "warning-no-civil.docx"
        source.save(self.runtime)
        self.runtime_hash = hashlib.sha256(self.runtime.read_bytes()).hexdigest()

    def tearDown(self):
        self.temp.cleanup()

    def item(self, shifted):
        return {
            "id": "synthetic-warning", "report_id": "UA-D-SYNTHETIC-WARNING",
            "reason": "signingRefusal", "author_name": "Замовник", "author_code": "11111111",
            "defendant_name": "Постачальник", "defendant_code": "22222222",
            "tender_pretty_id": "UA-SYNTHETIC", "description": "Синтетичний опис порушення",
            "evidence_documents": [], "defendant_statements": [],
            "deadline_control": {"supplier_ready": True, "supplier_deadline": "2026-11-27"},
            "has_official_decision": False,
            "procurement_context": {
                "available": True, "winner_state": "confirmed", "winner_selected_at": "2026-11-19",
                "tender_date_published": "2026-11-18", "day_3_shifted": shifted,
                "written_refusal_deadline": "2026-11-23" if shifted else "2026-11-22",
                "written_refusal_within_deadline": False, "dk_code": "44110000-4",
                "rejection_present": False, "rejection_ambiguous": False,
            },
            "review": {
                "internal_decision": "warning", "assigned_officer": "Тестова УО",
                "protocol_number": "SYN-WARNING", "protocol_date": "2026-11-30",
                "written_refusal_date": "2026-11-24", "written_refusal_number": "SYN-42",
                "written_refusal_url": "https://example.test/synthetic-refusal",
                "decision_justification": MANUAL, "justification_manually_edited": True,
            },
        }

    def prepare(self, item):
        with patch.object(server, "require_local_violation_report_owned"), \
                patch.object(server, "require_owned_violation_report"), \
                patch.object(server, "violation_report_detail", return_value=item), \
                patch.object(server, "violation_protocol_declensions", return_value=[]), \
                patch.object(server, "_resolve_violation_protocol_metadata", return_value={}), \
                patch.object(server, "decline_name", side_effect=lambda value, entity, case:
                             DeclensionResult(value, "resolved", "automatic", value, entity)), \
                patch.object(server, "db", side_effect=AssertionError("No database access allowed")), \
                patch.object(server, "api_get", side_effect=AssertionError("No network access allowed")), \
                patch.object(server, "build_violation_decision_justification",
                             side_effect=AssertionError("Manual text must not be regenerated")):
            return server.generate_violation_protocol(item["id"], {}, prepare_only=True)

    def test_real_docx_preserves_manual_text_with_and_without_shift(self):
        for shifted in (False, True):
            with self.subTest(shifted=shifted):
                item = self.item(shifted)
                before = copy.deepcopy(item)
                prepared = self.prepare(item)
                self.assertFalse(prepared["flags"]["has_civil_code_basis"])
                self.assertEqual(prepared["values"]["decision_justification"], MANUAL)
                self.assertEqual(item, before)
                output = self.root / f"warning-{shifted}.docx"
                with patch.dict(generator.TEMPLATES, {"warning": self.runtime}), \
                        patch.object(generator, "ensure_runtime_templates"):
                    generator.build_violation_protocol_docx(
                        "warning", output, prepared["values"],
                        prepared["values"]["decision_justification"], [], [], prepared["flags"])
                document = Document(output)
                paragraphs = list({p._p: p.text for p in generator._all_paragraphs(document)}.values())
                self.assertIn(MANUAL, "\n".join(paragraphs))
                row = next(row for table in document.tables for row in table.rows
                           if "Обґрунтування рішення" in " ".join(cell.text for cell in row.cells))
                self.assertEqual("\n".join(p.text for p in row.cells[-1].paragraphs), MANUAL)
                for line in MANUAL.splitlines():
                    self.assertEqual(sum(p == line for p in paragraphs), 1)
                text = "\n".join(paragraphs)
                self.assertNotIn("Цивільного кодексу України", text)
                self.assertNotIn("{{", text)
                self.assertEqual(hashlib.sha256(self.runtime.read_bytes()).hexdigest(), self.runtime_hash)
                if os.environ.get("PQM_TEST_EVIDENCE_DIR"):
                    evidence = Path(os.environ["PQM_TEST_EVIDENCE_DIR"])
                    evidence.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(output, evidence / output.name)

    def test_p2_warning_is_independent_of_auto_template_and_statements(self):
        for shifted in (False, True):
            for statements in ([], [{"description": "Синтетичне пояснення"}]):
                self.assertFalse(server.violation_civil_code_required(
                    {"reason": "signingRefusal", "defendant_statements": statements},
                    {"day_3_shifted": shifted},
                    {"internal_decision": "warning", "decision_template_key": "obsolete-key"}))

    def test_declines_preserve_civil_requirement(self):
        for reason, field in (("contractBreach", "day_5_shifted"), ("signingRefusal", "day_3_shifted")):
            for shifted in (False, True):
                self.assertEqual(server.violation_civil_code_required(
                    {"reason": reason}, {field: shifted}, {"internal_decision": "decline"}), shifted)

    def test_missing_mandatory_civil_block_still_fails(self):
        prepared = self.prepare(self.item(True))
        output = self.root / "missing-required.docx"
        with patch.dict(generator.TEMPLATES, {"decline_p49_1_2": self.runtime}), \
                patch.object(generator, "ensure_runtime_templates"):
            with self.assertRaisesRegex(ValueError, "відсутній фрагмент ЦКУ"):
                generator.build_violation_protocol_docx(
                    "decline_p49_1_2", output, prepared["values"], MANUAL, [], [],
                    {**prepared["flags"], "has_civil_code_basis": True})
        self.assertFalse(output.exists())

    def test_readiness_checks_remain_mandatory(self):
        for section, key, value in (
                ("review", "decision_justification", ""),
                ("review", "written_refusal_date", ""),
                ("review", "written_refusal_number", ""),
                ("review", "written_refusal_url", ""),
                ("review", "assigned_officer", ""),
                ("deadline_control", "supplier_ready", False),
                ("procurement_context", "rejection_ambiguous", True)):
            with self.subTest(section=section, key=key):
                item = self.item(True)
                item[section][key] = value
                with self.assertRaises((ValueError, PermissionError)):
                    self.prepare(item)


if __name__ == "__main__":
    unittest.main()
