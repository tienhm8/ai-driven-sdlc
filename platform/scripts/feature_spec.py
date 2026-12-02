#!/usr/bin/env python3
"""Lập feature spec ``Draft`` cho một màn hình SRS (Bước 3, chế độ srs_first).

Đọc trong ``<project>``:
- ``.ai-sdlc/project.yaml``: ``delivery.mode`` phải là ``srs_first``, có
  ``delivery.decision_ref`` và ``delivery.srs_first.sources.srs``;
- ``docs/inputs/srs_raw/scr_<mã>_*_raw.md`` do sync_srs.py tạo (đúng một file);
- nếu project khai báo prototype: output Bước 2
  ``docs/inputs/gap_analysis/scr_<mã>_gap_analysis.md``, phải tồn tại.

Ghi ``docs/feature_specs/scr_<mã>_feature_spec.md`` với trạng thái ``Draft``.
Các mục lấy từ SRS được chép nguyên văn kèm nguồn. Mục cần AI hoặc người viết
(API Contract, Acceptance Criteria, câu hỏi mở) được đánh dấu ``TODO(AI)``.

Script không gọi model, không ghi ``Approved``, không ghi quyết định gate.
Script không kiểm tra decision ``delivery.decision_ref`` đã ``Accepted`` chưa;
việc này cần xác nhận thủ công.

Không ghi đè file đã có khi thiếu ``--force``, vì file có thể đã được sửa tay.

Usage:
    python3 platform/scripts/feature_spec.py projects/<project-id> --screen 3.6
"""

import argparse
from pathlib import Path
import re
import sys

import yaml

MANIFEST = Path(".ai-sdlc/project.yaml")
SRS_RAW_DIR = Path("docs/inputs/srs_raw")
GAP_DIR = Path("docs/inputs/gap_analysis")
SPEC_DIR = Path("docs/feature_specs")
VERSION = "0.1"

# Mỗi màn trong SRS có các mục này, theo cột A (số) và cột B (tên mục).
SRS_SECTIONS = {
    "Overview": "overview",
    "Table liên quan": "table",
    "Layout màn hình": "layout",
    "Định nghĩa item": "items",
    "Định nghĩa Action・Event": "actions",
    "Định nghĩa message": "messages",
}

CELL = re.compile(r"^- \[([A-Z]+)\] ?(.*)$")
SCREEN_CODE = re.compile(r"\d+\.\d+")


class SpecError(Exception):
    """The feature spec cannot be built; the message is shown to the user."""


def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def load_delivery(project_dir: Path) -> dict:
    manifest = project_dir / MANIFEST
    try:
        data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise SpecError(f"Không đọc được {manifest}: {exc}") from exc

    delivery = as_dict(as_dict(data).get("delivery"))
    if delivery.get("mode") != "srs_first":
        raise SpecError("Dự án không ở chế độ srs_first (delivery.mode)")
    if not delivery.get("decision_ref"):
        raise SpecError("Thiếu delivery.decision_ref")

    srs_first = as_dict(delivery.get("srs_first"))
    sources = as_dict(srs_first.get("sources"))
    if not sources.get("srs"):
        raise SpecError("Thiếu delivery.srs_first.sources.srs (SRS là bắt buộc)")
    return {
        "decision_ref": delivery["decision_ref"],
        "srs": sources["srs"],
        "prototype": sources.get("prototype"),
        "deferred_gates": srs_first.get("deferred_gates") or [],
    }


def find_one(folder: Path, pattern: str, what: str, hint: str) -> Path:
    matches = sorted(folder.glob(pattern))
    if not matches:
        raise SpecError(f"Không có {what} trong {folder}; {hint}")
    if len(matches) > 1:
        names = ", ".join(path.name for path in matches)
        raise SpecError(f"Có nhiều {what}: {names}")
    return matches[0]


def parse_sections(text: str) -> dict[str, list[list[str]]]:
    """Gom từng dòng dữ liệu của SRS theo mục. Thứ tự ô trong dòng được giữ nguyên.

    Dòng trước mục đầu tiên (metadata: người tạo, ngày, ...) bị bỏ qua.
    """
    rows: list[list[str]] = []
    for line in text.splitlines():
        if line.startswith("## Dòng "):
            rows.append([])
        elif rows and line.strip():
            rows[-1].append(line.rstrip())

    sections: dict[str, list[list[str]]] = {}
    current = None
    for row in rows:
        cells: dict[str, str] = {}
        for line in row:
            match = CELL.match(line)
            if match:
                cells.setdefault(match.group(1), match.group(2))
        label = cells.get("B", "")
        if cells.get("A", "").isdigit() and label in SRS_SECTIONS:
            key = SRS_SECTIONS[label]
            if key in sections:
                raise SpecError(f"Mục '{label}' xuất hiện hai lần trong sheet")
            sections[key] = []
            current = key
        elif current is not None:
            sections[current].append(row)
    return sections


def screen_title(text: str, code: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return code


def render_section(rows: list[list[str]]) -> str:
    rows = [row for row in rows if row]
    if not rows:
        return "_SRS không có mục này. Ghi vào câu hỏi mở (mục 9)._"
    return "\n\n".join("\n".join(row) for row in rows)


def render_spec(title: str, delivery: dict, source_rel: str, gap_rel: str | None, sections: dict) -> str:
    def body(key: str) -> str:
        return render_section(sections.get(key, []))

    gates = ", ".join(str(gate) for gate in delivery["deferred_gates"]) or "không có"
    rows = [
        ("Màn", title),
        ("Chế độ", "srs_first"),
        ("Decision", str(delivery["decision_ref"])),
        ("SRS", str(delivery["srs"])),
        ("Prototype", str(delivery["prototype"] or "không dùng")),
        ("Gate đang chờ (deferred)", gates),
        ("Nguồn màn", source_rel),
        ("Output Bước 2", gap_rel or "không có (project không dùng prototype)"),
    ]
    table = "\n".join(f"| {key} | {value} |" for key, value in rows)

    return f"""# Feature Specification — {title}

> **Trạng thái: Draft** · phiên bản {VERSION}. Chưa được duyệt. Code dùng bản này làm baseline tạm theo chế độ `srs_first`, không phải baseline đã duyệt.

| Mục | Giá trị |
|---|---|
{table}

_File do `platform/scripts/feature_spec.py` ghép từ SRS. Các mục `TODO(AI)` chưa điền._

## 1. Tổng quan (SRS: Overview)

{body("overview")}

## 2. Database (SRS: Table liên quan)

{body("table")}

## 3. UI Components

### 3.1 Layout (SRS: Layout màn hình)

{body("layout")}

### 3.2 Định nghĩa item (SRS: Định nghĩa item)

{body("items")}

## 4. Business Rules và thao tác (SRS: Định nghĩa Action・Event)

{body("actions")}

## 5. API Contract

TODO(AI): SRS không định nghĩa API. Hợp đồng đề xuất nằm ở hồ sơ G2 (Draft), không điền ở đây.

## 6. Phân quyền

TODO(AI): Tổng hợp quyền theo vai trò cho từng thao tác ở mục 4 và các sheet phân quyền của SRS. Không suy từ prototype.

## 7. Message (SRS: Định nghĩa message)

{body("messages")}

## 8. Acceptance Criteria

TODO(AI): Rút từ mục 1–7. Mỗi tiêu chí ghi nguồn (sheet và mục SRS). Không suy từ prototype.

## 9. Câu hỏi mở và giả định

TODO(AI): Điểm SRS thiếu hoặc mâu thuẫn ghi vào open-questions của Stage 01 (kèm mã OQ), đánh dấu `TODO(OQ-xxxx)` ở chỗ liên quan. Nếu có Bước 2, đưa các điểm lệch prototype cần BA xác nhận vào đây; không lấy business rule từ prototype.
"""


def build(project_dir: Path, code: str, force: bool) -> tuple[Path, str]:
    if not SCREEN_CODE.fullmatch(code):
        raise SpecError("Mã màn phải có dạng <số>.<số>, ví dụ 3.6")

    delivery = load_delivery(project_dir)
    source = find_one(
        project_dir / SRS_RAW_DIR,
        f"scr_{code}_*_raw.md",
        f"file màn {code}",
        "chạy sync_srs.py trước",
    )
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SpecError(f"Không đọc được {source}: {exc}") from exc

    gap_rel = None
    if delivery["prototype"]:
        # Bước 2 đặt tên theo file đầu vào, nên mã màn có thể đứng trước hoặc sau slug.
        gap = find_one(
            project_dir / GAP_DIR,
            f"scr_{code}_*gap_analysis.md",
            f"gap analysis của màn {code}",
            "project có prototype, chạy Bước 2 trước",
        )
        gap_rel = gap.relative_to(project_dir).as_posix()

    target = project_dir / SPEC_DIR / f"scr_{code}_feature_spec.md"
    status = "OVERWRITE" if target.exists() else "CREATE"
    if status == "OVERWRITE" and not force:
        raise SpecError(f"{target} đã tồn tại. Thêm --force để ghi đè (file có thể đã được sửa tay).")

    content = render_spec(
        title=screen_title(text, code),
        delivery=delivery,
        source_rel=source.relative_to(project_dir).as_posix(),
        gap_rel=gap_rel,
        sections=parse_sections(text),
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target, status


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project_dir", type=Path, help="Thư mục project, ví dụ projects/fin-acc")
    parser.add_argument("--screen", required=True, help="Mã màn trong SRS, ví dụ 3.6")
    parser.add_argument("--force", action="store_true", help="Ghi đè feature spec đã có")
    args = parser.parse_args(argv)
    try:
        target, status = build(args.project_dir, args.screen, args.force)
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"[{status}] {target} (Draft)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
