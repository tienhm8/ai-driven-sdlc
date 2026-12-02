import contextlib
import importlib.util
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "split_screen_tasks.py"
spec = importlib.util.spec_from_file_location("split_screen_tasks", SCRIPT)
st = importlib.util.module_from_spec(spec)
spec.loader.exec_module(st)

FULL_SPEC = """# Màn hình 3.6 Học phí niên chế

## Database
- bảng hoc_phi_nien_che

## API Contract
- GET /hoc-phi

## UI Components
- Bảng danh sách

## Business Rules
- BR-01

## Ma trận phân quyền
- Admin: xem, sửa

## Message
- Lưu thành công

## Acceptance Criteria
- AC-01
"""

ALL_TASK_FILES = {
    "TASK-0001_database.md": "Database",
    "TASK-0002_api.md": "API",
    "TASK-0003_frontend.md": "Frontend",
    "TASK-0004_business_logic.md": "Business Logic",
    "TASK-0005_permission.md": "Permission",
    "TASK-0006_test.md": "Test",
}


class SplitScreenTasksTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "fin-acc"
        self.specs = self.project / "docs" / "feature_specs"
        self.specs.mkdir(parents=True)
        self.tasks_root = self.project / "docs" / "inputs" / "tasks"
        self.folder = self.tasks_root / "scr_3.6_tasks"
        self.index = self.folder / "README.md"

    def write_spec(self, body: str, name: str = "scr_3.6_feature_spec.md"):
        (self.specs / name).write_text(body, encoding="utf-8")

    def write_other(self, relative: str, text: str):
        path = self.project / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_split(self, *extra: str):
        out = io.StringIO()
        err = io.StringIO()
        argv = [str(self.project), "3.6", "--srs-version", "v4", *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = st.main(argv)
        return code, out.getvalue(), err.getvalue()

    def index_rows(self) -> dict[str, list[str]]:
        """Map layer name -> cells of its row in the index table."""
        rows = {}
        for line in self.index.read_text(encoding="utf-8").splitlines():
            if line.startswith("| TASK-"):
                cells = [c.strip() for c in line.strip("|").split("|")]
                rows[cells[1]] = cells
        return rows

    def test_creates_folder_with_index_and_one_file_per_task(self):
        self.write_spec(FULL_SPEC)
        code, out, err = self.run_split("--decision-ref", "DEC-0002", "--prototype-version", "v7")
        self.assertEqual(code, 0, err)
        self.assertTrue(self.folder.is_dir())
        names = sorted(p.name for p in self.folder.iterdir())
        self.assertEqual(names, sorted(["README.md", *ALL_TASK_FILES]))
        self.assertIn("[TASKS] 6 task: TASK-0001 – TASK-0006", out)
        self.assertNotIn("[GAP]", out)

    def test_index_links_every_task_file(self):
        self.write_spec(FULL_SPEC)
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        text = self.index.read_text(encoding="utf-8")
        for name in ALL_TASK_FILES:
            self.assertIn(f"[{name}]({name})", text, name)

    def test_task_file_has_its_own_layer_and_inputs(self):
        self.write_spec(FULL_SPEC)
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        body = (self.folder / "TASK-0004_business_logic.md").read_text(encoding="utf-8")
        self.assertIn("# TASK-0004 — Business Logic · scr_3.6", body)
        self.assertIn('mục "Business Rules"', body)
        self.assertIn("Trạng thái task: `Proposed`", body)

    def test_status_is_proposed_everywhere_and_never_approved(self):
        self.write_spec(FULL_SPEC)
        code, _, err = self.run_split("--decision-ref", "DEC-0002", "--prototype-version", "v7")
        self.assertEqual(code, 0, err)
        combined = "\n".join(p.read_text(encoding="utf-8") for p in self.folder.iterdir())
        # 6 rows in the index table + 1 status line in each of the 6 task files.
        self.assertEqual(combined.count("`Proposed`"), 12)
        self.assertIn("Trạng thái: `Draft`", self.index.read_text(encoding="utf-8"))
        for forbidden in ("Approved", "Đã duyệt", "`Ready`"):
            self.assertNotIn(forbidden, combined)

    def test_task_ids_continue_after_the_highest_id_in_other_screens(self):
        self.write_spec(FULL_SPEC)
        self.write_other("docs/03-task-planning/task-breakdown.md", "TASK-0007 đã dùng ở Stage 03")
        self.write_other("docs/inputs/tasks/scr_1.1_tasks/TASK-0009_api.md", "# TASK-0009")
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        self.assertIn("TASK-0010", self.index.read_text(encoding="utf-8"))
        self.assertTrue((self.folder / "TASK-0010_database.md").exists())

    def test_templates_do_not_reserve_task_ids(self):
        self.write_spec(FULL_SPEC)
        self.write_other("docs/03-task-planning/_templates/task-breakdown.md", "TASK-0050 placeholder")
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        self.assertTrue((self.folder / "TASK-0001_database.md").exists())

    def test_missing_layer_is_reported_as_gap_and_gets_no_task(self):
        self.write_spec("# Màn hình 3.6\n\n## Database\n- bảng\n\n## Business Rules\n- BR-01\n")
        code, out, err = self.run_split()
        self.assertEqual(code, 0, err)
        task_files = sorted(p.name for p in self.folder.glob("TASK-*.md"))
        self.assertEqual(task_files, ["TASK-0001_database.md", "TASK-0002_business_logic.md"])
        text = self.index.read_text(encoding="utf-8")
        self.assertIn("Không lập task **API**", text)
        self.assertIn("Không lập task **Frontend**", text)
        self.assertIn("Không lập task **Test**", text)
        self.assertIn("[GAP] không lập task API", out)

    def test_fenced_headings_are_ignored(self):
        self.write_spec("# Màn hình 3.6\n\n```md\n## Database\n```\n\n## Message\n- ok\n")
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        text = self.index.read_text(encoding="utf-8")
        self.assertIn("Không lập task **Database**", text)
        self.assertIn("Frontend", text)

    def test_h1_only_spec_still_maps_sections(self):
        self.write_spec("# Màn hình 3.6\n\n# Database\n- bảng\n\n# Business Rules\n- BR-01\n")
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        database = (self.folder / "TASK-0001_database.md").read_text(encoding="utf-8")
        business = (self.folder / "TASK-0002_business_logic.md").read_text(encoding="utf-8")
        self.assertIn('mục "Database"', database)
        self.assertIn('mục "Business Rules"', business)

    def test_dependencies_and_waves_are_consistent(self):
        self.write_spec(FULL_SPEC)
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        rows = self.index_rows()
        # cells after strip("|"): 0 Task ID, 1 Loại, 2 Tiêu đề, 3 Phụ thuộc, 4 Đợt, 5 Trạng thái, 6 File.
        wave = {name: int(cells[4]) for name, cells in rows.items()}
        self.assertEqual(wave["Database"], 1)
        self.assertEqual(wave["Frontend"], 1)
        self.assertEqual(wave["Business Logic"], 2)
        self.assertEqual(wave["Permission"], 2)
        self.assertEqual(wave["API"], 3)
        self.assertEqual(wave["Test"], 4)
        ids = {cells[0]: name for name, cells in rows.items()}
        for name, cells in rows.items():
            for dep in (d.strip() for d in cells[3].split(",") if d.strip() != "Không"):
                self.assertLess(wave[ids[dep]], wave[name], f"{name} depends on {dep}")

    def test_existing_folder_is_not_overwritten(self):
        self.write_spec(FULL_SPEC)
        self.folder.mkdir(parents=True)
        (self.folder / "README.md").write_text("đã được review", encoding="utf-8")
        code, _, err = self.run_split()
        self.assertEqual(code, 1)
        self.assertIn("không ghi đè", err)
        self.assertEqual(self.index.read_text(encoding="utf-8"), "đã được review")
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["README.md"])

    def test_explicit_start_id_colliding_with_existing_fails_without_writing(self):
        self.write_spec(FULL_SPEC)
        self.write_other("docs/03-task-planning/task-breakdown.md", "TASK-0003")
        code, _, err = self.run_split("--start-id", "2")
        self.assertEqual(code, 1)
        self.assertIn("TASK-0003", err)
        self.assertFalse(self.folder.exists())

    def test_missing_spec_fails_without_writing(self):
        code, _, err = self.run_split()
        self.assertEqual(code, 1)
        self.assertIn("Không tìm thấy feature spec", err)
        self.assertFalse(self.tasks_root.exists())

    def test_spec_without_any_matching_section_fails(self):
        self.write_spec("# Màn hình 3.6\n\n## Mô tả chung\n- không có gì\n")
        code, _, err = self.run_split()
        self.assertEqual(code, 1)
        self.assertIn("không có mục nào khớp", err)
        self.assertFalse(self.folder.exists())

    def test_invalid_screen_code_is_rejected(self):
        self.write_spec(FULL_SPEC)
        errs = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errs):
            code = st.main([str(self.project), "3", "--srs-version", "v4"])
        self.assertEqual(code, 1)
        self.assertIn("Mã màn hình không hợp lệ", errs.getvalue())
