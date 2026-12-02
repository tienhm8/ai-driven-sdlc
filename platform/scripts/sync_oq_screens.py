#!/usr/bin/env python3
"""Đưa sổ câu hỏi mở của project về mẫu hiện hành và làm mới danh sách màn theo SRS.

Với ``<project>/docs/01-requirement-analysis/outputs/10-assumptions-constraints-risks/open-questions.xlsx``:
- đưa sheet ``Open Questions`` về mẫu hiện hành (16 cột). Cột được ghép theo tên, giá trị đi cùng tên cột: thêm
  ``Màn hình`` ngay sau ``OQ ID``, đổi ``Owner quyết định/trả lời`` thành ``Trả lời``, đặt ``Quyết định đã xác nhận``
  ngay sau ``Trả lời``. Cột ``Bên liên quan chịu trách nhiệm`` chỉ được bỏ khi trống;
- cột lạ, hoặc cột cần bỏ còn dữ liệu, làm script dừng trước khi ghi;
- thêm quy tắc ``Trả lời và TODO`` và ``Màn hình`` vào sheet ``Hướng dẫn`` nếu chưa có;
- làm mới danh sách màn trong sheet ``Màn hình`` từ sheet ``Danh sách màn hình`` của file SRS duy nhất trong ``docs/inputs``.
  Cột E–F của sheet ``Màn hình`` là công thức đếm OQ theo màn.

Không đổi nội dung dòng OQ, trạng thái, quyết định hay sheet lịch sử, và không ghi file nào khác.

Usage:
    python3 platform/scripts/sync_oq_screens.py projects/<project-id>
"""

import argparse
from copy import copy
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from typing import NamedTuple
import zipfile

from openpyxl import load_workbook
from openpyxl.styles import Alignment
from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.filters import AutoFilter

INPUTS_DIR = Path("docs/inputs")
WORKBOOK = Path("docs/01-requirement-analysis/outputs/10-assumptions-constraints-risks/open-questions.xlsx")
QUESTIONS_SHEET = "Open Questions"
SCREENS_SHEET = "Màn hình"
GUIDE_SHEET = "Hướng dẫn"
TABLE_NAME = "OpenQuestions"
SRS_REGISTER_SHEET = "Danh sách màn hình"
IGNORED_PREFIXES = ("~$", ".~lock")
SCREEN_CODE = re.compile(r"\d+\.\d+")
ID_COLUMN = "OQ ID"
SCREEN_COLUMN = "Màn hình"
STATUS_COLUMN = "Trạng thái"
# Mẫu hiện hành của sheet Open Questions: (tên cột, độ rộng), theo thứ tự cột. Phải khớp framework template.
TEMPLATE = [
    (ID_COLUMN, 14),
    (SCREEN_COLUMN, 34),
    ("Câu hỏi cần quyết định/xác minh", 56),
    ("Trả lời", 24),
    ("Quyết định đã xác nhận", 40),
    ("Hạn", 22),
    (STATUS_COLUMN, 17),
    ("Phản hồi", 44),
    ("Bằng chứng / nguồn xác nhận", 40),
    ("Critical với G1/Design?", 19),
    ("Nhóm", 10),
    ("Mức quyết định", 15),
    ("Nguồn / Artifact / ID liên quan", 37),
    ("Tác động nếu chưa giải quyết", 34),
    ("Phương án / Đề xuất", 54),
    ("Bối cảnh / Ghi chú xử lý", 56),
]
TEMPLATE_HEADERS = [header for header, _ in TEMPLATE]
TEMPLATE_WIDTHS = [width for _, width in TEMPLATE]
RENAMED_COLUMNS = {"Owner quyết định/trả lời": "Trả lời"}  # tên cũ -> tên trong mẫu; giá trị giữ nguyên
RETIRED_COLUMNS = ("Bên liên quan chịu trách nhiệm",)  # không còn trong mẫu; chỉ bỏ khi không có dữ liệu
DROPDOWNS = {  # header -> list source, as in the framework template
    STATUS_COLUMN: '"OPEN,ANSWERED,ACCEPTED,CLOSED"',
    "Critical với G1/Design?": '"Yes,No"',
    "Nhóm": '"A,B,C,D"',
    "Mức quyết định": '"L3,L4"',
}
SCREEN_HEADERS = ["Màn hình", "Mã màn", "Menu", "PIC", "Tổng OQ", "OQ đang OPEN"]
SCREEN_WIDTHS = [40, 10, 28, 14, 12, 16]
GUIDE_USAGE_RENAMES = (  # mục "Cách dùng": bộ lọc theo Owner đổi thành theo Trả lời
    ("Lọc bảng theo Owner,", "Lọc bảng theo Màn hình, Trả lời,"),
    ("Lọc bảng theo Màn hình, Owner,", "Lọc bảng theo Màn hình, Trả lời,"),
)
GUIDE_RULES = (  # (nhãn, nội dung, chèn sau mục): thêm một lần, chạy lại không lặp
    (
        "Trả lời và TODO",
        "Chỉ nhận OQ làm task khi cột Trả lời đã có câu trả lời phù hợp. "
        "Khi áp dụng cột Trả lời vào code, thêm comment TODO(OQ-xxxx) với OQ ID tương ứng tại chỗ sửa. "
        "Khi sửa đổi được thực hiện, xóa comment TODO(OQ-xxxx) đó.",
        "Phản hồi và chốt",
    ),
    (
        "Màn hình",
        "Mỗi OQ thuộc một màn: chọn trong cột Màn hình, danh sách lấy từ sheet Màn hình. Câu hỏi liên quan nhiều màn "
        "thì chọn màn chính và ghi các màn còn lại trong Bối cảnh. Sheet Màn hình do "
        "platform/scripts/sync_oq_screens.py làm mới từ SRS; không sửa tay các cột danh sách.",
        "Truy vết",
    ),
)


class SyncError(Exception):
    """The workbook or SRS cannot be synced; the message is shown to the user."""

def clean(value) -> str:
    return "" if value is None else " ".join(str(value).split())

def find_srs(inputs: Path) -> Path:
    if not inputs.is_dir():
        raise SyncError(f"Không tìm thấy thư mục đầu vào: {inputs}")
    files = sorted(
        path for path in inputs.iterdir()
        if path.is_file() and path.suffix.lower() == ".xlsx" and not path.name.startswith(IGNORED_PREFIXES)
    )
    if not files:
        raise SyncError(f"Thiếu file SRS (.xlsx) trong {inputs}")
    if len(files) > 1:
        raise SyncError(f"Có nhiều file SRS trong {inputs}: {', '.join(p.name for p in files)}. Chỉ giữ một file.")
    return files[0]

def read_srs_screens(srs: Path) -> list[dict]:
    """Return the screens of the SRS register in register order: code, label, menu and PIC."""
    try:
        with srs.open("rb") as stream:
            wb = load_workbook(stream, read_only=True, data_only=True)
            try:
                if SRS_REGISTER_SHEET not in wb.sheetnames:
                    raise SyncError(f"SRS {srs.name} không có sheet '{SRS_REGISTER_SHEET}'")
                rows = [tuple(row) for row in wb[SRS_REGISTER_SHEET].iter_rows(values_only=True)]
            finally:
                wb.close()
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, InvalidFileException) as exc:
        raise SyncError(f"Không đọc được SRS {srs.name}: {exc}") from exc

    header_index = next(
        (i for i, row in enumerate(rows) if "Màn" in row and "Tên màn hình" in row),
        None,
    )
    if header_index is None:
        raise SyncError(f"Sheet '{SRS_REGISTER_SHEET}' không có dòng tiêu đề 'Màn' và 'Tên màn hình'")
    header = rows[header_index]
    code_col = header.index("Màn")
    name_col = header.index("Tên màn hình")
    menu_col = header.index("Menu") if "Menu" in header else None
    pic_col = header.index("PIC") if "PIC" in header else None

    screens, codes = [], set()
    for number, row in enumerate(rows[header_index + 1:], start=header_index + 2):
        code, name = clean(row[code_col]), clean(row[name_col])
        if not code and not name:
            continue
        if not code or not name:
            raise SyncError(f"Dòng {number} của '{SRS_REGISTER_SHEET}' thiếu mã màn hoặc tên màn hình")
        # A code stored as a number can lose a trailing zero (3.10 -> 3.1); that case cannot be detected here.
        if not SCREEN_CODE.fullmatch(code):
            raise SyncError(f"Dòng {number}: mã màn '{code}' không đúng dạng số.số")
        if code in codes:
            raise SyncError(f"Mã màn {code} lặp lại ở dòng {number} của '{SRS_REGISTER_SHEET}'")
        codes.add(code)
        screens.append({
            "code": code,
            "label": f"{code} {name}",
            "menu": clean(row[menu_col]) if menu_col is not None else "",
            "pic": clean(row[pic_col]) if pic_col is not None else "",
        })
    if not screens:
        raise SyncError(f"Không có màn hình nào trong '{SRS_REGISTER_SHEET}'")
    return screens

def header_letters(ws) -> dict[str, str]:
    return {
        ws.cell(1, col).value: get_column_letter(col)
        for col in range(1, ws.max_column + 1)
        if ws.cell(1, col).value
    }

def header_names(ws) -> list:
    """Header row without trailing empty cells."""
    names = [ws.cell(1, col).value for col in range(1, ws.max_column + 1)]
    while names and names[-1] is None:
        names.pop()
    return names

def first_data_row(ws, col: int) -> int | None:
    """First row below the header that holds a value in this column, or None."""
    for row in range(2, ws.max_row + 1):
        if ws.cell(row, col).value not in (None, ""):
            return row
    return None

def migrate_columns(ws):
    """Reorder the sheet to TEMPLATE_HEADERS by header name, so every value stays under its own header.

    Checks everything before touching a cell: an unknown column, or a retired column that still holds data,
    raises SyncError and leaves the sheet as it was.
    """
    old_max = ws.max_column
    sources: dict[str, int] = {}  # template header -> column index in the old layout
    seen: set[str] = set()
    for col in range(1, old_max + 1):
        raw = ws.cell(1, col).value
        if raw is None:
            row = first_data_row(ws, col)
            if row is not None:
                raise SyncError(f"Cột {get_column_letter(col)} không có tên nhưng có dữ liệu ở dòng {row}.")
            continue
        name = RENAMED_COLUMNS.get(raw, raw)
        if name in seen:
            raise SyncError(f"Sheet {QUESTIONS_SHEET} có hai cột cùng tên '{name}'.")
        seen.add(name)
        if name in TEMPLATE_HEADERS:
            sources[name] = col
        elif name in RETIRED_COLUMNS:
            row = first_data_row(ws, col)
            if row is not None:
                raise SyncError(
                    f"Cột '{raw}' không còn trong mẫu nhưng còn dữ liệu ở dòng {row}. "
                    "Chuyển dữ liệu sang cột khác rồi chạy lại."
                )
        else:
            raise SyncError(f"Cột '{raw}' không có trong mẫu hiện hành. Script không tự bỏ cột lạ; đối chiếu rồi chạy lại.")
    missing = [header for header in TEMPLATE_HEADERS if header not in sources and header != SCREEN_COLUMN]
    if missing:
        raise SyncError(f"Sheet {QUESTIONS_SHEET} thiếu cột theo mẫu: {', '.join(missing)}.")

    snapshot = []  # per row: (value, style) for each template column, in template order
    for row in range(1, ws.max_row + 1):
        cells = []
        for header in TEMPLATE_HEADERS:
            if header in sources:
                source = ws.cell(row, sources[header])
                cells.append((source.value, copy(source._style)))
            else:
                cells.append((None, None))
        snapshot.append(cells)
    for row, cells in enumerate(snapshot, start=1):
        id_style = cells[0][1]  # the new screen column takes the style of the OQ ID column
        for col, (value, style) in enumerate(cells, start=1):
            cell = ws.cell(row, col)
            cell.value = value
            cell._style = copy(style if style is not None else id_style)
    for col, header in enumerate(TEMPLATE_HEADERS, start=1):
        ws.cell(1, col).value = header  # the header row carries template names, not the old ones
    if old_max > len(TEMPLATE_HEADERS):
        ws.delete_cols(len(TEMPLATE_HEADERS) + 1, old_max - len(TEMPLATE_HEADERS))

    for col, width in enumerate(TEMPLATE_WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for letter in list(ws.column_dimensions.keys()):
        if column_index_from_string(letter) > len(TEMPLATE_HEADERS):
            del ws.column_dimensions[letter]
    ws.freeze_panes = "C2"

    table = ws.tables.get(TABLE_NAME)
    if table is not None:
        ref = f"A1:{get_column_letter(len(TEMPLATE_HEADERS))}{ws.max_row}"
        table.ref = ref
        table.autoFilter = AutoFilter(ref=ref)
        table.tableColumns = []  # openpyxl rebuilds the column names from the header row on save

def ensure_layout(wb) -> bool:
    """Bring the workbook to the template layout. Each step is idempotent, so a partial earlier run is completed.

    Return True when this call changed the column order or names.
    """
    ws = wb[QUESTIONS_SHEET]
    if ws.cell(1, 1).value != ID_COLUMN:
        raise SyncError(f"Sheet {QUESTIONS_SHEET} không đúng mẫu: cột A không phải {ID_COLUMN}")
    migrated = header_names(ws) != TEMPLATE_HEADERS
    if migrated:
        migrate_columns(ws)

    letters = header_letters(ws)
    ws.data_validations.dataValidation = []
    for header, formula in DROPDOWNS.items():
        dv = DataValidation(type="list", formula1=formula, allow_blank=False, showErrorMessage=True)
        dv.add(f"{letters[header]}2:{letters[header]}1048576")
        ws.add_data_validation(dv)
    screen_dv = DataValidation(
        type="list",
        formula1=f"'{SCREENS_SHEET}'!$A$2:$A$1000",
        allow_blank=True,
        showErrorMessage=True,
        errorStyle="warning",
        errorTitle="Màn không có trong danh sách",
        error="Chọn màn trong sheet Màn hình. Nếu câu hỏi liên quan nhiều màn, chọn màn chính và ghi các màn còn lại ở Bối cảnh.",
    )
    screen_dv.add("B2:B1048576")
    ws.add_data_validation(screen_dv)

    if SCREENS_SHEET not in wb.sheetnames:
        screens_ws = wb.create_sheet(SCREENS_SHEET, 1)
        for index, (header, width) in enumerate(zip(SCREEN_HEADERS, SCREEN_WIDTHS), start=1):
            cell = screens_ws.cell(1, index, header)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            screens_ws.column_dimensions[get_column_letter(index)].width = width
        screens_ws.freeze_panes = "B2"

    update_guide(wb)
    return migrated

def update_guide(wb):
    if GUIDE_SHEET not in wb.sheetnames:
        raise SyncError(f"Sổ thiếu sheet {GUIDE_SHEET}")
    ws = wb[GUIDE_SHEET]
    labels = {ws.cell(row, 1).value: row for row in range(1, ws.max_row + 1)}
    if "Cách dùng" in labels:
        cell = ws.cell(labels["Cách dùng"], 2)
        original = cell.value or ""
        text = original
        for old, new in GUIDE_USAGE_RENAMES:
            text = text.replace(old, new)
        if text != original:
            cell.value = text
    for label, text, after in GUIDE_RULES:
        add_guide_rule(ws, label, text, after)

def add_guide_rule(ws, label: str, text: str, after: str):
    labels = {ws.cell(row, 1).value: row for row in range(1, ws.max_row + 1)}
    if label in labels:
        return
    if after not in labels:
        raise SyncError(f"Sheet {GUIDE_SHEET} không có mục '{after}' để chèn quy tắc '{label}'")
    row = labels[after] + 1
    ws.insert_rows(row)
    for col, value in enumerate((label, text), start=1):
        cell = ws.cell(row, col, value)
        cell._style = copy(ws.cell(row - 1, col)._style)

def refresh_screens(wb, screens: list[dict]) -> tuple[list[tuple[int, str]], int]:
    """Rewrite the screen list and count formulas. Return OQ rows with an unknown screen, and the number unassigned."""
    ws = wb[SCREENS_SHEET]
    questions = wb[QUESTIONS_SHEET]
    letters = header_letters(questions)
    screen_letter = letters[SCREEN_COLUMN]
    status_letter = letters[STATUS_COLUMN]

    for row in ws.iter_rows(min_row=2, max_row=max(ws.max_row, 2), max_col=len(SCREEN_HEADERS)):
        for cell in row:
            cell.value = None
    for number, screen in enumerate(screens, start=2):
        ws.cell(number, 1, screen["label"])
        ws.cell(number, 2, screen["code"])
        ws.cell(number, 3, screen["menu"])
        ws.cell(number, 4, screen["pic"])
        ws.cell(number, 5, f"=COUNTIF('{QUESTIONS_SHEET}'!${screen_letter}:${screen_letter},A{number})")
        ws.cell(
            number, 6,
            f"=COUNTIFS('{QUESTIONS_SHEET}'!${screen_letter}:${screen_letter},A{number},"
            f"'{QUESTIONS_SHEET}'!${status_letter}:${status_letter},\"OPEN\")",
        )
    ws.auto_filter.ref = f"A1:F{len(screens) + 1}"

    known = {screen["label"] for screen in screens}
    screen_index = questions[f"{screen_letter}1"].column
    unknown, unassigned = [], 0
    for row in range(2, questions.max_row + 1):
        if not questions.cell(row, 1).value:
            continue
        value = clean(questions.cell(row, screen_index).value)
        if not value:
            unassigned += 1
        elif value not in known:
            unknown.append((row, value))
    return unknown, unassigned

def save_atomic(wb, target: Path):
    """Write to a temporary file and replace the target, keeping its permissions."""
    fd, temporary = tempfile.mkstemp(dir=target.parent, prefix=".oq-", suffix=".xlsx")
    os.close(fd)
    try:
        wb.save(temporary)
        shutil.copymode(target, temporary)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise

class Refresh(NamedTuple):
    srs_name: str
    screen_count: int
    migrated: bool
    unassigned: int
    unknown: list[tuple[int, str]]  # (row, value) of OQ rows that name a screen missing from the SRS

def refresh_project(project_dir: Path) -> Refresh:
    """Bring the project's OQ workbook to the template layout and refresh its screen list from the SRS.

    Writes only the workbook, and only after every check has passed. OQ content is never edited.
    """
    workbook = project_dir / WORKBOOK
    srs = find_srs(project_dir / INPUTS_DIR)
    if not workbook.is_file():
        raise SyncError(f"Không tìm thấy sổ câu hỏi mở: {workbook}. Chạy init-project trước.")
    lock = workbook.with_name("~$" + workbook.name)
    if lock.exists():
        raise SyncError(f"Sổ đang mở trong Excel ({lock.name}). Đóng file rồi chạy lại.")

    screens = read_srs_screens(srs)
    try:
        # Passing the file object (not the path) lets the handle close with the workbook.
        with workbook.open("rb") as stream:
            wb = load_workbook(stream)
    except (OSError, ValueError, InvalidFileException, zipfile.BadZipFile) as exc:
        raise SyncError(f"Không đọc được sổ {workbook.name}: {exc}") from exc
    try:
        migrated = ensure_layout(wb)
        unknown, unassigned = refresh_screens(wb, screens)
        save_atomic(wb, workbook)
    finally:
        wb.close()
    return Refresh(srs.name, len(screens), migrated, unassigned, unknown)

def sync(project_dir: Path) -> int:
    result = refresh_project(project_dir)
    print(f"[LAYOUT] {'chuyển sổ sang mẫu hiện hành' if result.migrated else 'đã đúng mẫu hiện hành'}")
    print(f"[MÀN] {result.screen_count} màn từ {result.srs_name} -> {project_dir / WORKBOOK}")
    print(f"[OQ] chưa gán màn: {result.unassigned}")
    for row, value in result.unknown:
        print(f"warning: dòng {row} ghi màn không có trong SRS: '{value}'", file=sys.stderr)
    return 0

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project_dir", type=Path, help="Thư mục project, ví dụ projects/fin-acc")
    args = parser.parse_args(argv)
    try:
        return sync(args.project_dir)
    except SyncError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
