#!/usr/bin/env python3
"""Split one screen's feature spec into a draft technical task breakdown (SRS-first, step 4).

Reads ``<project>/docs/feature_specs/scr_<code>_feature_spec.md`` and creates the folder
``<project>/docs/inputs/tasks/scr_<code>_tasks/`` containing:
- ``README.md``: index of the screen's tasks (table, waves, gaps);
- ``TASK-NNNN_<layer>.md``: one file per task, status ``Proposed``.

The screen gets one task per layer (Database, API, Frontend, Business Logic,
Permission, Test). Each task lists every feature-spec section that feeds that layer
as its input. A layer with no matching section gets no task, and the gap is
written into the index. Tech Lead splits a task further if it is too large.

Dependencies are fixed defaults. They set the wave ("đợt"): tasks in the same
wave do not depend on each other and can run in parallel.

The output is a proposal for Tech Lead review. The script never writes
Approved, never records a gate decision, and leaves estimates, owners,
priorities and file paths blank. It never overwrites an existing screen folder.

Usage:
    python3 platform/scripts/split_screen_tasks.py projects/<project-id> 3.6 --srs-version v4 [--prototype-version v7] [--decision-ref DEC-0002] [--start-id 1]
"""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import sys
import unicodedata

FEATURE_SPEC_DIR = Path("docs/feature_specs")
TASKS_DIR = Path("docs/inputs/tasks")
# Folders scanned for TASK IDs already in use. A new screen continues after the highest one found.
ID_SCAN_DIRS = (Path("docs/03-task-planning"), TASKS_DIR)
INDEX_NAME = "README.md"
SCREEN_CODE = re.compile(r"^\d+\.\d+$")
TASK_ID = re.compile(r"\bTASK-(\d{4})\b")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(```|~~~)")
MAX_TASK_NUMBER = 9999
# _templates/ holds blank forms with placeholder IDs; skip it so they do not reserve real IDs.
# An unfilled copy of task-breakdown.md still shows TASK-0001 and reserves it (harmless: next ID is 0002).
SKIPPED_DIRS = ("_templates",)


class SplitError(Exception):
    """The feature spec cannot be split; the message is shown to the user."""


@dataclass(frozen=True)
class Layer:
    key: str
    name: str
    slug: str  # part of the task file name, e.g. business_logic
    hint: str  # keyword hint shown when the layer has no source section
    source: re.Pattern  # matches feature-spec headings (case-insensitive)
    repo: str  # repository expected to hold the changed files
    depends: tuple[str, ...]  # layer keys that must finish first
    expected: str
    test: str


# Order is the task ID order. Depends only lists layers that may be present.
LAYERS = (
    Layer(
        key="DB",
        name="Database",
        slug="database",
        hint="Database, Cơ sở dữ liệu",
        source=re.compile(r"database|cơ sở dữ liệu|\bcsdl\b|\bdb\b|schema", re.IGNORECASE),
        repo="be",
        depends=(),
        expected=(
            "Thay đổi schema/migration đúng mục Database: bảng, khóa, ràng buộc, kiểu dữ liệu. "
            "Không dùng giá trị mẫu trong SRS làm dữ liệu chuẩn."
        ),
        test="Migration chạy lên và xuống; ràng buộc (bắt buộc, khóa, kiểu dữ liệu) đúng mục Database.",
    ),
    Layer(
        key="API",
        name="API",
        slug="api",
        hint="API, API Contract",
        source=re.compile(r"\bapi\b|hợp đồng api|endpoint", re.IGNORECASE),
        repo="be",
        depends=("DB", "BL", "PERM"),
        expected=(
            "Endpoint đúng API Contract: đường dẫn, method, request/response, mã lỗi. "
            "Áp dụng kiểm soát quyền theo mục phân quyền."
        ),
        test="Test contract cho từng endpoint: trường hợp thành công và từng mã lỗi theo mục API và Message.",
    ),
    Layer(
        key="FE",
        name="Frontend",
        slug="frontend",
        hint="UI Components, Giao diện, Message, Thông báo",
        source=re.compile(r"\bui\b|giao diện|component|\bmessages?\b|thông báo", re.IGNORECASE),
        repo="fe",
        # No dependency: FE calls a mock of the proposed API contract (srs-first section 3).
        depends=(),
        expected=(
            "Giao diện theo mục UI Components và Message, gọi mock theo hợp đồng API đề xuất. "
            "Bố cục theo SRS và base frontend; không lấy business rule từ prototype."
        ),
        test="Kiểm tra hiển thị, trạng thái và thông báo theo mục UI và Message, chạy với mock.",
    ),
    Layer(
        key="BL",
        name="Business Logic",
        slug="business_logic",
        hint="Business Rules, Quy tắc nghiệp vụ",
        source=re.compile(r"business rules?|quy tắc nghiệp vụ", re.IGNORECASE),
        repo="be",
        depends=("DB",),
        expected="Triển khai từng Business Rule trong SRS, gồm điều kiện, kết quả và trường hợp ngoại lệ.",
        test="Unit test cho từng Business Rule, gồm trường hợp ngoại lệ.",
    ),
    Layer(
        key="PERM",
        name="Permission",
        slug="permission",
        hint="Phân quyền, Permission, Ma trận quyền",
        source=re.compile(r"permissions?|phân quyền|\bquyền\b|\broles?\b", re.IGNORECASE),
        repo="be",
        depends=("DB",),
        expected="Kiểm soát quyền đúng ma trận phân quyền trong feature spec.",
        test="Test ma trận quyền: mỗi vai trò và thao tác cho kết quả đúng (cho phép hoặc từ chối).",
    ),
    Layer(
        key="TEST",
        name="Test",
        slug="test",
        hint="Acceptance Criteria, Tiêu chí nghiệm thu",
        source=re.compile(r"acceptance criteria|tiêu chí nghiệm thu|\bac\b", re.IGNORECASE),
        repo="be",
        depends=("DB", "API", "FE", "BL", "PERM"),
        expected=(
            "Test end-to-end đối chiếu Acceptance Criteria. Mỗi AC có ít nhất một test case; "
            "TC-ID được cấp khi viết test."
        ),
        test="Test case theo từng AC trong mục Acceptance Criteria.",
    ),
)
LAYER_BY_KEY = {layer.key: layer for layer in LAYERS}


@dataclass(frozen=True)
class PlannedTask:
    task_id: str
    layer: Layer
    inputs: tuple[str, ...]  # feature-spec heading titles
    depends: tuple[str, ...]  # task IDs
    wave: int


def parse_headings(text: str) -> list[tuple[int, str]]:
    """Return (level, title) for every Markdown heading outside fenced code blocks."""
    headings = []
    in_fence = False
    for line in text.splitlines():
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = HEADING.match(line)
        if match:
            headings.append((len(match.group(1)), match.group(2).strip()))
    return headings


def map_layers(headings: list[tuple[int, str]]) -> dict[str, list[str]]:
    """Map each layer to the section headings that feed it.

    The first H1 is the screen title and is skipped. Other headings count at any level,
    so a spec that uses H1 for every section still maps.
    """
    title_index = next((i for i, (level, _) in enumerate(headings) if level == 1), None)
    sections = [heading for i, heading in enumerate(headings) if i != title_index]
    mapped = {}
    for layer in LAYERS:
        titles = [title for _, title in sections if layer.source.search(title)]
        if titles:
            mapped[layer.key] = list(dict.fromkeys(titles))
    return mapped


def plan_tasks(mapped: dict[str, list[str]], first_number: int) -> list[PlannedTask]:
    active = [layer for layer in LAYERS if layer.key in mapped]
    ids = {layer.key: f"TASK-{first_number + index:04d}" for index, layer in enumerate(active)}
    waves: dict[str, int] = {}

    def wave_of(key: str) -> int:
        if key not in waves:
            deps = [dep for dep in LAYER_BY_KEY[key].depends if dep in ids]
            waves[key] = 1 + max((wave_of(dep) for dep in deps), default=0)
        return waves[key]

    return [
        PlannedTask(
            task_id=ids[layer.key],
            layer=layer,
            inputs=tuple(mapped[layer.key]),
            depends=tuple(ids[dep] for dep in layer.depends if dep in ids),
            wave=wave_of(layer.key),
        )
        for layer in active
    ]


def existing_task_numbers(project_dir: Path) -> set[int]:
    numbers: set[int] = set()
    for relative in ID_SCAN_DIRS:
        folder = project_dir / relative
        if not folder.is_dir():
            continue
        for path in folder.rglob("*.md"):
            if any(part in SKIPPED_DIRS for part in path.relative_to(folder).parts):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise SplitError(f"Không đọc được {path} để kiểm tra Task ID đã dùng: {exc}") from exc
            numbers.update(int(match.group(1)) for match in TASK_ID.finditer(text))
    return numbers


def task_file_name(task: PlannedTask) -> str:
    return f"{task.task_id}_{task.layer.slug}.md"


def render_task(task: PlannedTask, screen: str, title: str, spec_name: str, args, plan: list[PlannedTask]) -> str:
    layer = task.layer
    depends = ", ".join(task.depends) or "Không"
    parallel = [other.task_id for other in plan if other.wave == task.wave and other is not task]
    lines = [
        f"# {task.task_id} — {layer.name} · scr_{screen}",
        "",
        f"- Màn hình: scr_{screen} · {title}",
        f"- Chế độ: `srs_first`; decision_ref: {args.decision_ref or 'chưa khai báo'}",
        f"- Phiên bản: SRS {args.srs_version}; prototype: {args.prototype_version or 'không dùng'}",
        "- Trạng thái task: `Proposed`",
        f"- Phụ thuộc: {depends}",
        f"- Đợt {task.wave}; cùng đợt (song song được): {', '.join(parallel) or 'không có'}",
        "- Input (mục trong feature spec):",
        *[f'  - `{spec_name}` › mục "{heading}"' for heading in task.inputs],
        f"- Phạm vi file cần sửa: chưa xác định; repo dự kiến `{layer.repo}`, Tech Lead điền đường dẫn.",
        f"- Expected Output: {layer.expected}",
        f"- Test case đi kèm: {layer.test}",
        "- Estimate, đơn vị, độ tin cậy: để trống, ước lượng khi review. Mục tiêu khoảng 100k token mỗi task; Tech Lead kiểm tra.",
        "- Vai trò owner: để trống",
        "- Priority (PO xác nhận): để trống",
        "- Rủi ro/giả định: để trống",
        "- Mức độ review/autonomy bắt buộc: Tech Lead review (L3)",
        "",
        "Bản nháp do AI (script `split_screen_tasks.py`) tạo, chưa qua review; không phải baseline đã được phê duyệt.",
    ]
    return "\n".join(lines) + "\n"


def render_index(
    project_id: str, screen: str, title: str, spec_name: str, args, plan: list[PlannedTask], gaps: list[Layer]
) -> str:
    prototype = args.prototype_version or "không dùng"
    decision = args.decision_ref or "chưa khai báo"
    lines = [
        f"# Task Breakdown — Màn hình scr_{screen} · {title}",
        "",
        (
            f"Thông tin chung: Project / Plan ID: {project_id}; phiên bản WBS: 0.1 (bản nháp); "
            f"Requirement baseline: SRS {args.srs_version}, feature spec `{spec_name}`; "
            f"Prototype: {prototype}; Người lập: AI (script `split_screen_tasks.py`), chưa qua review; "
            "Trạng thái: `Draft`."
        ),
        "",
        f"- Chế độ: `srs_first`; decision_ref: {decision} (script không kiểm tra trạng thái quyết định).",
        "- Đây là bản nháp đề xuất, chưa phải baseline đã được phê duyệt. Tech Lead review trước khi task được chuyển sang trạng thái sẵn sàng.",
        "- Mỗi task nằm trong một file riêng, cùng thư mục với file này.",
        "",
        "## Bảng task",
        "",
        "| Task ID | Loại | Tiêu đề | Phụ thuộc | Đợt | Trạng thái | File |",
        "|---|---|---|---|---|---|---|",
    ]
    for task in plan:
        depends = ", ".join(task.depends) or "Không"
        name = task_file_name(task)
        lines.append(
            f"| {task.task_id} | {task.layer.name} | {task.layer.name} · scr_{screen} | {depends} | {task.wave} | `Proposed` | [{name}]({name}) |"
        )

    lines += ["", "## Khoảng trống cần xử lý"]
    if gaps:
        for layer in gaps:
            lines.append(
                f"- Không lập task **{layer.name}**: feature spec không có mục khớp ({layer.hint}). "
                "Nếu SRS cũng thiếu, ghi vào open questions của Stage 01; không suy từ prototype."
            )
    else:
        lines.append("- Mọi lớp đều có mục nguồn trong feature spec.")

    lines += [
        "",
        (
            "Ghi chú phụ thuộc (mặc định của script, Tech Lead có thể điều chỉnh): API sau BL, PERM và DB; "
            "BL và PERM sau DB; FE không phụ thuộc BE vì gọi mock theo hợp đồng đề xuất; TEST sau các task còn lại."
        ),
        "",
        (
            "Rà soát: truy vết được về mục feature spec; tích hợp và tài liệu chưa có task riêng, "
            "Tech Lead bổ sung nếu cần; estimate, owner và priority còn trống. Quyết định của Tech Lead: để trống."
        ),
    ]
    return "\n".join(lines) + "\n"


def render_screen_folder(
    project_id: str, screen: str, title: str, spec_name: str, args, plan: list[PlannedTask], gaps: list[Layer]
) -> dict[str, str]:
    files = {INDEX_NAME: render_index(project_id, screen, title, spec_name, args, plan, gaps)}
    for task in plan:
        files[task_file_name(task)] = render_task(task, screen, title, spec_name, args, plan)
    return files


def split(project_dir: Path, screen: str, args) -> int:
    if not SCREEN_CODE.match(screen):
        raise SplitError(f"Mã màn hình không hợp lệ: {screen!r}; cần dạng số.số, ví dụ 3.6")

    spec_name = f"scr_{screen}_feature_spec.md"
    spec = project_dir / FEATURE_SPEC_DIR / spec_name
    if not spec.is_file():
        raise SplitError(f"Không tìm thấy feature spec: {spec}")
    folder = project_dir / TASKS_DIR / f"scr_{screen}_tasks"
    if folder.exists():
        raise SplitError(
            f"Đã có {folder}. Xóa hoặc đổi tên thư mục cũ trước khi lập lại; không ghi đè để tránh đổi Task ID"
        )

    try:
        text = unicodedata.normalize("NFC", spec.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise SplitError(f"Không đọc được feature spec {spec.name}: {exc}") from exc

    headings = parse_headings(text)
    title = next((heading for level, heading in headings if level == 1), f"Màn hình {screen}")
    mapped = map_layers(headings)
    if not mapped:
        raise SplitError(
            f"{spec.name} không có mục nào khớp các lớp task (Database, API, Frontend, Business Logic, Permission, Test)"
        )

    existing = existing_task_numbers(project_dir)
    first = args.start_id if args.start_id is not None else max(existing, default=0) + 1
    last = first + len(mapped) - 1
    if last > MAX_TASK_NUMBER:
        raise SplitError(f"Không đủ Task ID từ TASK-{first:04d}; cần cấp dải ID khác")
    clashes = sorted(number for number in existing if first <= number <= last)
    if clashes:
        raise SplitError(
            "Task ID trùng với ID đã dùng: " + ", ".join(f"TASK-{number:04d}" for number in clashes)
        )

    plan = plan_tasks(mapped, first)
    gaps = [layer for layer in LAYERS if layer.key not in mapped]
    files = render_screen_folder(project_dir.name, screen, title, spec_name, args, plan, gaps)

    try:
        folder.parent.mkdir(parents=True, exist_ok=True)
        folder.mkdir()  # fails if the folder appeared since the check above
    except FileExistsError as exc:
        raise SplitError(f"Đã có {folder}; không ghi đè") from exc
    try:
        for name, content in files.items():
            with (folder / name).open("x", encoding="utf-8") as handle:
                handle.write(content)
    except OSError as exc:
        raise SplitError(
            f"Ghi {folder} thất bại giữa chừng: {exc}. Xóa thư mục này trước khi chạy lại"
        ) from exc

    print(f"[CREATE] {folder}/ ({len(files)} file)")
    print(f"[TASKS] {len(plan)} task: {plan[0].task_id} – {plan[-1].task_id}")
    for layer in gaps:
        print(f"[GAP] không lập task {layer.name}: thiếu mục khớp ({layer.hint})")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project_dir", type=Path, help="Thư mục project, ví dụ projects/fin-acc")
    parser.add_argument("screen", help="Mã màn hình trong SRS, ví dụ 3.6")
    parser.add_argument("--srs-version", required=True, help="Phiên bản SRS đang dùng, ví dụ v4")
    parser.add_argument("--prototype-version", help="Phiên bản prototype nếu project khai báo, ví dụ v7")
    parser.add_argument("--decision-ref", help="Quyết định srs_first đã Accepted, ví dụ DEC-0002")
    parser.add_argument(
        "--start-id",
        type=int,
        help="Số TASK đầu tiên. Mặc định nối sau ID lớn nhất trong docs/03-task-planning/ và docs/inputs/tasks/.",
    )
    args = parser.parse_args(argv)
    if args.start_id is not None and args.start_id < 1:
        parser.error("--start-id phải từ 1 trở lên")
    try:
        return split(args.project_dir, args.screen, args)
    except SplitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
