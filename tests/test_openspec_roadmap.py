"""zinet.openspec.roadmap: milestones, states, progress and the graph built from them."""
import shutil
from pathlib import Path

import pytest

from zinet import load_graph, render, validate
from zinet.openspec.roadmap import RoadmapError, build_roadmap, load_roadmap, read_milestones, roadmap_text

FIXTURE = Path(__file__).parent / "fixtures" / "openspec_root"
PLAN = """
milestones:
  - id: mvp-1
    goal: Greet people
    target: 2026-12-31
    must:
      - add-greeting
      - {change: polish, size: S}
      - {change: add-farewell, size: M}
    optional:
      - {change: add-mobile, size: L}
  - id: mvp-2
    must: [legacy-fix]
"""


@pytest.fixture
def root(tmp_path):
    shutil.copytree(FIXTURE, tmp_path / "root")
    return tmp_path / "root"


def plan(root, text=PLAN):
    (root / "openspec" / "milestones.yaml").write_text(text)
    return root


def built(root):
    graph = build_roadmap(root).graph
    return {node.id: node for node in graph.nodes()}


# --- the plan file

def test_no_plan_file_means_no_milestones(root):
    assert read_milestones(root) == []
    nodes = built(root)
    assert not [i for i in nodes if i.startswith("milestone:")]
    assert "milestone" not in nodes["change:polish"].meta


def test_plan_is_read_in_order_and_not_modified(root):
    plan(root)
    milestones = read_milestones(root)
    assert [m.id for m in milestones] == ["mvp-1", "mvp-2"]
    assert [(i.change, i.size) for i in milestones[0].must] == [("add-greeting", None), ("polish", "S"), ("add-farewell", "M")]
    assert (milestones[0].goal, milestones[0].target) == ("Greet people", "2026-12-31")
    build_roadmap(root)
    assert (root / "openspec" / "milestones.yaml").read_text() == PLAN


def test_planned_item(root):
    node = built(plan(root))["change:add-mobile"]
    assert node.meta["state"] == "planned" and node.deps == []


@pytest.mark.parametrize("text, problem", [
    ("milestones: [", "invalid YAML"),
    ("- a", "mapping"),
    ("milestones: {}", "list"),
    ("milestones: [{goal: x}]", "id"),
    ("milestones: [{id: a}, {id: a}]", "repeated milestone id 'a'"),
    ("milestones: [{id: a, must: [x], optional: [x]}]", "'x' is listed more than once"),
    ("milestones: [{id: a, must: [x]}, {id: b, must: [x]}]", "'x' is listed more than once"),
    ("milestones: [{id: a, must: [legacy-fix, demo__legacy-fix]}]", "listed more than once"),
    ("milestones: [{id: a, must: [{change: x, size: XL}]}]", "size"),
    ("milestones: [{id: a, must: [{size: S}]}]", "change"),
    ("milestones: [{id: a, optinal: [x]}]", "optinal"),
    ("milestone: []", "milestone"),
])
def test_invalid_plan(root, text, problem):
    with pytest.raises(RoadmapError, match=problem):
        build_roadmap(plan(root, text))


def test_folder_without_openspec_is_an_error(tmp_path):
    with pytest.raises(RoadmapError, match="no openspec"):
        build_roadmap(tmp_path)


# --- states and progress

def test_change_states(root):
    nodes = built(root)
    states = {i.removeprefix("change:"): n.meta["state"] for i, n in nodes.items() if i.startswith("change:")}
    assert states == {
        "add-farewell": "active", "polish": "complete", "add-greeting": "archived", "idea": "active",
        "musing": "active", "demo__legacy-fix": "active"}
    assert nodes["change:add-greeting"].meta["archived_on"] == "2026-12-10"


def test_spec_states_and_modified_by(root):
    nodes = built(root)
    assert nodes["spec:greeting"].meta == {
        "kind": "spec", "state": "published", "path": "specs/greeting/spec.md", "modified_by": ["add-farewell"]}
    assert nodes["spec:greeting"].deps == ["change:add-farewell", "change:add-greeting"]
    assert nodes["spec:farewell"].meta["state"] == "draft" and "path" not in nodes["spec:farewell"].meta
    assert nodes["spec:audit"].deps == []


def test_progress_counts_only_archived_work(root):
    progress = built(plan(root))["milestone:mvp-1"].meta["progress"]
    assert (progress["must_done"], progress["must_total"]) == (1, 3)  # polish is complete, not archived
    assert (progress["optional_done"], progress["optional_total"]) == (0, 1)
    assert progress["remaining"] == {
        "must": {"S": 1, "M": 1, "L": 0, "unsized": 0},
        "optional": {"S": 0, "M": 0, "L": 1, "unsized": 0}}


def test_legacy_prefixed_name_matches(root):
    nodes = built(plan(root))
    assert nodes["milestone:mvp-2"].deps == ["change:demo__legacy-fix"]
    assert nodes["change:demo__legacy-fix"].meta["milestone"] == "mvp-2"
    assert "change:legacy-fix" not in nodes


def test_active_change_takes_a_name_shared_with_an_archived_one(root):
    (root / "openspec" / "changes" / "add-greeting").mkdir()
    nodes = built(root)
    assert nodes["change:add-greeting"].meta["state"] == "active"
    assert nodes["change:2026-12-10-add-greeting"].meta["state"] == "archived"


# --- the graph

def test_documents_are_referenced_by_path(root):
    nodes = built(root)
    assert nodes["change:add-farewell"].deps == [
        "doc:add-farewell/proposal", "doc:add-farewell/design", "doc:add-farewell/tasks",
        "doc:add-farewell/specs/farewell", "doc:add-farewell/specs/greeting"]
    assert nodes["doc:musing/explore"].meta["path"] == "changes/musing/explore.md"
    for node_id, node in nodes.items():
        if node_id.startswith("doc:"):
            assert (root / "openspec" / node.meta["path"]).is_file()


def test_graph_validates_renders_and_is_reproducible(root, tmp_path):
    plan(root)
    text, warnings = roadmap_text(root)
    assert warnings == [] and roadmap_text(root)[0] == text
    assert str(root) not in text
    file = tmp_path / "roadmap.graph.yaml"
    file.write_text("# generated\n" + text)
    graph = load_graph(file)
    assert [i for i in validate(graph) if i.severity == "error"] == []
    assert b"mvp-1" in render(graph, "mermaid")


# --- loading for display

def test_load_roadmap_as_plain_data(root, tmp_path):
    file = tmp_path / "roadmap.graph.yaml"
    file.write_text(roadmap_text(plan(root))[0])
    data = load_roadmap(file)
    first = data["milestones"][0]
    assert (first["id"], first["goal"], first["target"]) == ("mvp-1", "Greet people", "2026-12-31")
    assert first["progress"]["must_total"] == 3
    assert first["must"][2] == {
        "change": "add-farewell", "size": "M", "state": "active", "tasks": {"done": 1, "total": 2}, "archived_on": None}
    assert first["optional"] == [
        {"change": "add-mobile", "size": "L", "state": "planned", "tasks": {"done": 0, "total": 0}, "archived_on": None}]
    assert data["specs"][1] == {
        "id": "farewell", "state": "draft", "path": None, "changes": ["add-farewell"], "modified_by": ["add-farewell"]}
    assert [i["change"] for i in data["unassigned"]] == ["idea", "musing"]


def test_load_rejects_a_graph_that_is_not_a_roadmap(tmp_path):
    file = tmp_path / "other.graph.yaml"
    file.write_text("primitives:\n  - id: a\n")
    with pytest.raises(RoadmapError, match="not a roadmap"):
        load_roadmap(file)
