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


class SplitScreenTasksTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "fin-acc"
        self.specs = self.project / "docs" / "feature_specs"
        self.specs.mkdir(parents=True)
        self.planning = self.project / "docs" / "03-task-planning"
        self.target = self.planning / "screens" / "scr_3.6_tasks.md"

    def write_spec(self, body: str, name: str = "scr_3.6_feature_spec.md"):
        (self.specs / name).write_text(body, encoding="utf-8")

    def run_split(self, *extra: str):
        out = io.StringIO()
        err = io.StringIO()
        argv = [str(self.project), "3.6", "--srs-version", "v4", *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = st.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_full_spec_produces_one_proposed_task_per_layer(self):
        self.write_spec(FULL_SPEC)
        code, out, err = self.run_split("--decision-ref", "DEC-0002", "--prototype-version", "v7")
        self.assertEqual(code, 0, err)
        text = self.target.read_text(encoding="utf-8")
        for layer in ("Database", "API", "Frontend", "Business Logic", "Permission", "Test"):
            self.assertIn(f"| {layer} ·", text, layer)
        self.assertEqual(text.count("`Proposed`"), 12)  # 6 rows in the table + 6 details
        self.assertNotIn("Approved", text)
        self.assertNotIn("`Ready`", text)
        self.assertIn("Trạng thái: `Draft`", text)
        self.assertIn("decision_ref: DEC-0002", text)
        self.assertIn("Prototype: v7", text)
        self.assertIn("[TASKS] 6 task: TASK-0001 – TASK-0006", out)
        self.assertNotIn("[GAP]", out)

    def test_task_ids_continue_after_the_highest_existing_id(self):
        self.write_spec(FULL_SPEC)
        other = self.planning / "task-breakdown.md"
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_text("TASK-0007 đã dùng ở Stage 03 khác", encoding="utf-8")
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        text = self.target.read_text(encoding="utf-8")
        self.assertIn("TASK-0008", text)
        self.assertNotIn("TASK-0001 ", text)

    def test_templates_do_not_reserve_task_ids(self):
        self.write_spec(FULL_SPEC)
        template = self.planning / "_templates" / "task-breakdown.md"
        template.parent.mkdir(parents=True)
        template.write_text("TASK-0050 placeholder", encoding="utf-8")
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        self.assertIn("TASK-0001", self.target.read_text(encoding="utf-8"))

    def test_missing_layer_is_reported_as_gap_and_gets_no_task(self):
        self.write_spec(
            "# Màn hình 3.6\n\n## Database\n- bảng\n\n## Business Rules\n- BR-01\n"
        )
        code, out, err = self.run_split()
        self.assertEqual(code, 0, err)
        text = self.target.read_text(encoding="utf-8")
        task_rows = [line for line in text.splitlines() if line.startswith("| TASK-")]
        self.assertEqual(len(task_rows), 2)
        self.assertIn("Không lập task **API**", text)
        self.assertIn("Không lập task **Frontend**", text)
        self.assertIn("Không lập task **Test**", text)
        self.assertIn("[GAP] không lập task API", out)

    def test_fenced_headings_are_ignored(self):
        self.write_spec(
            "# Màn hình 3.6\n\n```md\n## Database\n```\n\n## Message\n- ok\n"
        )
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        text = self.target.read_text(encoding="utf-8")
        self.assertIn("Không lập task **Database**", text)
        self.assertIn("Frontend", text)

    def test_h1_only_spec_still_maps_sections(self):
        self.write_spec("# Màn hình 3.6\n\n# Database\n- bảng\n\n# Business Rules\n- BR-01\n")
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        text = self.target.read_text(encoding="utf-8")
        self.assertIn("Business Logic · scr_3.6", text)
        self.assertIn('mục "Database"', text)

    def test_dependencies_and_waves_are_consistent(self):
        self.write_spec(FULL_SPEC)
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        text = self.target.read_text(encoding="utf-8")
        # DB, FE have no deps -> wave 1; BL, PERM after DB -> wave 2; API after BL/PERM/DB -> wave 3; TEST -> wave 4.
        rows = {
            line.split("|")[2].strip().split(" ·")[0]: line
            for line in text.splitlines()
            if line.startswith("| TASK-")
        }
        self.assertIn("| 1 |", rows["Database"])
        self.assertIn("| 1 |", rows["Frontend"])
        self.assertIn("| 2 |", rows["Business Logic"])
        self.assertIn("| 2 |", rows["Permission"])
        self.assertIn("| 3 |", rows["API"])
        self.assertIn("| 4 |", rows["Test"])
        # Tasks in one wave never depend on each other.
        for line in rows.values():
            cells = [c.strip() for c in line.split("|")]
            wave, depends = cells[5], cells[4]
            for other in rows.values():
                other_id = [c.strip() for c in other.split("|")][1]
                if other_id in depends:
                    other_wave = [c.strip() for c in other.split("|")][5]
                    self.assertLess(int(other_wave), int(wave))

    def test_existing_target_is_not_overwritten(self):
        self.write_spec(FULL_SPEC)
        self.target.parent.mkdir(parents=True)
        self.target.write_text("bản đã có, có thể đã được review", encoding="utf-8")
        code, _, err = self.run_split()
        self.assertEqual(code, 1)
        self.assertIn("không ghi đè", err)
        self.assertEqual(self.target.read_text(encoding="utf-8"), "bản đã có, có thể đã được review")

    def test_explicit_start_id_colliding_with_existing_fails(self):
        self.write_spec(FULL_SPEC)
        other = self.planning / "task-breakdown.md"
        other.parent.mkdir(parents=True, exist_ok=True)
        other.write_text("TASK-0003", encoding="utf-8")
        code, _, err = self.run_split("--start-id", "2")
        self.assertEqual(code, 1)
        self.assertIn("TASK-0003", err)
        self.assertFalse(self.target.exists())

    def test_missing_spec_fails_without_writing(self):
        code, _, err = self.run_split()
        self.assertEqual(code, 1)
        self.assertIn("Không tìm thấy feature spec", err)
        self.assertFalse(self.planning.exists())

    def test_spec_without_any_matching_section_fails(self):
        self.write_spec("# Màn hình 3.6\n\n## Mô tả chung\n- không có gì\n")
        code, _, err = self.run_split()
        self.assertEqual(code, 1)
        self.assertIn("không có mục nào khớp", err)
        self.assertFalse(self.target.exists())

    def test_invalid_screen_code_is_rejected(self):
        self.write_spec(FULL_SPEC)
        errs = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errs):
            code = st.main([str(self.project), "3", "--srs-version", "v4"])
        self.assertEqual(code, 1)
        self.assertIn("Mã màn hình không hợp lệ", errs.getvalue())

    def test_output_never_contains_an_approval_status(self):
        self.write_spec(FULL_SPEC)
        code, _, err = self.run_split()
        self.assertEqual(code, 0, err)
        text = self.target.read_text(encoding="utf-8")
        for forbidden in ("Approved", "Đã duyệt", "Ready"):
            self.assertNotIn(forbidden, text)
