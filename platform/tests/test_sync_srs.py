import importlib.util
import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from openpyxl import Workbook
from openpyxl.styles import PatternFill
from openpyxl.drawing.image import Image as XLImage
from PIL import Image as PILImage

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sync_srs.py"
spec = importlib.util.spec_from_file_location("sync_srs", SCRIPT)
ss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ss)

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def write_workbook(path: Path, sheets: dict[str, list[list]], images: dict[str, list[tuple[str, Path]]] | None = None):
    """images: sheet title -> [(anchor cell, PNG file)]."""
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
        for anchor, png in (images or {}).get(title, []):
            ws.add_image(XLImage(str(png)), anchor)
    wb.save(path)


def write_png(path: Path, color=(200, 30, 30)) -> Path:
    PILImage.new("RGB", (8, 8), color).save(path, format="PNG")
    return path


class SyncSrsTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "fin-acc"
        self.inputs = self.project / "docs" / "inputs"
        self.inputs.mkdir(parents=True)
        self.raw = self.inputs / "srs_raw"
        self.png = write_png(Path(tmp.name) / "layout.png")
        self.other_png = write_png(Path(tmp.name) / "other.png", color=(30, 30, 200))
        self.stderr = ""

    def run_sync(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ss.main([str(self.project)])
        self.stderr = err.getvalue()
        return code, out.getvalue()

    def test_output_names_follow_the_convention(self):
        cases = {
            "Quy ước viết SRS": "00_quy_uoc_viet_srs_raw.md",
            "Luồng nghiệp vụ": "00_luong_nghiep_vu_raw.md",
            "Phân quyền": "00_phan_quyen_raw.md",
            "Danh mục trạng thái": "ref_danh_muc_trang_thai_raw.md",
            "3.6 Học phí niên chế (danh sách": "scr_3.6_hoc_phi_nien_che_raw.md",
            "2.1 Danh sách đợt – Đang thu": "scr_2.1_danh_sach_dot_dang_thu_raw.md",
            "9.8 Cấp - điều chỉnh dải số hóa": "scr_9.8_cap_dieu_chinh_dai_so_hoa_raw.md",
        }
        for sheet, expected in cases.items():
            with self.subTest(sheet=sheet):
                self.assertEqual(ss.output_name(sheet), expected)

    def test_creates_one_md_per_sheet_and_overwrites_existing(self):
        write_workbook(
            self.inputs / "SRS.xlsx",
            {"3.6 Học phí niên chế": [["Mã", "Mức thu"], ["HP-NC-01", 1000]]},
        )
        code, out = self.run_sync()
        self.assertEqual(code, 0, out)
        target = self.raw / "scr_3.6_hoc_phi_nien_che_raw.md"
        self.assertIn("HP-NC-01", target.read_text(encoding="utf-8"))
        self.assertIn("[CREATE]", out)

        target.write_text("stale", encoding="utf-8")
        code, out = self.run_sync()
        self.assertEqual(code, 0, out)
        self.assertNotEqual(target.read_text(encoding="utf-8"), "stale")
        self.assertIn("[OVERWRITE]", out)

    def test_prototype_is_read_but_produces_no_output(self):
        write_workbook(self.inputs / "SRS.xlsx", {"3.6 Học phí niên chế": [["x"]]})
        (self.inputs / "Prototype.html").write_text("<html></html>", encoding="utf-8")
        code, out = self.run_sync()
        self.assertEqual(code, 0, out)
        self.assertIn("[PROTOTYPE] Prototype.html", out)
        self.assertEqual(sorted(p.name for p in self.raw.iterdir()), ["scr_3.6_hoc_phi_nien_che_raw.md"])
        self.assertFalse((self.inputs / "prototype_clean").exists())

    def test_missing_srs_fails_without_writing(self):
        code, _ = self.run_sync()
        self.assertEqual(code, 1)
        self.assertFalse(self.raw.exists())

    def test_two_srs_files_fail_without_writing(self):
        write_workbook(self.inputs / "A.xlsx", {"1.1 A": [["x"]]})
        write_workbook(self.inputs / "B.xlsx", {"1.1 B": [["x"]]})
        code, _ = self.run_sync()
        self.assertEqual(code, 1)
        self.assertFalse(self.raw.exists())

    def test_duplicate_output_name_fails_before_writing_anything(self):
        write_workbook(
            self.inputs / "SRS.xlsx",
            {"3.6 Học phí niên chế": [["x"]], "3.6 Học phí niên chế ": [["y"]]},
        )
        code, _ = self.run_sync()
        self.assertEqual(code, 1)
        self.assertFalse(self.raw.exists())

    def test_lock_file_is_not_treated_as_srs(self):
        write_workbook(self.inputs / "SRS.xlsx", {"1.1 A": [["x"]]})
        (self.inputs / ".~lock.SRS.xlsx#").write_text("lock", encoding="utf-8")
        code, out = self.run_sync()
        self.assertEqual(code, 0, out)

    def test_screen_images_are_saved_under_assets_and_referenced_in_their_row(self):
        sheet = "3.6 Học phí niên chế"
        write_workbook(
            self.inputs / "SRS.xlsx",
            {sheet: [["Mã", "Mức thu"], ["HP-NC-01", 1000]]},
            # Row 5 has no cell text; the image must still produce a row with a reference.
            # Two images share row 5: B5 (blue) must come first because it is left of D5 (red).
            {sheet: [("D5", self.png), ("B5", self.other_png)]},
        )
        code, out = self.run_sync()
        self.assertEqual(code, 0, out)

        assets_dir = self.raw / "assets" / "3.6"
        self.assertEqual(sorted(p.name for p in assets_dir.iterdir()), ["dong5_1.png", "dong5_2.png"])
        self.assertEqual((assets_dir / "dong5_1.png").read_bytes(), self.other_png.read_bytes())
        self.assertEqual((assets_dir / "dong5_2.png").read_bytes(), self.png.read_bytes())

        content = (self.raw / "scr_3.6_hoc_phi_nien_che_raw.md").read_text(encoding="utf-8")
        self.assertIn("![Ảnh dòng 5](assets/3.6/dong5_1.png)", content)
        self.assertIn("![Ảnh dòng 5](assets/3.6/dong5_2.png)", content)
        self.assertLess(content.index("## Dòng 2"), content.index("![Ảnh dòng 5](assets/3.6/dong5_1.png)"))
        self.assertIn("[CREATE]", out)

    def test_image_in_non_screen_sheet_is_skipped_with_warning(self):
        sheet = "Quy ước viết SRS"
        write_workbook(self.inputs / "SRS.xlsx", {sheet: [["x"]]}, {sheet: [("A2", self.png)]})
        code, out = self.run_sync()
        self.assertEqual(code, 0, out)
        self.assertFalse((self.raw / "assets").exists())
        self.assertIn("không phải sheet màn hình", self.stderr)
        self.assertNotIn("![", (self.raw / "00_quy_uoc_viet_srs_raw.md").read_text(encoding="utf-8"))

    def test_two_screen_sheets_with_images_for_same_code_fail_without_writing(self):
        write_workbook(
            self.inputs / "SRS.xlsx",
            {"3.6 Học phí": [["x"]], "3.6 Học phí khác": [["y"]]},
            {"3.6 Học phí": [("A1", self.png)], "3.6 Học phí khác": [("A1", self.png)]},
        )
        code, out = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("cùng mã màn 3.6", self.stderr)
        self.assertFalse(self.raw.exists())

    def test_images_without_pillow_fail_without_writing(self):
        write_workbook(self.inputs / "SRS.xlsx", {"3.6 Học phí": [["x"]]}, {"3.6 Học phí": [("A1", self.png)]})
        with patch.object(ss, "PILImage", None):
            code, out = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("thiếu Pillow", self.stderr)
        self.assertFalse(self.raw.exists())

    def test_cells_are_named_by_the_blue_header_above_them(self):
        sheet = "3.6 Học phí niên chế"
        wb = Workbook()
        wb.remove(wb.active)
        ws = wb.create_sheet(sheet)
        blue = PatternFill("solid", fgColor="FF1155CC")  # the ARGB value Excel writes for the template header fill
        for coord, value in {
            "A1": "1", "B1": "Overview",  # section row
            "A2": "Tên dự án", "B2": "ULSA_TCKT",  # label row: a blue label beside a plain value
            "A3": "Item No", "B3": "Item name", "C3": "Ràng buộc input", "E3": "Ghi chú",  # table header
            "C4": "Chữ", "D4": "Số", "E4": "Giải thích",  # sub-header row
            "A5": "1", "B5": "Menu", "C5": "-", "D5": "-", "E5": "Chọn menu",  # data row
        }.items():
            ws[coord] = value
        for coord in ("A1", "B1", "A2", "A3", "B3", "C3", "E3", "C4", "D4", "E4"):
            ws[coord].fill = blue
        ws.merge_cells("C3:D3")
        ws.merge_cells("A3:A4")  # like the real template, the first-row header spans into the sub-header row
        ws.merge_cells("B3:B4")
        wb.save(self.inputs / "SRS.xlsx")

        code, out = self.run_sync()
        self.assertEqual(code, 0, out)
        content = (self.raw / "scr_3.6_hoc_phi_nien_che_raw.md").read_text(encoding="utf-8")
        self.assertIn("- [Số mục] 1", content)
        self.assertIn("- [Tên mục] Overview", content)
        self.assertIn("- [Tiêu đề] Tên dự án", content)
        self.assertIn("- [Tên dự án] ULSA_TCKT", content)
        self.assertIn("- [Tiêu đề] Item No", content)
        self.assertIn("- [Item No] 1", content)
        self.assertIn("- [Item name] Menu", content)
        self.assertIn("- [Ràng buộc input / Chữ] -", content)
        self.assertIn("- [Ràng buộc input / Số] -", content)
        self.assertIn("- [Ghi chú / Giải thích] Chọn menu", content)
        self.assertNotIn("Tên dự án /", content)  # the label row must not leak into the table below it
