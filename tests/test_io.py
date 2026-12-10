from pathlib import Path

import pytest
import yaml

from zinet import dump_graph, load_graph

FIXTURES = Path(__file__).parent / "fixtures"


def test_load_fixture():
    graph = load_graph(FIXTURES / "solver_problem.yaml")
    assert len(graph.nodes()) == 8
    assert graph.imports == []


def test_imports_are_merged_relative_to_importing_file(tmp_path):
    (tmp_path / "base.yaml").write_text("primitives:\n  - id: a\n")
    (tmp_path / "main.yaml").write_text(
        "imports: [base.yaml]\nconcepts:\n  - id: c\n    deps: [a]\n"
    )
    graph = load_graph(tmp_path / "main.yaml")
    assert sorted(n.id for n in graph.nodes()) == ["a", "c"]
    assert graph.imports == []


def test_import_cycle_is_an_error(tmp_path):
    (tmp_path / "a.yaml").write_text("imports: [b.yaml]\n")
    (tmp_path / "b.yaml").write_text("imports: [a.yaml]\n")
    with pytest.raises(ValueError, match="import cycle"):
        load_graph(tmp_path / "a.yaml")


def test_duplicate_id_across_files_is_an_error(tmp_path):
    (tmp_path / "base.yaml").write_text("primitives:\n  - id: a\n")
    (tmp_path / "main.yaml").write_text("imports: [base.yaml]\nprimitives:\n  - id: a\n")
    with pytest.raises(ValueError, match="duplicate node id 'a'"):
        load_graph(tmp_path / "main.yaml")


def test_unsupported_version_is_rejected(tmp_path):
    source = tmp_path / "future.yaml"
    source.write_text('version: "2.0"\nprimitives:\n  - id: a\n')
    with pytest.raises(ValueError, match="unsupported graph version '2.0'"):
        load_graph(source)


def test_dump_then_load_round_trips(tmp_path):
    graph = load_graph(FIXTURES / "spl_pipeline.yaml")
    target = tmp_path / "out.yaml"
    dump_graph(graph, target)
    assert load_graph(target) == graph


def test_malformed_yaml_is_a_load_error_naming_file_line_and_column(tmp_path):
    bad = tmp_path / "bad.yaml"
    bad.write_text("primitives: [\n  - id: SECRET_TEXT\n")
    with pytest.raises(ValueError, match=r"bad\.yaml") as info:
        load_graph(bad)
    assert "line" in str(info.value) and "column" in str(info.value)
    assert "SECRET_TEXT" not in str(info.value)


@pytest.mark.parametrize("text", ["[]", "0", "''", "[1]", "just a string"])
def test_a_top_level_that_is_not_a_mapping_is_an_error(tmp_path, text):
    f = tmp_path / "top.yaml"
    f.write_text(text)
    with pytest.raises(ValueError, match="top level must be a mapping"):
        load_graph(f)


@pytest.mark.parametrize("text", ["", "# only a comment\n"])
def test_an_empty_file_is_an_empty_graph(tmp_path, text):
    f = tmp_path / "empty.yaml"
    f.write_text(text)
    assert load_graph(f).nodes() == []


def test_an_unquoted_numeric_version_is_accepted(tmp_path):
    f = tmp_path / "v.yaml"
    f.write_text("version: 1.0\nprimitives:\n  - id: a\n")
    assert load_graph(f).version == "1.0"


def test_an_unsupported_numeric_version_is_still_rejected(tmp_path):
    f = tmp_path / "v.yaml"
    f.write_text("version: 2.0\nprimitives:\n  - id: a\n")
    with pytest.raises(ValueError, match="unsupported graph version"):
        load_graph(f)


def test_a_layer_key_with_no_value_is_an_empty_layer(tmp_path):
    f = tmp_path / "bare.yaml"
    f.write_text("primitives:\nimports:\nconcepts:\n  - id: c\napplications:\n")
    graph = load_graph(f, resolve_imports=False)
    assert graph.primitives == [] and graph.applications == [] and graph.imports == []
    assert [n.id for n in graph.nodes()] == ["c"]


def test_load_errors_name_the_file_and_field_but_do_not_echo_values(tmp_path):
    (tmp_path / "secret.yaml").write_text("primitives:\n  - id: a\n    password: hunter2\n")
    (tmp_path / "main.yaml").write_text("imports: [secret.yaml]\n")
    with pytest.raises(ValueError) as info:
        load_graph(tmp_path / "main.yaml")
    message = str(info.value)
    assert "secret.yaml" in message and "password" in message
    assert "hunter2" not in message


def test_a_file_imported_through_two_paths_is_merged_once(tmp_path):
    (tmp_path / "D.yaml").write_text("primitives:\n  - id: d\n")
    (tmp_path / "B.yaml").write_text("imports: [D.yaml]\nconcepts:\n  - id: b\n    deps: [d]\n")
    (tmp_path / "C.yaml").write_text("imports: [./D.yaml]\nconcepts:\n  - id: c\n    deps: [d]\n")
    (tmp_path / "A.yaml").write_text("imports: [B.yaml, C.yaml]\napplications:\n  - id: a\n    deps: [b, c]\n")
    graph = load_graph(tmp_path / "A.yaml")
    assert [n.id for n in graph.nodes()] == ["d", "b", "c", "a"]


def test_a_file_that_imports_itself_is_still_a_cycle(tmp_path):
    (tmp_path / "a.yaml").write_text("imports: [a.yaml]\n")
    with pytest.raises(ValueError, match="import cycle"):
        load_graph(tmp_path / "a.yaml")


def test_a_cycle_through_an_already_merged_file_is_still_found(tmp_path):
    (tmp_path / "a.yaml").write_text("imports: [b.yaml, c.yaml]\n")
    (tmp_path / "b.yaml").write_text("primitives:\n  - id: x\n")
    (tmp_path / "c.yaml").write_text("imports: [b.yaml, a.yaml]\n")
    with pytest.raises(ValueError, match="import cycle"):
        load_graph(tmp_path / "a.yaml")


def test_a_duplicate_across_files_names_the_files_that_define_it(tmp_path):
    (tmp_path / "deep.yaml").write_text("primitives:\n  - id: a\n")
    (tmp_path / "mid.yaml").write_text("imports: [deep.yaml]\n")
    (tmp_path / "main.yaml").write_text("imports: [mid.yaml]\nprimitives:\n  - id: a\n")
    with pytest.raises(ValueError, match=r"duplicate node id 'a'.*deep\.yaml.*main\.yaml"):
        load_graph(tmp_path / "main.yaml")


def test_duplicates_inside_one_file_load_so_that_validate_can_report_them(tmp_path):
    f = tmp_path / "dup.yaml"
    f.write_text("primitives:\n  - id: a\nconcepts:\n  - id: a\n  - id: b\n    deps: [a]\n  - id: b\n")
    graph = load_graph(f)
    assert [n.id for n in graph.nodes()] == ["a", "a", "b", "b"]


def test_yaml_native_meta_values_survive_a_dump_and_load(tmp_path):
    import datetime

    source = tmp_path / "meta.yaml"
    source.write_text(
        "primitives:\n  - id: a\n    meta: {when: 2024-01-01, at: 2024-01-01 10:30:00, n: 1, nested: {d: [2024-02-02]}}\n"
        "concepts:\n  - id: c\n    deps: [a]\n    edge_types: {a: data_flow}\n"
    )
    graph = load_graph(source)
    assert graph.primitives[0].meta["when"] == datetime.date(2024, 1, 1)
    target = tmp_path / "out.yaml"
    dump_graph(graph, target)
    again = load_graph(target)
    assert again == graph
    assert again.primitives[0].meta["when"] == datetime.date(2024, 1, 1)
    assert again.primitives[0].meta["nested"]["d"] == [datetime.date(2024, 2, 2)]
    assert "data_flow" in target.read_text()


def test_to_yaml_still_accepts_meta_values_built_in_code():
    import datetime
    import decimal

    from zinet import Graph, Node, to_yaml

    meta = {"t": (1, 2), "s": {3}, "d": decimal.Decimal("1.5"), "when": datetime.date(2024, 1, 1)}
    text = to_yaml(Graph(primitives=[Node(id="a", meta=meta)]))
    loaded = yaml.safe_load(text)["primitives"][0]["meta"]
    assert loaded["t"] == [1, 2] and loaded["s"] == [3]
    assert loaded["when"] == datetime.date(2024, 1, 1)
