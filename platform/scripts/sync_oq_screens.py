#!/usr/bin/env python3
"""Sắp sổ câu hỏi mở của project theo màn hình trong SRS.

Với ``<project>/docs/01-requirement-analysis/outputs/10-assumptions-constraints-risks/open-questions.xlsx``:
- đảm bảo có cột ``Màn hình`` ngay sau ``OQ ID`` và sheet ``Màn hình``. Dòng OQ hiện có được giữ nguyên, chỉ dịch sang phải;
- làm mới danh sách màn trong sheet ``Màn hình`` từ sheet ``Danh sách màn hình`` của file SRS duy nhất trong ``docs/inputs``.
  Cột E–F của sheet ``Màn hình`` là công thức đếm OQ theo màn.

Không sửa dòng OQ, lịch sử, trạng thái hay quyết định, và không ghi file nào khác.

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
from openpyxl.utils import get_column_letter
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
COLUMN_WIDTHS = [14, 34, 56, 24, 22, 17, 44, 40, 40, 19, 10, 15, 37, 34, 54, 56, 26]  # layout after the screen column
DROPDOWNS = {  # header -> list source, as in the framework template
    STATUS_COLUMN: '"OPEN,ANSWERED,ACCEPTED,CLOSED"',
    "Critical với G1/Design?": '"Yes,No"',
    "Nhóm": '"A,B,C,D"',
    "Mức quyết định": '"L3,L4"',
}
SCREEN_HEADERS = ["Màn hình", "Mã màn", "Menu", "PIC", "Tổng OQ", "OQ đang OPEN"]
SCREEN_WIDTHS = [40, 10, 28, 14, 12, 16]
GUIDE_RULE = (
    "Màn hình",
    "Mỗi OQ thuộc một màn: chọn trong cột Màn hình, danh sách lấy từ sheet Màn hình. Câu hỏi liên quan nhiều màn "
    "thì chọn màn chính và ghi các màn còn lại trong Bối cảnh. Sheet Màn hình do "
    "platform/scripts/sync_oq_screens.py làm mới từ SRS; không sửa tay các cột danh sách.",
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


def ensure_layout(wb) -> bool:
    """Bring the workbook to the screen layout. Each step is idempotent, so a partial earlier run is completed.

    Return True when the screen column was inserted by this call.
    """
    ws = wb[QUESTIONS_SHEET]
    if ws.cell(1, 1).value != ID_COLUMN:
        raise SyncError(f"Sheet {QUESTIONS_SHEET} không đúng mẫu: cột A không phải {ID_COLUMN}")
    inserted = ws.cell(1, 2).value != SCREEN_COLUMN
    if inserted:
        insert_screen_column(ws)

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
    return inserted


def insert_screen_column(ws):
    ws.insert_cols(2)
    if ws.max_column != len(COLUMN_WIDTHS):
        raise SyncError(f"Sheet {QUESTIONS_SHEET} có {ws.max_column} cột, không khớp mẫu {len(COLUMN_WIDTHS)} cột")
    for row in range(1, ws.max_row + 1):
        ws.cell(row, 2)._style = copy(ws.cell(row, 1)._style)
    ws.cell(1, 2).value = SCREEN_COLUMN
    for index, width in enumerate(COLUMN_WIDTHS, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width
    ws.freeze_panes = "C2"

    table = ws.tables.get(TABLE_NAME)
    if table is not None:
        ref = f"A1:{get_column_letter(ws.max_column)}{ws.max_row}"
        table.ref = ref
        table.autoFilter = AutoFilter(ref=ref)
        table.tableColumns = []  # openpyxl rebuilds the column names from the header row on save


def update_guide(wb):
    if GUIDE_SHEET not in wb.sheetnames:
        raise SyncError(f"Sổ thiếu sheet {GUIDE_SHEET}")
    ws = wb[GUIDE_SHEET]
    labels = {ws.cell(row, 1).value: row for row in range(1, ws.max_row + 1)}
    if GUIDE_RULE[0] in labels:
        return
    if "Cách dùng" in labels:
        cell = ws.cell(labels["Cách dùng"], 2)
        cell.value = (cell.value or "").replace("Lọc bảng theo Owner,", "Lọc bảng theo Màn hình, Owner,", 1)
    if "Truy vết" not in labels:
        raise SyncError(f"Sheet {GUIDE_SHEET} không có mục 'Truy vết' để chèn quy tắc màn hình")
    row = labels["Truy vết"] + 1
    ws.insert_rows(row)
    for col, text in enumerate(GUIDE_RULE, start=1):
        cell = ws.cell(row, col, text)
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
    """Bring the project's OQ workbook to the screen layout and refresh its screen list from the SRS.

    Writes only the workbook, and only after every check has passed. OQ rows are never edited.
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
    print(f"[LAYOUT] {'thêm cột Màn hình và sheet Màn hình' if result.migrated else 'đã đúng mẫu theo màn'}")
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
