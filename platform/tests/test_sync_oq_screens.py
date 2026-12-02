import importlib.util
import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.table import Table, TableStyleInfo

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sync_oq_screens.py"
spec = importlib.util.spec_from_file_location("sync_oq_screens", SCRIPT)
so = importlib.util.module_from_spec(spec)
spec.loader.exec_module(so)

OLD_HEADERS = [
    "OQ ID", "Câu hỏi cần quyết định/xác minh", "Owner quyết định/trả lời", "Hạn", "Trạng thái", "Phản hồi",
    "Quyết định đã xác nhận", "Bằng chứng / nguồn xác nhận", "Critical với G1/Design?", "Nhóm", "Mức quyết định",
    "Nguồn / Artifact / ID liên quan", "Tác động nếu chưa giải quyết", "Phương án / Đề xuất",
    "Bối cảnh / Ghi chú xử lý", "Bên liên quan chịu trách nhiệm",
]
NEW_HEADERS = [OLD_HEADERS[0], "Màn hình"] + OLD_HEADERS[1:]
# Column index of each field in the new layout (1-based), matching the framework template.
COL = {name: index for index, name in enumerate(NEW_HEADERS, start=1)}


def oq_row(oq_id, screen=None, question=None, status=None):
    """A full 17-column row in the new layout. Only the given fields are filled."""
    row = [None] * len(NEW_HEADERS)
    row[0] = oq_id
    row[COL["Màn hình"] - 1] = screen
    row[COL["Câu hỏi cần quyết định/xác minh"] - 1] = question
    row[COL["Trạng thái"] - 1] = status
    return row


def write_srs(path: Path, screens: list[tuple]):
    wb = Workbook()
    ws = wb.active
    ws.title = "Danh sách màn hình"
    ws.append(["SRS title"])
    ws.append([])
    ws.append(["Menu", "Màn", "Screen ID", "Tên màn hình", "PIC"])
    for row in screens:
        ws.append(list(row))
    wb.save(path)


def write_workbook(path: Path, rows: list[list] | None = None, new_layout: bool = False):
    """Write the OQ register. Use the old 16-column layout unless new_layout is set.

    Rows must match the layout they are written in. The table mirrors the real workbook.
    """
    headers = NEW_HEADERS if new_layout else OLD_HEADERS
    wb = Workbook()
    ws = wb.active
    ws.title = "Open Questions"
    ws.append(headers)
    for row in rows or []:
        ws.append(row)
    last = f"{chr(ord('A') + len(headers) - 1)}{ws.max_row}"
    table = Table(displayName="OpenQuestions", ref=f"A1:{last}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(table)
    wb.create_sheet("Lịch sử thay đổi").append(["Ngày", "OQ ID", "Thay đổi", "Người cập nhật"])
    guide = wb.create_sheet("Hướng dẫn")
    guide.append(["Câu hỏi mở", "Stage 01"])
    guide.append(["Cách dùng", "Lọc bảng theo Owner, Trạng thái, Nhóm hoặc Critical."])
    guide.append(["Truy vết", "Đây là sổ câu hỏi mở duy nhất."])
    guide.append(["Dòng mẫu", "Thay OQ-0001."])
    wb.save(path)


def open_copy(path: Path):
    """Open a workbook from memory so no file handle is left open after the test reads it."""
    return load_workbook(io.BytesIO(path.read_bytes()))


class SyncOqScreensTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "fin-acc"
        self.inputs = self.project / "docs" / "inputs"
        self.inputs.mkdir(parents=True)
        self.workbook = self.project / so.WORKBOOK
        self.workbook.parent.mkdir(parents=True)
        self.srs = self.inputs / "SRS.xlsx"
        write_srs(self.srs, [
            ("1. Tổng quan", "1.1", "TCKT_1.1", "Tổng quan TCKT", "Nga"),
            ("3. Chính sách", "3.6", "TCKT_3.6", "Học phí niên chế (danh sách)", "Linh lớn"),
            ("3. Chính sách", "3.1", "TCKT_3.1", "Học phí tín chỉ (danh sách)", "Linh lớn"),
        ])

    def run_sync(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = so.main([str(self.project)])
        return code, out.getvalue(), err.getvalue()

    def test_inserts_screen_column_and_keeps_existing_oq_rows(self):
        write_workbook(self.workbook, [["OQ-0001", "Câu hỏi A", "PO", "2026-12-10", "ANSWERED", "Có"] + [None] * 10])
        code, out, _ = self.run_sync()
        self.assertEqual(code, 0)
        self.assertIn("thêm cột Màn hình", out)
        ws = open_copy(self.workbook)["Open Questions"]
        self.assertEqual(ws["B1"].value, "Màn hình")
        self.assertEqual(ws["A2"].value, "OQ-0001")
        self.assertEqual(ws["C2"].value, "Câu hỏi A")
        self.assertEqual(ws["D2"].value, "PO")
        self.assertEqual(ws["F2"].value, "ANSWERED")
        self.assertEqual(ws["G2"].value, "Có")
        self.assertIsNone(ws["B2"].value)

    def test_table_and_dropdowns_cover_the_shifted_columns(self):
        write_workbook(self.workbook)
        self.run_sync()
        ws = open_copy(self.workbook)["Open Questions"]
        table = ws.tables["OpenQuestions"]
        self.assertEqual(table.ref, "A1:Q1")
        self.assertEqual(len(table.tableColumns), 17)
        dv = {str(d.sqref): d.formula1 for d in ws.data_validations.dataValidation}
        self.assertEqual(dv["F2:F1048576"], '"OPEN,ANSWERED,ACCEPTED,CLOSED"')
        self.assertEqual(dv["J2:J1048576"], '"Yes,No"')
        self.assertEqual(dv["K2:K1048576"], '"A,B,C,D"')
        self.assertEqual(dv["L2:L1048576"], '"L3,L4"')
        self.assertEqual(dv["B2:B1048576"], "'Màn hình'!$A$2:$A$1000")

    def test_screen_list_comes_from_srs_in_register_order(self):
        write_workbook(self.workbook)
        self.run_sync()
        ws = open_copy(self.workbook)["Màn hình"]
        self.assertEqual([ws.cell(1, c).value for c in range(1, 7)],
                         ["Màn hình", "Mã màn", "Menu", "PIC", "Tổng OQ", "OQ đang OPEN"])
        self.assertEqual([ws.cell(r, 1).value for r in (2, 3, 4)],
                         ["1.1 Tổng quan TCKT", "3.6 Học phí niên chế (danh sách)", "3.1 Học phí tín chỉ (danh sách)"])
        self.assertEqual(ws["B3"].value, "3.6")

    def test_counts_are_formulas_over_the_screen_column(self):
        write_workbook(self.workbook, [oq_row("OQ-0001", "3.6 Học phí niên chế (danh sách)", "Câu A", "OPEN")],
                       new_layout=True)
        self.run_sync()
        ws = open_copy(self.workbook)["Màn hình"]
        self.assertEqual(ws["E3"].value, "=COUNTIF('Open Questions'!$B:$B,A3)")
        self.assertEqual(ws["F3"].value, "=COUNTIFS('Open Questions'!$B:$B,A3,'Open Questions'!$F:$F,\"OPEN\")")

    def test_guide_gets_one_screen_rule_and_is_idempotent(self):
        write_workbook(self.workbook)
        self.run_sync()
        self.run_sync()
        guide = open_copy(self.workbook)["Hướng dẫn"]
        labels = [guide.cell(r, 1).value for r in range(1, guide.max_row + 1)]
        self.assertEqual(labels.count("Màn hình"), 1)
        self.assertIn("Lọc bảng theo Màn hình, Owner", guide["B2"].value)

    def test_second_run_reports_layout_already_correct_and_keeps_rows(self):
        write_workbook(self.workbook, [["OQ-0001", "Câu A"] + [None] * 14])
        self.run_sync()
        code, out, _ = self.run_sync()
        self.assertEqual(code, 0)
        self.assertIn("đã đúng mẫu", out)
        ws = open_copy(self.workbook)["Open Questions"]
        self.assertEqual(ws["A2"].value, "OQ-0001")
        self.assertEqual(ws.max_row, 2)

    def test_unassigned_and_unknown_screens_are_reported(self):
        write_workbook(self.workbook, [
            oq_row("OQ-0001", None, "Chưa gán", "OPEN"),
            oq_row("OQ-0002", "9.9 Màn không có", "Màn lạ", "OPEN"),
            oq_row("OQ-0003", "3.6 Học phí niên chế (danh sách)", "Đã gán", "OPEN"),
        ], new_layout=True)
        _, out, err = self.run_sync()
        self.assertIn("chưa gán màn: 1", out)
        self.assertIn("dòng 3 ghi màn không có trong SRS: '9.9 Màn không có'", err)
        self.assertNotIn("3.6", err)

    def test_count_formula_matches_rows_by_screen(self):
        write_workbook(self.workbook, [
            oq_row("OQ-0001", "3.6 Học phí niên chế (danh sách)", "A", "OPEN"),
            oq_row("OQ-0002", "3.6 Học phí niên chế (danh sách)", "B", "ANSWERED"),
            oq_row("OQ-0003", "3.1 Học phí tín chỉ (danh sách)", "C", "OPEN"),
        ], new_layout=True)
        self.run_sync()
        ws = open_copy(self.workbook)["Open Questions"]
        self.assertEqual([ws.cell(r, COL["Màn hình"]).value for r in (2, 3, 4)],
                         ["3.6 Học phí niên chế (danh sách)"] * 2 + ["3.1 Học phí tín chỉ (danh sách)"])

    def test_missing_workbook_fails_without_writing(self):
        self.workbook.unlink(missing_ok=True)
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("init-project", err)
        self.assertFalse(self.workbook.exists())

    def test_open_lock_file_blocks_the_write(self):
        write_workbook(self.workbook)
        before = self.workbook.read_bytes()
        (self.workbook.parent / "~$open-questions.xlsx").write_bytes(b"lock")
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Đóng file", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_duplicate_screen_code_fails_without_writing(self):
        write_srs(self.srs, [
            ("3. Chính sách", "3.6", "A", "Màn một", "Nga"),
            ("3. Chính sách", "3.6", "B", "Màn hai", "Nga"),
        ])
        write_workbook(self.workbook)
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Mã màn 3.6 lặp lại", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_missing_register_sheet_fails_without_writing(self):
        wb = Workbook()
        wb.active.title = "Khác"
        wb.save(self.srs)
        write_workbook(self.workbook)
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Danh sách màn hình", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_two_srs_files_fail_without_writing(self):
        write_srs(self.inputs / "SRS_v2.xlsx", [("3. Chính sách", "3.6", "X", "Màn", "Nga")])
        write_workbook(self.workbook)
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Chỉ giữ một file", err)
        self.assertEqual(self.workbook.read_bytes(), before)
