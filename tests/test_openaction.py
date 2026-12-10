import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import pikepdf

from pdf_openaction_tool import (
    inspect_open_action,
    scan_pdf_actions,
    set_open_action_js,
)
from pdf_openaction_tool.cli import build_parser


class ScanPdfActionsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.pdf_path = Path(self.temp_dir.name) / "sample.pdf"

    def _save_pdf_with_catalog_values(self, values):
        with pikepdf.Pdf.new() as pdf:
            for key, value in values.items():
                pdf.Root[key] = value
            pdf.save(self.pdf_path)

    def test_scans_nested_actions_and_next_arrays(self):
        javascript = pikepdf.Dictionary({
            "/Type": pikepdf.Name("/Action"),
            "/S": pikepdf.Name("/JavaScript"),
            "/JS": pikepdf.String("app.alert('hello')"),
            "/Next": pikepdf.Array([
                pikepdf.Dictionary({
                    "/S": pikepdf.Name("/URI"),
                    "/URI": pikepdf.String("https://example.test"),
                })
            ]),
        })
        additional_actions = pikepdf.Dictionary({
            "/O": pikepdf.Dictionary({
                "/S": pikepdf.Name("/Launch"),
                "/F": pikepdf.String("example"),
            })
        })
        self._save_pdf_with_catalog_values({
            "/OpenAction": javascript,
            "/AA": additional_actions,
        })

        findings = scan_pdf_actions(self.pdf_path)

        by_location = {finding["location"]: finding for finding in findings}
        self.assertEqual(
            set(by_location),
            {"$/OpenAction", "$/OpenAction/Next[0]", "$/AA/O"},
        )
        self.assertEqual(by_location["$/OpenAction"]["javascript_preview"], "app.alert('hello')")
        self.assertTrue(by_location["$/OpenAction"]["has_javascript"])
        self.assertEqual(by_location["$/OpenAction"]["review_flags"], ["javascript"])
        self.assertIsNone(by_location["$/OpenAction"]["object_id"])
        self.assertFalse(by_location["$/OpenAction/Next[0]"]["has_javascript"])
        self.assertEqual(by_location["$/AA/O"]["review_flags"], ["launch"])

    def test_scans_javascript_stream_and_stops_indirect_cycle(self):
        with pikepdf.Pdf.new() as pdf:
            action = pdf.make_indirect(pikepdf.Dictionary({
                "/Type": pikepdf.Name("/Action"),
                "/S": pikepdf.Name("/JavaScript"),
                "/JS": pdf.make_stream(b"app.alert('stream')"),
            }))
            action["/Next"] = action
            pdf.Root["/OpenAction"] = action
            pdf.save(self.pdf_path)

        findings = scan_pdf_actions(self.pdf_path)

        self.assertEqual(len(findings), 1)
        self.assertIsNotNone(findings[0]["object_id"])
        self.assertEqual(findings[0]["javascript_preview"], "app.alert('stream')")

    def test_set_and_inspect_remain_available(self):
        with pikepdf.Pdf.new() as pdf:
            pdf.save(self.pdf_path)

        output_path = Path(self.temp_dir.name) / "modified.pdf"
        set_open_action_js(self.pdf_path, "app.alert('set')", output_path)

        self.assertEqual(inspect_open_action(output_path)["subtype"], "/JavaScript")
        self.assertTrue(scan_pdf_actions(output_path)[0]["has_javascript"])

    def test_inspect_accepts_open_action_destination_array(self):
        with pikepdf.Pdf.new() as pdf:
            page = pdf.add_blank_page()
            pdf.Root["/OpenAction"] = pikepdf.Array([
                page.obj,
                pikepdf.Name("/Fit"),
            ])
            pdf.save(self.pdf_path)

        self.assertEqual(
            inspect_open_action(self.pdf_path),
            {"has_open_action": "true", "subtype": None, "js_preview": None},
        )

    def test_scan_cli_emits_json(self):
        with pikepdf.Pdf.new() as pdf:
            pdf.Root["/OpenAction"] = pikepdf.Dictionary({
                "/Type": pikepdf.Name("/Action"),
                "/S": pikepdf.Name("/JavaScript"),
                "/JS": pikepdf.String("app.alert('cli')"),
            })
            pdf.save(self.pdf_path)

        result = subprocess.run(
            [
                sys.executable,
                "-c",
                "from pdf_openaction_tool.cli import main; main()",
                "scan",
                str(self.pdf_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        output = json.loads(result.stdout)[0]
        self.assertEqual(output["subtype"], "/JavaScript")
        self.assertEqual(output["review_flags"], ["javascript"])

    def test_help_includes_ascii_banner(self):
        help_text = build_parser().format_help()

        self.assertIn("____  ____/ / __/___", help_text)
        self.assertLess(
            help_text.index("____  ____/ / __/___"),
            help_text.index("usage:"),
        )
        self.assertIn("\nInspect, scan, and set PDF document actions.", help_text)

    def test_help_colors_banner_only_when_supported(self):
        with patch("pdf_openaction_tool.cli._supports_color", return_value=True):
            colored_help = build_parser().format_help()
        with patch("pdf_openaction_tool.cli._supports_color", return_value=False):
            plain_help = build_parser().format_help()

        self.assertIn("\033[96m", colored_help)
        self.assertIn("\033[0m", colored_help)
        self.assertNotIn("\033[", plain_help)


if __name__ == "__main__":
    unittest.main()