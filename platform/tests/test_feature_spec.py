import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "feature_spec.py"
spec = importlib.util.spec_from_file_location("feature_spec", SCRIPT)
fs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fs)

SRS_MD = """<!-- Nguồn: test.xlsx · sheet: 3.6 · sinh bởi platform/scripts/sync_srs.py -->

# 3.6 Học phí niên chế (danh sách

## Dòng 1
- [A] Người tạo
- [J] Nguyễn Thị Hoài

## Dòng 4
- [A] 1
- [B] Overview

## Dòng 5
- [B] Danh sách chính sách học phí theo khóa.

## Dòng 22
- [A] 2
- [B] Table liên quan

## Dòng 23
- [B] - tc_chinh_sach: Chính sách

## Dòng 33
- [A] 3
- [B] Layout màn hình

## Dòng 75
- [A] 4
- [B] Định nghĩa item

## Dòng 77
- [C] Item name
- [J] Loại item

## Dòng 99
- [A] 5
- [B] Định nghĩa Action・Event

## Dòng 100
- [B] Click Button "Tạo" => tạo chính sách

## Dòng 101
- [A] 6
- [B] Định nghĩa message

## Dòng 102
- [B] Toast: Lưu thành công
"""

MANIFEST_TEMPLATE = """delivery:
  mode: {mode}
  decision_ref: DEC-0002
  srs_first:
    sources:
      srs: docs/inputs/SRS_test_v1.xlsx
{prototype}    deferred_gates: [G1, G2, G3]
"""


class FeatureSpecTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "fin-acc"
        self.raw = self.project / "docs" / "inputs" / "srs_raw"
        self.raw.mkdir(parents=True)
        (self.raw / "scr_3.6_hoc_phi_nien_che_raw.md").write_text(SRS_MD, encoding="utf-8")
        self.set_manifest()

    def set_manifest(self, mode="srs_first", prototype=False):
        manifest = self.project / ".ai-sdlc" / "project.yaml"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        proto = "      prototype: docs/inputs/Prototype_test_v7.html\n" if prototype else ""
        manifest.write_text(MANIFEST_TEMPLATE.format(mode=mode, prototype=proto), encoding="utf-8")

    def test_builds_draft_with_all_sections_and_copies_only_srs_content(self):
        target, status = fs.build(self.project, "3.6", force=False)

        self.assertEqual(status, "CREATE")
        self.assertEqual(target, self.project / "docs" / "feature_specs" / "scr_3.6_feature_spec.md")
        content = target.read_text(encoding="utf-8")
        self.assertIn("**Trạng thái: Draft**", content)
        self.assertNotIn("Approved", content)
        self.assertIn('Click Button "Tạo" => tạo chính sách', content)
        self.assertIn("- [C] Item name", content)
        self.assertIn("Toast: Lưu thành công", content)
        self.assertIn("- tc_chinh_sach: Chính sách", content)
        self.assertIn("_SRS không có mục này", content)  # Layout is empty in this fixture
        self.assertNotIn("Nguyễn Thị Hoài", content)  # metadata rows before section 1 are skipped
        for heading in [
            "## 1. Tổng quan",
            "## 2. Database",
            "## 3. UI Components",
            "## 4. Business Rules",
            "## 5. API Contract",
            "## 6. Phân quyền",
            "## 7. Message",
            "## 8. Acceptance Criteria",
        ]:
            self.assertIn(heading, content)
        self.assertIn("| Output Bước 2 | không có", content)

    def test_refuses_to_overwrite_without_force(self):
        fs.build(self.project, "3.6", force=False)

        with self.assertRaisesRegex(fs.SpecError, "--force"):
            fs.build(self.project, "3.6", force=False)
        _, status = fs.build(self.project, "3.6", force=True)
        self.assertEqual(status, "OVERWRITE")

    def test_prototype_requires_step2_output_and_records_it(self):
        self.set_manifest(prototype=True)
        with self.assertRaisesRegex(fs.SpecError, "Bước 2"):
            fs.build(self.project, "3.6", force=False)

        gap = self.project / "docs" / "inputs" / "gap_analysis" / "scr_3.6_hoc_phi_nien_che_gap_analysis.md"
        gap.parent.mkdir(parents=True)
        gap.write_text("# gap", encoding="utf-8")
        target, _ = fs.build(self.project, "3.6", force=False)

        self.assertIn(
            "| Output Bước 2 | docs/inputs/gap_analysis/scr_3.6_hoc_phi_nien_che_gap_analysis.md |",
            target.read_text(encoding="utf-8"),
        )

    def test_rejects_ambiguous_gap_analysis(self):
        self.set_manifest(prototype=True)
        gap_dir = self.project / "docs" / "inputs" / "gap_analysis"
        gap_dir.mkdir(parents=True)
        (gap_dir / "scr_3.6_a_gap_analysis.md").write_text("# a", encoding="utf-8")
        (gap_dir / "scr_3.6_b_gap_analysis.md").write_text("# b", encoding="utf-8")
        with self.assertRaisesRegex(fs.SpecError, "Có nhiều"):
            fs.build(self.project, "3.6", force=False)

    def test_rejects_projects_outside_srs_first(self):
        self.set_manifest(mode="standard")
        with self.assertRaisesRegex(fs.SpecError, "srs_first"):
            fs.build(self.project, "3.6", force=False)

    def test_rejects_bad_code_and_missing_screen(self):
        for code in ["3.6*", "3", "../3.6"]:
            with self.subTest(code=code):
                with self.assertRaisesRegex(fs.SpecError, "<số>.<số>"):
                    fs.build(self.project, code, force=False)
        with self.assertRaisesRegex(fs.SpecError, "sync_srs.py"):
            fs.build(self.project, "9.9", force=False)

    def test_parse_sections_keeps_cell_order_and_detects_missing_sections(self):
        sections = fs.parse_sections(SRS_MD)

        self.assertEqual(
            sorted(sections),
            ["actions", "items", "layout", "messages", "overview", "table"],
        )
        self.assertEqual(sections["layout"], [])
        self.assertEqual(sections["items"][0], ["- [C] Item name", "- [J] Loại item"])
