import importlib.util
import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import Workbook

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sync_srs.py"
spec = importlib.util.spec_from_file_location("sync_srs", SCRIPT)
ss = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ss)


def write_workbook(path: Path, sheets: dict[str, list[list]]):
    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
    wb.save(path)


class SyncSrsTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "fin-acc"
        self.inputs = self.project / "docs" / "inputs"
        self.inputs.mkdir(parents=True)
        self.raw = self.inputs / "srs_raw"

    def run_sync(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = ss.main([str(self.project)])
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
