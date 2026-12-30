"""zinet.openspec.reader over the fixture root in fixtures/openspec_root."""
import shutil
from pathlib import Path

import pytest

from zinet.openspec.reader import parse_markdown, parse_tasks, read_openspec

FIXTURE = Path(__file__).parent / "fixtures" / "openspec_root"


@pytest.fixture(scope="module")
def spec():
    return read_openspec(FIXTURE)


def by_folder(result):
    return {c.folder: c for c in result.changes}


def test_store_id_and_published_specs(spec):
    assert spec.store == "demo"
    assert [(s.capability, s.path) for s in spec.specs] == [
        ("audit", "specs/audit/spec.md"), ("greeting", "specs/greeting/spec.md")]
    assert spec.warnings == []


def test_active_change_documents_tasks_and_deltas(spec):
    change = by_folder(spec)["add-farewell"]
    assert not change.archived and change.archived_on is None
    assert {k: d.path for k, d in change.documents.items()} == {
        k: f"changes/add-farewell/{k}.md" for k in ("proposal", "design", "tasks")}
    assert [d.capability for d in change.deltas] == ["farewell", "greeting"]
    assert (change.tasks_done, change.tasks_total) == (1, 2)


def test_proposal_only_and_explore_only(spec):
    changes = by_folder(spec)
    for folder, document in (("idea", "proposal"), ("musing", "explore")):
        assert list(changes[folder].documents) == [document]
        assert changes[folder].tasks_total == 0 and changes[folder].deltas == []


def test_archived_change_has_date_and_name(spec):
    change = by_folder(spec)["2026-12-10-add-greeting"]
    assert (change.archived, change.archived_on, change.name) == (True, "2026-12-10", "add-greeting")
    assert change.documents["tasks"].path == "changes/archive/2026-12-10-add-greeting/tasks.md"


def test_security_verify_and_review_are_documents_whose_boxes_are_not_tasks(tmp_path):
    folder = tmp_path / "openspec" / "changes" / "handover"
    folder.mkdir(parents=True)
    for kind in ("review", "verify", "tasks", "security"):
        (folder / f"{kind}.md").write_text("- [x] one\n- [ ] two\n", encoding="utf-8")
    (change,) = read_openspec(tmp_path).changes
    assert list(change.documents) == ["security", "tasks", "verify", "review"]
    assert (change.tasks_done, change.tasks_total) == (1, 2)


def test_scaffolded_change_without_markdown_is_listed(tmp_path):
    (tmp_path / "openspec" / "changes" / "fresh").mkdir(parents=True)
    (tmp_path / "openspec" / "changes" / "archive").mkdir()
    assert [c.folder for c in read_openspec(tmp_path).changes] == ["fresh"]


def test_a_given_file_list_limits_what_is_read():
    files = [FIXTURE / "openspec" / "changes" / "idea" / "proposal.md"]
    result = read_openspec(FIXTURE, files=files)
    assert [c.folder for c in result.changes] == ["idea"] and result.specs == []


def test_unreadable_file_warns_and_reading_continues(monkeypatch):
    real = Path.read_text

    def read_text(self, *args, **kwargs):
        if self.match("specs/audit/spec.md"):
            raise OSError("nope")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)
    result = read_openspec(FIXTURE)
    assert [s.capability for s in result.specs] == ["greeting"]
    assert len(result.warnings) == 1 and "specs/audit/spec.md" in result.warnings[0]


def test_reading_does_not_write(tmp_path):
    root = tmp_path / "root"
    shutil.copytree(FIXTURE, root)
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    read_openspec(root)
    assert {p: p.stat().st_mtime_ns for p in root.rglob("*")} == before


@pytest.mark.parametrize("line, expected", [
    ("- [ ] a", False), ("- [x] a", True), ("- [X] a", True), ("- [ x] a", True), ("- [~] a", False),
    ("- [-] a", False), ("- [] a", False), ("* [x] a", True), ("+ [x] a", True), ("1. [x] a", True),
    ("1) [x] a", True), ("-[x] a", True), ("  - [x]", True),
])
def test_task_lines_counted_like_openspec(line, expected):
    assert [done for done, _ in parse_tasks(line)] == [expected]


@pytest.mark.parametrize("line", ["- [link](u.md)", "- [x](u.md)", "- [ab] a", "> - [x] a", "plain [x]"])
def test_lines_that_are_not_tasks(line):
    assert parse_tasks(line) == []


def test_parse_markdown_reads_requirements_and_scenarios():
    parsed = parse_markdown((FIXTURE / "openspec" / "specs" / "greeting" / "spec.md").read_text())
    assert parsed["purpose"] == "Says hello."
    assert [(r["name"], [s["name"] for s in r["scenarios"]]) for r in parsed["requirements"]] == [("Greet", ["Hello"])]
