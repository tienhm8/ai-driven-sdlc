#!/usr/bin/env python3
"""Sync a project's SRS workbook into raw Markdown files.

Reads ``<project>/docs/inputs``:
- exactly one ``.xlsx`` SRS (required): every sheet becomes one ``.md`` file in
  ``docs/inputs/srs_raw/``, named by the convention in the SRS input guide;
- at most one ``.html`` prototype (optional): read in full and reported. No
  per-screen output is generated.

Existing ``srs_raw`` files with the same name are overwritten. Files left over
from sheets that no longer exist are not deleted.

Usage:
    python3 platform/scripts/sync_srs.py projects/<project-id>
"""

import argparse
from datetime import datetime
from pathlib import Path
import re
import sys
import unicodedata
import zipfile

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

INPUTS_DIR = Path("docs/inputs")
SRS_RAW_DIR = INPUTS_DIR / "srs_raw"
SCREEN_SHEET = re.compile(r"^(\d+\.\d+)[\s\-–]+(.+)$")
# Shared sheets whose content is reference data get the ref_ prefix; others get 00_.
REF_KEYWORDS = ("danh mục", "nguồn dữ liệu", "dữ liệu")
IGNORED_PREFIXES = ("~$", ".~lock")


class SyncError(Exception):
    """The inputs cannot be synced; the message is shown to the user."""


def slugify(text: str) -> str:
    # Drop a parenthetical note, including an unclosed one: Excel truncates sheet names at 31 characters.
    text = re.sub(r"\(.*$", "", text)
    text = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    ascii_text = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")


def output_name(sheet_title: str) -> str:
    """Return the raw file name for one sheet, e.g. ``scr_3.6_hoc_phi_nien_che_raw.md``."""
    match = SCREEN_SHEET.match(sheet_title.strip())
    if match:
        code, title = match.groups()
        return f"scr_{code}_{slugify(title) or 'screen'}_raw.md"
    slug = slugify(sheet_title) or "sheet"
    prefix = "ref" if any(keyword in sheet_title.lower() for keyword in REF_KEYWORDS) else "00"
    return f"{prefix}_{slug}_raw.md"


def cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, datetime):
        value = value.strftime("%d/%m/%Y")
    return str(value).replace("\r\n", "\n").replace("\r", "\n").strip()


def render_sheet(ws, source_name: str) -> str:
    lines = [
        f"<!-- Nguồn: {source_name} · sheet: {ws.title} · sinh bởi platform/scripts/sync_srs.py, không sửa tay -->",
        "",
        f"# {ws.title}",
    ]
    for row_no, row in enumerate(ws.iter_rows(values_only=True), start=1):
        cells = []
        for col_no, value in enumerate(row, start=1):
            text = cell_text(value)
            if text:
                cells.append((get_column_letter(col_no), text))
        if not cells:
            continue
        lines += ["", f"## Dòng {row_no}"]
        for column, text in cells:
            first, *rest = text.split("\n")
            lines.append(f"- [{column}] {first}")
            lines += [f"  {line}" if line else "" for line in rest]
    return "\n".join(lines) + "\n"


def discover(folder: Path, suffix: str) -> list[Path]:
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file()
        and path.suffix.lower() == suffix
        and not path.name.startswith(IGNORED_PREFIXES)
    )


def build_srs_outputs(srs: Path) -> dict[str, str]:
    """Render every sheet to memory first, so a bad workbook writes nothing."""
    outputs: dict[str, str] = {}
    workbook = load_workbook(srs, read_only=True, data_only=True)
    try:
        for ws in workbook.worksheets:
            name = output_name(ws.title)
            if name in outputs:
                raise SyncError(f"Hai sheet cùng sinh ra {name}; đổi tên một trong hai sheet")
            outputs[name] = render_sheet(ws, srs.name)
    finally:
        workbook.close()
    return outputs


def sync(project_dir: Path) -> int:
    inputs = project_dir / INPUTS_DIR
    if not inputs.is_dir():
        raise SyncError(f"Không tìm thấy thư mục đầu vào: {inputs}")

    srs_files = discover(inputs, ".xlsx")
    if not srs_files:
        raise SyncError(f"Thiếu file SRS (.xlsx) bắt buộc trong {inputs}")
    if len(srs_files) > 1:
        names = ", ".join(path.name for path in srs_files)
        raise SyncError(f"Có nhiều file SRS trong {inputs}: {names}. Chỉ giữ một file.")
    srs = srs_files[0]

    html_files = discover(inputs, ".html")
    if len(html_files) > 1:
        names = ", ".join(path.name for path in html_files)
        raise SyncError(f"Có nhiều file prototype trong {inputs}: {names}. Chỉ giữ một file.")

    try:
        outputs = build_srs_outputs(srs)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, InvalidFileException) as exc:
        raise SyncError(f"Không đọc được SRS {srs.name}: {exc}") from exc

    srs_raw = project_dir / SRS_RAW_DIR
    srs_raw.mkdir(parents=True, exist_ok=True)
    for name, content in outputs.items():
        target = srs_raw / name
        status = "OVERWRITE" if target.exists() else "CREATE"
        target.write_text(content, encoding="utf-8")
        print(f"[{status}] {target}")
    print(f"[SRS] {len(outputs)} sheet -> {srs_raw}")

    if html_files:
        prototype = html_files[0]
        try:
            html = prototype.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise SyncError(f"Không đọc được prototype {prototype.name}: {exc}") from exc
        print(f"[PROTOTYPE] {prototype.name}: đọc nguyên file, {len(html)} ký tự, không tạo output theo màn")
    else:
        print("[PROTOTYPE] không có file .html trong docs/inputs, bỏ qua")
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
