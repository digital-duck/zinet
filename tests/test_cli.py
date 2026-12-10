from pathlib import Path

import pytest

from zinet.cli import main

FIXTURES = Path(__file__).parent / "fixtures"


def test_validate_ok(capsys):
    assert main(["validate", str(FIXTURES / "solver_problem.yaml")]) == 0
    assert "ok (8 nodes)" in capsys.readouterr().out


def test_validate_reports_errors_with_exit_1(tmp_path, capsys):
    bad = tmp_path / "bad.yaml"
    bad.write_text("concepts:\n  - id: x\n    deps: [y]\n  - id: y\n    deps: [x]\n")
    assert main(["validate", str(bad)]) == 1
    assert "error: cycle" in capsys.readouterr().out


def test_slice_writes_yaml_to_stdout(capsys):
    assert main(["slice", str(FIXTURES / "spl_pipeline.yaml"), "step_summarize"]) == 0
    assert "step_summarize" in capsys.readouterr().out


def test_slice_unknown_target_exit_2(capsys):
    assert main(["slice", str(FIXTURES / "spl_pipeline.yaml"), "nope"]) == 2
    assert "unknown node" in capsys.readouterr().err


def test_diff_identical_exit_0(capsys):
    path = str(FIXTURES / "concept_book.yaml")
    assert main(["diff", path, path]) == 0
    assert "no differences" in capsys.readouterr().out


def test_validate_strict_runs_the_optional_checks(tmp_path, capsys):
    f = tmp_path / "g.yaml"
    f.write_text("primitives:\n  - id: p\n  - id: q\nconcepts:\n  - id: a\n    deps: [p]\n  - id: lone\n    deps: [q]\n  - id: root\napplications:\n  - id: z\n    deps: [a, lone, root]\n")
    assert main(["validate", str(f)]) == 0
    assert main(["validate", str(f), "--strict"]) == 1
    out = capsys.readouterr().out
    assert "not_reducible [root]" in out
    assert main(["validate", str(f), "--check", "connected"]) == 0


@pytest.mark.parametrize("command", ["validate", "prettify", "render", "convert"])
def test_malformed_yaml_exits_2_without_a_traceback(tmp_path, capsys, command):
    bad = tmp_path / "bad.yaml"
    bad.write_text("primitives: [\n  - id: a\n")
    assert main([command, str(bad)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("zinet: error:") and "Traceback" not in err


@pytest.mark.parametrize("text", [
    "primitives:\n  - id: a\n  - id: a\n",
    "primitives:\n  - id: a\nconcepts:\n  - id: a\n",
])
def test_validate_reports_a_duplicate_id_within_one_file_with_exit_1(tmp_path, capsys, text):
    f = tmp_path / "dup.yaml"
    f.write_text(text)
    assert main(["validate", str(f)]) == 1
    out = capsys.readouterr().out
    assert "error: duplicate_id [a]" in out and out.count("orphan [a]") == 1


@pytest.mark.parametrize("command", [["slice", "{f}", "a"], ["diff", "{f}", "{f}"]])
def test_slice_and_diff_on_duplicate_ids_exit_2_with_a_clear_message(tmp_path, capsys, command):
    f = tmp_path / "dup.yaml"
    f.write_text("primitives:\n  - id: a\n  - id: a\n")
    assert main([part.format(f=f) for part in command]) == 2
    assert "duplicate node id" in capsys.readouterr().err
