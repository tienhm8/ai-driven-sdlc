import importlib.util
import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sync_oq_screens.py"
FRAMEWORK_TEMPLATE = ROOT / "framework/01-requirement-analysis/outputs/10-assumptions-constraints-risks/open-questions.xlsx"
spec = importlib.util.spec_from_file_location("sync_oq_screens", SCRIPT)
so = importlib.util.module_from_spec(spec)
spec.loader.exec_module(so)

# Mẫu hiện hành (16 cột), khai báo lại độc lập với script để test bắt được lệch mẫu.
CURRENT = [
    "OQ ID", "Màn hình", "Câu hỏi cần quyết định/xác minh", "Trả lời", "Quyết định đã xác nhận", "Hạn",
    "Trạng thái", "Phản hồi", "Bằng chứng / nguồn xác nhận", "Critical với G1/Design?", "Nhóm",
    "Mức quyết định", "Nguồn / Artifact / ID liên quan", "Tác động nếu chưa giải quyết",
    "Phương án / Đề xuất", "Bối cảnh / Ghi chú xử lý",
]
# Sổ trước khi có cột Màn hình (16 cột, còn cột Bên liên quan).
LEGACY = [
    "OQ ID", "Câu hỏi cần quyết định/xác minh", "Owner quyết định/trả lời", "Hạn", "Trạng thái", "Phản hồi",
    "Quyết định đã xác nhận", "Bằng chứng / nguồn xác nhận", "Critical với G1/Design?", "Nhóm", "Mức quyết định",
    "Nguồn / Artifact / ID liên quan", "Tác động nếu chưa giải quyết", "Phương án / Đề xuất",
    "Bối cảnh / Ghi chú xử lý", "Bên liên quan chịu trách nhiệm",
]
# Sổ đã có cột Màn hình nhưng còn tên cũ (17 cột), đúng trạng thái của projects/fin-acc.
SCREEN_OLD_NAMES = [LEGACY[0], "Màn hình"] + LEGACY[1:]


def row_of(headers, values):
    """A row in the given layout. Values are keyed by header name; fields not named stay empty."""
    unknown = set(values) - set(headers)
    if unknown:
        raise ValueError(f"không có trong layout: {sorted(unknown)}")
    return [values.get(header) for header in headers]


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


def write_workbook(path: Path, rows: list[list] | None = None, headers: list[str] = CURRENT):
    """Write the OQ register in the given layout. The table mirrors the real workbook."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Open Questions"
    ws.append(headers)
    for row in rows or []:
        ws.append(row)
    last = f"{get_column_letter(len(headers))}{ws.max_row}"
    table = Table(displayName="OpenQuestions", ref=f"A1:{last}")
    table.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
    ws.add_table(table)
    wb.create_sheet("Lịch sử thay đổi").append(["Ngày", "OQ ID", "Thay đổi", "Người cập nhật"])
    guide = wb.create_sheet("Hướng dẫn")
    guide.append(["Câu hỏi mở", "Stage 01"])
    guide.append(["Cách dùng", "Lọc bảng theo Owner, Trạng thái, Nhóm hoặc Critical."])
    guide.append(["Phản hồi và chốt", "Bên được giao điền Phản hồi."])
    guide.append(["Truy vết", "Đây là sổ câu hỏi mở duy nhất."])
    guide.append(["Dòng mẫu", "Thay OQ-0001."])
    wb.save(path)


def open_copy(path: Path):
    """Open a workbook from memory so no file handle is left open after the test reads it."""
    return load_workbook(io.BytesIO(path.read_bytes()))


def header_names(ws) -> list:
    return [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]


def record(ws, row: int) -> dict:
    """One row keyed by header name."""
    return {ws.cell(1, c).value: ws.cell(row, c).value for c in range(1, ws.max_column + 1)}


def guide_row(ws, label: str) -> int | None:
    for row in range(1, ws.max_row + 1):
        if ws.cell(row, 1).value == label:
            return row
    return None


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

    def test_legacy_layout_is_migrated_and_values_follow_their_headers(self):
        write_workbook(self.workbook, [row_of(LEGACY, {
            "OQ ID": "OQ-0001", "Câu hỏi cần quyết định/xác minh": "Câu hỏi A",
            "Owner quyết định/trả lời": "PO", "Hạn": "2026-12-10", "Trạng thái": "ANSWERED",
            "Quyết định đã xác nhận": "Quyết định X", "Bên liên quan chịu trách nhiệm": None,
        })], headers=LEGACY)
        code, out, _ = self.run_sync()
        self.assertEqual(code, 0)
        self.assertIn("chuyển sổ sang mẫu hiện hành", out)
        ws = open_copy(self.workbook)["Open Questions"]
        self.assertEqual(header_names(ws), CURRENT)
        rec = record(ws, 2)
        self.assertEqual(rec["OQ ID"], "OQ-0001")
        self.assertIsNone(rec["Màn hình"])
        self.assertEqual(rec["Câu hỏi cần quyết định/xác minh"], "Câu hỏi A")
        self.assertEqual(rec["Trả lời"], "PO")
        self.assertEqual(rec["Quyết định đã xác nhận"], "Quyết định X")
        self.assertEqual(rec["Hạn"], "2026-12-10")
        self.assertEqual(rec["Trạng thái"], "ANSWERED")
        self.assertEqual(ws.tables["OpenQuestions"].ref, "A1:P2")

    def test_screen_layout_with_old_names_keeps_screen_and_renames_owner(self):
        write_workbook(self.workbook, [row_of(SCREEN_OLD_NAMES, {
            "OQ ID": "OQ-0002", "Màn hình": "3.6 Học phí niên chế (danh sách)",
            "Owner quyết định/trả lời": "Linh", "Hạn": "2026-12-11", "Trạng thái": "OPEN",
        })], headers=SCREEN_OLD_NAMES)
        code, out, err = self.run_sync()
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        ws = open_copy(self.workbook)["Open Questions"]
        self.assertEqual(header_names(ws), CURRENT)
        rec = record(ws, 2)
        self.assertEqual(rec["Màn hình"], "3.6 Học phí niên chế (danh sách)")
        self.assertEqual(rec["Trả lời"], "Linh")
        self.assertEqual(rec["Hạn"], "2026-12-11")
        self.assertEqual(rec["Trạng thái"], "OPEN")
        self.assertNotIn("Bên liên quan chịu trách nhiệm", header_names(ws))

    def test_retired_column_with_data_blocks_the_write(self):
        write_workbook(self.workbook, [row_of(LEGACY, {
            "OQ ID": "OQ-0001", "Bên liên quan chịu trách nhiệm": "Ghi chú cũ",
        })], headers=LEGACY)
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Bên liên quan chịu trách nhiệm", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_unknown_column_blocks_the_write(self):
        write_workbook(self.workbook, headers=LEGACY + ["Cột lạ"])
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Cột lạ", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_missing_template_column_blocks_the_write(self):
        write_workbook(self.workbook, headers=[h for h in LEGACY if h != "Phản hồi"])
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Phản hồi", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_current_layout_is_kept_and_second_run_changes_no_oq_rows(self):
        write_workbook(self.workbook, [row_of(CURRENT, {"OQ ID": "OQ-0001", "Câu hỏi cần quyết định/xác minh": "Câu A",
                                                        "Trả lời": "PO", "Trạng thái": "ANSWERED"})])
        self.run_sync()
        code, out, _ = self.run_sync()
        self.assertEqual(code, 0)
        self.assertIn("đã đúng mẫu hiện hành", out)
        ws = open_copy(self.workbook)["Open Questions"]
        self.assertEqual(header_names(ws), CURRENT)
        self.assertEqual(ws.max_row, 2)
        rec = record(ws, 2)
        self.assertEqual(rec["OQ ID"], "OQ-0001")
        self.assertEqual(rec["Trả lời"], "PO")
        self.assertEqual(rec["Trạng thái"], "ANSWERED")

    def test_table_and_dropdowns_cover_the_template_columns(self):
        write_workbook(self.workbook, headers=LEGACY)
        self.run_sync()
        ws = open_copy(self.workbook)["Open Questions"]
        table = ws.tables["OpenQuestions"]
        self.assertEqual(table.ref, "A1:P1")
        self.assertEqual(len(table.tableColumns), 16)
        dv = {str(d.sqref): d.formula1 for d in ws.data_validations.dataValidation}
        self.assertEqual(dv["G2:G1048576"], '"OPEN,ANSWERED,ACCEPTED,CLOSED"')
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

    def test_counts_are_formulas_over_the_screen_and_status_columns(self):
        write_workbook(self.workbook, [row_of(CURRENT, {
            "OQ ID": "OQ-0001", "Màn hình": "3.6 Học phí niên chế (danh sách)", "Trạng thái": "OPEN",
        })])
        self.run_sync()
        ws = open_copy(self.workbook)["Màn hình"]
        self.assertEqual(ws["E3"].value, "=COUNTIF('Open Questions'!$B:$B,A3)")
        self.assertEqual(ws["F3"].value, "=COUNTIFS('Open Questions'!$B:$B,A3,'Open Questions'!$G:$G,\"OPEN\")")

    def test_guide_gets_each_rule_once_and_usage_follows_the_rename(self):
        write_workbook(self.workbook, headers=LEGACY)
        self.run_sync()
        self.run_sync()
        guide = open_copy(self.workbook)["Hướng dẫn"]
        labels = [guide.cell(r, 1).value for r in range(1, guide.max_row + 1)]
        self.assertEqual(labels.count("Màn hình"), 1)
        self.assertEqual(labels.count("Trả lời và TODO"), 1)
        self.assertEqual(labels.index("Trả lời và TODO"), labels.index("Phản hồi và chốt") + 1)
        usage = guide.cell(guide_row(guide, "Cách dùng"), 2).value
        self.assertIn("Lọc bảng theo Màn hình, Trả lời, Trạng thái", usage)
        self.assertNotIn("Owner", usage)
        self.assertIn("TODO(OQ-xxxx)", guide.cell(guide_row(guide, "Trả lời và TODO"), 2).value)

    def test_guide_without_anchor_row_fails_without_writing(self):
        write_workbook(self.workbook)
        wb = load_workbook(self.workbook)
        wb["Hướng dẫn"].delete_rows(guide_row(wb["Hướng dẫn"], "Phản hồi và chốt"))
        wb.save(self.workbook)
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Phản hồi và chốt", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_unassigned_and_unknown_screens_are_reported(self):
        write_workbook(self.workbook, [
            row_of(CURRENT, {"OQ ID": "OQ-0001", "Câu hỏi cần quyết định/xác minh": "Chưa gán", "Trạng thái": "OPEN"}),
            row_of(CURRENT, {"OQ ID": "OQ-0002", "Màn hình": "9.9 Màn không có", "Trạng thái": "OPEN"}),
            row_of(CURRENT, {"OQ ID": "OQ-0003", "Màn hình": "3.6 Học phí niên chế (danh sách)", "Trạng thái": "OPEN"}),
        ])
        _, out, err = self.run_sync()
        self.assertIn("chưa gán màn: 1", out)
        self.assertIn("dòng 3 ghi màn không có trong SRS: '9.9 Màn không có'", err)
        self.assertNotIn("3.6", err)

    def test_rows_keep_their_screen_value(self):
        write_workbook(self.workbook, [
            row_of(CURRENT, {"OQ ID": "OQ-0001", "Màn hình": "3.6 Học phí niên chế (danh sách)"}),
            row_of(CURRENT, {"OQ ID": "OQ-0002", "Màn hình": "3.6 Học phí niên chế (danh sách)"}),
            row_of(CURRENT, {"OQ ID": "OQ-0003", "Màn hình": "3.1 Học phí tín chỉ (danh sách)"}),
        ])
        self.run_sync()
        ws = open_copy(self.workbook)["Open Questions"]
        self.assertEqual([ws.cell(r, 2).value for r in (2, 3, 4)],
                         ["3.6 Học phí niên chế (danh sách)"] * 2 + ["3.1 Học phí tín chỉ (danh sách)"])

    def test_missing_workbook_fails_without_writing(self):
        self.workbook.unlink(missing_ok=True)
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("init-project", err)
        self.assertFalse(self.workbook.exists())

    def test_open_lock_file_blocks_the_write(self):
        write_workbook(self.workbook, headers=LEGACY)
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
        write_workbook(self.workbook, headers=LEGACY)
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Mã màn 3.6 lặp lại", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_missing_register_sheet_fails_without_writing(self):
        wb = Workbook()
        wb.active.title = "Khác"
        wb.save(self.srs)
        write_workbook(self.workbook, headers=LEGACY)
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Danh sách màn hình", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_two_srs_files_fail_without_writing(self):
        write_srs(self.inputs / "SRS_v2.xlsx", [("3. Chính sách", "3.6", "X", "Màn", "Nga")])
        write_workbook(self.workbook, headers=LEGACY)
        before = self.workbook.read_bytes()
        code, _, err = self.run_sync()
        self.assertEqual(code, 1)
        self.assertIn("Chỉ giữ một file", err)
        self.assertEqual(self.workbook.read_bytes(), before)

    def test_script_template_matches_framework_workbook(self):
        ws = open_copy(FRAMEWORK_TEMPLATE)["Open Questions"]
        self.assertEqual(header_names(ws), so.TEMPLATE_HEADERS)
        self.assertEqual(header_names(ws), CURRENT)
        widths = [ws.column_dimensions[get_column_letter(c)].width for c in range(1, len(CURRENT) + 1)]
        self.assertEqual(widths, so.TEMPLATE_WIDTHS)

    def test_framework_guide_has_the_rules_the_script_adds(self):
        guide = open_copy(FRAMEWORK_TEMPLATE)["Hướng dẫn"]
        for label, _, _ in so.GUIDE_RULES:
            self.assertIsNotNone(guide_row(guide, label), label)
