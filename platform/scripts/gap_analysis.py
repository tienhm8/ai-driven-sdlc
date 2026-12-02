#!/usr/bin/env python3
"""Step 2 of the srs_first delivery mode: compare SRS screens with the prototype.

Reads ``<project>/.ai-sdlc/project.yaml``. If ``delivery.srs_first.sources.prototype``
is not declared, the step does not apply and the script exits 0 without writing.
Otherwise every ``docs/inputs/srs_raw/scr_<code>_*_raw.md`` (step 1 output) is compared
with the prototype screen that has the same code.

Writes into ``docs/inputs/gap_analysis/``:
- ``scr_<code>_<slug>_gap_analysis.md`` for each screen present in both sources;
- ``00_tong_hop_gap_analysis.md`` with the screen mapping and candidate open questions.

The comparison is string matching, not a review of the UI. Its findings are candidates
for a person to check. The script writes no status, approves nothing and does not edit
the open-questions workbook.

Usage:
    python3 platform/scripts/gap_analysis.py projects/<project-id>
"""

import argparse
import hashlib
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ai_sdlc_platform.manifest_schema import (  # noqa: E402
    delivery_mode,
    parse_manifest_text,
    validate_delivery,
)

SRS_RAW_DIR = Path("docs/inputs/srs_raw")
OUT_DIR = Path("docs/inputs/gap_analysis")
SUMMARY_NAME = "00_tong_hop_gap_analysis.md"
MARKER = "sinh bởi platform/scripts/gap_analysis.py"
SCREEN_FILE = re.compile(r"^scr_(\d+(?:\.\d+)+)_.+_raw\.md$")
SCREEN_HEADING = re.compile(r"^# (.+)$", re.M)
CODE_PREFIX = re.compile(r"^\d+(?:\.\d+)+\s+")
# A line starting one of these opens a new top-level JavaScript statement in the prototype.
STATEMENT_START = re.compile(r"^(?:const |let |var |function |def\(|document\.|window\.)")
SCREEN_DEF = re.compile(r"^def\('([^']+)',\s*\d+,\s*'([^']*)'")
NAMED_DEF = re.compile(r"^(?:const|let|var|function)\s+(\w+)")
IDENTIFIER = re.compile(r"\b[A-Za-z_]\w*\b")
# Labels the prototype helpers print: buttons, links, badges, titles, card titles, tabs, table headers.
CONTROL_LABEL = re.compile(r"\b(?:btn|a|b|H|card)\('([^']+)'")
TAB_LABEL = re.compile(r"\['([^']+)','[\d.]+'\]")
TABLE_HEAD = re.compile(r"\btbl\(\[([^\]]*)\]")
FILTER_HEAD = re.compile(r"\bfilt\(\[([^\]]*)\]")
QUOTED_IN_LIST = re.compile(r"'([^']+)'")
QUOTED = re.compile(r'"([^"\n]{2,80})"')
METHOD = (
    "so khớp nhãn không phân biệt hoa thường, bỏ phần trong ngoặc đơn, theo ranh giới từ. "
    "Nhãn prototype lấy từ nút, link, tab, tiêu đề, cột bảng và bộ lọc trong khai báo của màn và các hàm "
    "dựng giao diện mà màn gọi; bảng dữ liệu mẫu và hằng số dùng chung không được tính. "
    "Nhãn SRS là chuỗi trong cặp ngoặc kép, trừ tên màn khác (tham chiếu chéo). Tên sheet bị Excel cắt "
    "31 ký tự được so khớp theo tiền tố. Đây là gợi ý để rà soát, không phải kết luận."
)


class GapError(Exception):
    """The inputs cannot be compared; the message is shown to the user."""


@dataclass
class ScreenGap:
    code: str
    srs_file: str
    srs_title: str
    proto_title: str
    extra: list  # labels on the prototype screen that the SRS does not mention
    missing: list  # labels quoted in the SRS that the prototype screen does not show

    @property
    def title_match(self) -> bool:
        srs, proto = title_key(self.srs_title), title_key(self.proto_title)
        # Excel cuts sheet names at 31 characters, so the SRS heading may be a prefix of the prototype title.
        return srs == proto or (len(srs) >= 15 and proto.startswith(srs))


def norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    return re.sub(r"\s+", " ", text).strip(" →:.")


def label_key(text: str) -> str:
    """Normalized label without a trailing parenthetical: 'Ký túc xá (danh sách)' -> 'ký túc xá'."""
    return norm(re.sub(r"\(.*$", "", text))


def title_key(title: str) -> str:
    return label_key(CODE_PREFIX.sub("", title.strip()))


def contains(haystack: str, key: str) -> bool:
    """True when key appears as whole words, so 'mã' does not match inside 'mã màn'."""
    return re.search(r"(?<!\w)" + re.escape(key) + r"(?!\w)", haystack) is not None


def unique(items: list) -> list:
    seen, out = set(), []
    for item in items:
        key = label_key(item)
        if len(key) >= 2 and re.search(r"[^\W\d_]", key) and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def code_key(code: str) -> tuple:
    return tuple(int(part) for part in code.split("."))


def project_path(project_dir: Path, ref, label: str) -> Path:
    rel = Path(str(ref))
    if rel.is_absolute() or ".." in rel.parts:
        raise GapError(f"delivery.srs_first.sources.{label} phải là đường dẫn tương đối trong project: {ref}")
    return project_dir / rel


def split_statements(script: str) -> list:
    statements, current = [], []
    for line in script.splitlines():
        if STATEMENT_START.match(line) and current:
            statements.append("\n".join(current))
            current = []
        current.append(line)
    if current:
        statements.append("\n".join(current))
    return statements


def parse_prototype(html: str):
    """Return ({screen_id: (title, statement)}, {helper_name: statement}) from the prototype script."""
    match = re.search(r"<script>(.*?)</script>", html, re.S)
    screens, helpers = {}, {}
    for statement in split_statements(match.group(1) if match else ""):
        first = statement.split("\n", 1)[0]
        screen = SCREEN_DEF.match(first)
        if screen:
            screens[screen.group(1)] = (screen.group(2), statement)
            continue
        named = NAMED_DEF.match(first)
        if named and is_function(first):
            helpers[named.group(1)] = statement
    return screens, helpers


def is_function(first_line: str) -> bool:
    """Only functions build UI. Data constants (menus, dropdown lists) are shared across screens."""
    return first_line.startswith("function ") or "=>" in first_line


def screen_text(statement: str, helpers: dict) -> str:
    """The screen's statement plus every helper it reaches by name.

    Labels are often built by helpers (polTabs, polAct), so the screen's own line alone misses them.
    """
    parts, seen, todo = [], set(), [statement]
    while todo:
        text = todo.pop()
        parts.append(text)
        for name in IDENTIFIER.findall(text):
            if name in helpers and name not in seen:
                seen.add(name)
                todo.append(helpers[name])
    return "\n".join(parts)


def prototype_labels(text: str) -> list:
    found = CONTROL_LABEL.findall(text) + TAB_LABEL.findall(text)
    for head in TABLE_HEAD.findall(text) + FILTER_HEAD.findall(text):
        found += QUOTED_IN_LIST.findall(head)
    found.sort(key=lambda label: text.find(label))
    return unique(found)


def srs_heading(text: str) -> str:
    match = SCREEN_HEADING.search(text)
    return match.group(1).strip() if match else ""


def load_srs_screens(srs_raw: Path) -> dict:
    screens = {}
    for path in sorted(srs_raw.glob("scr_*_raw.md")):
        match = SCREEN_FILE.match(path.name)
        if not match:
            continue
        code = match.group(1)
        if code in screens:
            raise GapError(f"Hai file SRS cùng mã màn {code}: {screens[code][0].name}, {path.name}")
        try:
            screens[code] = (path, path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            raise GapError(f"Không đọc được {path.name}: {exc}") from exc
    if not screens:
        raise GapError(f"Không có file scr_<mã>_*_raw.md trong {srs_raw}. Chạy sync_srs.py trước (bước 1).")
    return screens


def compare(code: str, srs_name: str, srs_text: str, proto_title: str, statement: str, helpers: dict,
            screen_titles: set) -> ScreenGap:
    proto_source = screen_text(statement, helpers)
    proto_haystack = norm(proto_source)
    srs_haystack = norm(srs_text)
    return ScreenGap(
        code=code,
        srs_file=srs_name,
        srs_title=srs_heading(srs_text),
        proto_title=proto_title,
        extra=[label for label in prototype_labels(proto_source)
               if not contains(srs_haystack, label_key(label))],
        missing=[label for label in unique(QUOTED.findall(srs_text))
                 if not contains(proto_haystack, label_key(label))
                 and label_key(label) not in screen_titles],
    )


def bullets(items: list, empty: str) -> list:
    return [f'- "{item}"' for item in items] or [f"- {empty}"]


def render_screen(gap: ScreenGap, meta: dict) -> str:
    questions = [
        f'- Màn {gap.code}: nhãn "{label}" có trong prototype, SRS không nhắc. '
        "Có thuộc phạm vi không? Nếu có, SRS cần bổ sung gì? (chưa gán ID)"
        for label in gap.extra
    ] or ["- Không có."]
    lines = [
        f"<!-- Nguồn: docs/inputs/srs_raw/{gap.srs_file} · prototype: {meta['proto_name']}#{gap.code} · {MARKER}, không sửa tay -->",
        "",
        f"# Gap analysis – {gap.srs_title}",
        "",
        "- Trạng thái: Draft. Script sinh tự động; chưa được BA hoặc người phụ trách xác nhận.",
        f"- Mã màn: {gap.code}",
        f"- Đầu vào bước 1: docs/inputs/srs_raw/{gap.srs_file}",
        f"- SRS: {meta['srs_ref']} · sha256 {meta['srs_hash']}",
        f"- Prototype: {meta['proto_ref']} · mục #{gap.code} · sha256 {meta['proto_hash']}",
        f"- Phương pháp: {METHOD}",
        "",
        "## 1. Tên màn",
        "",
        f"- SRS: {gap.srs_title}",
        f"- Prototype: {gap.proto_title}",
        f"- Kết quả: {'khớp' if gap.title_match else 'khác (ghi chú, không thành câu hỏi)'}",
        "",
        "## 2. Thừa: prototype có, SRS không nhắc",
        "",
        "Mỗi mục là một câu hỏi đề xuất (mục 4).",
        "",
        *bullets(gap.extra, "Không có."),
        "",
        "## 3. Thiếu: SRS nêu, prototype không thấy trên màn",
        "",
        "SRS là chuẩn. Mục này chỉ ghi chú, không thành câu hỏi (srs-first mục 3).",
        "",
        *bullets(gap.missing, "Không có."),
        "",
        "## 4. Câu hỏi đề xuất cho BA",
        "",
        *questions,
        "",
    ]
    return "\n".join(lines)


def render_summary(meta: dict, gaps: list, srs_only: list, proto_only: list) -> str:
    rows = [
        f"| {gap.code} | {gap.srs_title} | {'Có' if gap.title_match else 'Khác'} | {len(gap.extra)} | "
        f"{len(gap.missing)} | [{Path(gap.srs_file).stem.removesuffix('_raw')}_gap_analysis.md]"
        f"({Path(gap.srs_file).stem.removesuffix('_raw')}_gap_analysis.md) |"
        for gap in gaps
    ]
    questions = [
        f"[màn {gap.code}] nhãn \"{label}\" có trong prototype, SRS không nhắc. Có thuộc phạm vi không?"
        for gap in gaps for label in gap.extra
    ] + [
        f"[prototype {code}] màn \"{title}\" có trong prototype, SRS không có sheet tương ứng. "
        "Có thuộc phạm vi không? Chưa thành lát cắt (srs-first mục 4)."
        for code, title in proto_only
    ]
    lines = [
        f"<!-- Nguồn: {meta['srs_ref']} · {meta['proto_ref']} · {MARKER}, không sửa tay -->",
        "",
        f"# Tổng hợp gap analysis – {meta['project']} (bước 2, srs_first)",
        "",
        "- Trạng thái: Draft. Script sinh tự động; chưa được BA hoặc người phụ trách xác nhận.",
        f"- SRS: {meta['srs_ref']} · sha256 {meta['srs_hash']}",
        f"- Prototype: {meta['proto_ref']} · sha256 {meta['proto_hash']}",
        f"- Màn trong SRS: {len(gaps) + len(srs_only)} · trong prototype: {len(gaps) + len(proto_only)} · "
        f"đối chiếu được: {len(gaps)}",
        f"- Chỉ có trong SRS: {len(srs_only)} · chỉ có trong prototype: {len(proto_only)}",
        "",
        "## 1. Màn có trong cả hai nguồn",
        "",
    ]
    if rows:
        lines += ["| Mã | Màn (SRS) | Tên khớp | Nhãn thừa | Nhãn thiếu | Chi tiết |",
                  "|---|---|---|---|---|---|", *rows]
    else:
        lines.append("Không có màn nào có trong cả hai nguồn.")
    lines += ["", "## 2. Chỉ có trong SRS", ""]
    lines += [f"- {code} {title}: không có màn trong prototype. Theo SRS và base frontend (srs-first mục 2, "
              "khi không có prototype); không tạo file gap."
              for code, title in srs_only] or ["- Không có."]
    lines += ["", "## 3. Chỉ có trong prototype", ""]
    lines += [f"- {code} {title}: SRS không có sheet tương ứng. Chưa thành lát cắt (srs-first mục 4); "
              "xem câu hỏi ở mục 4."
              for code, title in proto_only] or ["- Không có."]
    lines += ["", "## 4. Câu hỏi đề xuất cho BA", ""]
    lines += [f"{i}. {q}" for i, q in enumerate(questions, 1)] or ["- Không có."]
    lines += ["", "Chưa gán ID. Đưa vào open-questions.xlsx của Stage 01 sau khi người phụ trách rà soát.", ""]
    return "\n".join(lines)


def is_generated(path: Path) -> bool:
    try:
        return MARKER in path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def run(project_dir: Path) -> int:
    manifest = project_dir / ".ai-sdlc" / "project.yaml"
    if not manifest.is_file():
        raise GapError(f"Không tìm thấy manifest: {manifest}")
    try:
        data = parse_manifest_text(manifest.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError, ValueError) as exc:
        raise GapError(f"Không đọc được manifest {manifest}: {exc}") from exc
    if not isinstance(data, dict):
        raise GapError(f"Manifest {manifest} không phải mapping YAML")
    if delivery_mode(data) != "srs_first":
        raise GapError(f"Bước 2 chỉ áp dụng khi delivery.mode là srs_first (hiện: {delivery_mode(data)})")
    delivery = data.get("delivery") or {}
    repositories = (data.get("technology_stack") or {}).get("repositories") or {}
    try:
        validate_delivery(delivery, repositories)
    except ValueError as exc:
        raise GapError(f"delivery không hợp lệ trong {manifest}: {exc}") from exc
    # validate_delivery requires sources.srs for srs_first, so this mapping is always present here.
    sources = delivery["srs_first"]["sources"]

    proto_ref = sources.get("prototype")
    if not proto_ref:
        print("[SKIP] Bước 2 bỏ qua: không khai báo delivery.srs_first.sources.prototype")
        return 0
    prototype = project_path(project_dir, proto_ref, "prototype")
    if not prototype.is_file():
        raise GapError(f"Không tìm thấy prototype: {prototype}")
    try:
        raw = prototype.read_bytes()
        html = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GapError(f"Không đọc được prototype {prototype.name}: {exc}") from exc
    proto_screens, helpers = parse_prototype(html)
    if not proto_screens:
        raise GapError("Không tìm thấy khai báo def('<mã>', ...) nào trong prototype. "
                       "Script chỉ đọc prototype theo cấu trúc của prototype v7.")

    srs_raw = project_dir / SRS_RAW_DIR
    if not srs_raw.is_dir():
        raise GapError(f"Thiếu {srs_raw}. Chạy sync_srs.py trước (bước 1).")
    srs_screens = load_srs_screens(srs_raw)
    # Quoted names that are screen titles are cross-references to other screens, not labels of this one.
    screen_titles = ({title_key(srs_heading(text)) for _, text in srs_screens.values()}
                     | {title_key(title) for title, _ in proto_screens.values()})

    srs_ref = sources.get("srs")
    meta = {
        "project": project_dir.name,
        "srs_ref": srs_ref or "(chưa khai báo)",
        "srs_hash": source_hash(project_dir, srs_ref, "srs"),
        "proto_ref": proto_ref,
        "proto_hash": hashlib.sha256(raw).hexdigest(),
    }
    gaps = []
    for code in sorted(set(srs_screens) & set(proto_screens), key=code_key):
        srs_path, srs_text = srs_screens[code]
        proto_title, statement = proto_screens[code]
        gaps.append(compare(code, srs_path.name, srs_text, proto_title, statement, helpers, screen_titles))
    srs_only = [(code, srs_heading(srs_screens[code][1]))
                for code in sorted(set(srs_screens) - set(proto_screens), key=code_key)]
    proto_only = [(code, proto_screens[code][0])
                  for code in sorted(set(proto_screens) - set(srs_screens), key=code_key)]
    meta["proto_name"] = Path(str(proto_ref)).name

    outputs = {}
    for gap in gaps:
        name = Path(gap.srs_file).stem.removesuffix("_raw") + "_gap_analysis.md"
        outputs[name] = render_screen(gap, meta)
    outputs[SUMMARY_NAME] = render_summary(meta, gaps, srs_only, proto_only)

    out_dir = project_dir / OUT_DIR
    conflicts = [name for name in outputs if (out_dir / name).exists() and not is_generated(out_dir / name)]
    if conflicts:
        raise GapError(f"Không ghi đè file không do script sinh: {', '.join(conflicts)}. "
                       "Đổi tên hoặc chuyển các file này đi rồi chạy lại.")
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, text in outputs.items():
        target = out_dir / name
        status = "OVERWRITE" if target.exists() else "CREATE"
        target.write_text(text, encoding="utf-8")
        print(f"[{status}] {target}")
    print(f"[GAP] {len(gaps)} màn đối chiếu · chỉ có trong SRS: {len(srs_only)} · "
          f"chỉ có trong prototype: {len(proto_only)}")
    return 0


def source_hash(project_dir: Path, ref, label: str) -> str:
    if not ref:
        return "(chưa khai báo)"
    path = project_path(project_dir, ref, label)
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "(không tìm thấy)"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project_dir", type=Path, help="Thư mục project, ví dụ projects/fin-acc")
    args = parser.parse_args(argv)
    try:
        return run(args.project_dir)
    except GapError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
