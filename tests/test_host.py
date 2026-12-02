"""Saved teams, profiles and the layout engine (shared workspace document)."""

from __future__ import annotations

import json
import os

import pytest

from kiros import host, host_commands
from kiros.errors import KirosError


def make_team(name="Team", members=1, cli="codex"):
    with host.edit() as workspace:
        team = host.create_team(workspace, name)
        for index in range(members):
            host.add_member(team, cli, name=f"m{index}")
        return team["id"]


def frames(team_id):
    with host.edit() as workspace:
        return host.pane_frames(host.find_team(workspace, team_id))


def test_create_and_read_back_after_reload():
    team_id = make_team("Alpha", members=2)
    loaded = host.load()
    team = host.find_team(loaded, team_id)
    assert team["name"] == "Alpha"
    assert len(team["members"]) == 2
    assert len(team["layout"]["panes"]) == 2
    assert loaded["selectedTeamID"] == team_id
    # The document is the native {version, workspace} shape.
    raw = json.loads(host.workspace_path().read_text())
    assert raw["version"] == 1 and raw["workspace"]["teams"][0]["id"] == team_id


def test_member_add_creates_slot_and_remove_clears_it():
    team_id = make_team(members=0)
    with host.edit() as workspace:
        team = host.find_team(workspace, team_id)
        member = host.add_member(team, "claude", role="coordinator")
        assert len(team["layout"]["panes"]) == 1
        host.remove_member(team, member["id"])
        assert team["members"] == [] and team["layout"]["panes"] == []
        assert team["layout"]["selectedPaneID"] is None


def test_single_coordinator_rule():
    team_id = make_team(members=0)
    with host.edit() as workspace:
        team = host.find_team(workspace, team_id)
        host.add_member(team, "codex", role="coordinator")
        with pytest.raises(KirosError) as exc:
            host.add_member(team, "claude", role="coordinator")
        assert exc.value.key == "host.coordinators"


def test_empty_name_and_bad_bridge_id_rejected():
    with host.edit() as workspace:
        with pytest.raises(KirosError):
            host.create_team(workspace, "  ")
    team_id = make_team()
    workspace = host.load()
    team = host.find_team(workspace, team_id)
    team["bridgeTeamID"] = "bad id!"
    with pytest.raises(KirosError) as exc:
        host.validate(workspace)
    assert exc.value.key == "host.bridge_team_id"


def test_frame_and_weight_validation():
    team_id = make_team(members=1)
    workspace = host.load()
    team = host.find_team(workspace, team_id)
    pane = team["layout"]["panes"][0]
    pane["frame"] = {"x": 0.5, "y": 0.5, "width": 0.8, "height": 0.2}
    with pytest.raises(KirosError) as exc:
        host.validate(workspace)
    assert exc.value.key == "host.frame"
    pane["frame"] = host.default_frame()
    pane["horizontalWeight"] = 0
    with pytest.raises(KirosError) as exc:
        host.validate(workspace)
    assert exc.value.key == "host.weight"


def test_optimistic_concurrency_aborts_stale_save():
    make_team()
    expected = host.load()
    with host.edit() as workspace:
        host.create_team(workspace, "Other")
    with pytest.raises(KirosError) as exc:
        host.save(expected, expected=expected)
    assert exc.value.key == "host.store_changed"


def test_unsupported_version_and_private_file():
    path = host.workspace_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 99, "workspace": host.empty_workspace()}))
    os.chmod(path, 0o600)
    with pytest.raises(KirosError) as exc:
        host.load()
    assert exc.value.key == "host.store_version"
    os.chmod(path, 0o644)
    with pytest.raises(KirosError) as exc:
        host.load()
    assert exc.value.key == "host.store_private"


def test_single_mode_shows_only_selected():
    team_id = make_team(members=3)
    with host.edit() as workspace:
        team = host.find_team(workspace, team_id)
        host.set_mode(team, "single")
        second = team["layout"]["panes"][1]["id"]
        host.select_pane(team, second)
    result = frames(team_id)
    visible = [f["paneID"] for f in result if f["visible"]]
    assert visible == [second]
    assert result[1]["width"] == 1 and result[1]["height"] == 1


def test_grid_four_panes_is_two_by_two():
    team_id = make_team(members=4)
    with host.edit() as workspace:
        host.set_mode(host.find_team(workspace, team_id), "grid")
    result = frames(team_id)
    assert all(f["visible"] for f in result)
    assert all(abs(f["width"] - 0.5) < 1e-9 and abs(f["height"] - 0.5) < 1e-9 for f in result)
    assert {(round(f["x"], 3), round(f["y"], 3)) for f in result} == {
        (0.0, 0.0),
        (0.5, 0.0),
        (0.0, 0.5),
        (0.5, 0.5),
    }


def test_horizontal_weights_and_vertical_split():
    team_id = make_team(members=2)
    with host.edit() as workspace:
        team = host.find_team(workspace, team_id)
        host.set_mode(team, "horizontal")
        first = team["layout"]["panes"][0]["id"]
        host.resize_pane(team, first, weight=3)
    result = frames(team_id)
    assert abs(result[0]["width"] - 0.75) < 1e-9 and abs(result[1]["width"] - 0.25) < 1e-9
    assert all(f["height"] == 1 for f in result)
    with host.edit() as workspace:
        host.set_mode(host.find_team(workspace, team_id), "vertical")
    result = frames(team_id)
    assert abs(result[0]["height"] - 0.75) < 1e-9 and all(f["width"] == 1 for f in result)


def test_free_mode_uses_stored_frames():
    team_id = make_team(members=1)
    with host.edit() as workspace:
        team = host.find_team(workspace, team_id)
        host.set_mode(team, "free")
        pane = team["layout"]["panes"][0]["id"]
        host.resize_pane(team, pane, frame={"x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4})
    (result,) = frames(team_id)
    assert (result["x"], result["y"], result["width"], result["height"]) == (0.1, 0.2, 0.3, 0.4)


def test_maximize_overrides_mode_and_keeps_slots():
    team_id = make_team(members=3)
    with host.edit() as workspace:
        team = host.find_team(workspace, team_id)
        host.set_mode(team, "grid")
        target = team["layout"]["panes"][2]["id"]
        host.maximize(team, target)
    result = frames(team_id)
    assert len(result) == 3  # slots preserved
    assert [f["paneID"] for f in result if f["visible"]] == [target]
    assert result[2]["width"] == 1 and result[2]["height"] == 1
    with host.edit() as workspace:
        host.maximize(host.find_team(workspace, team_id), None)
    assert all(f["visible"] for f in frames(team_id))


def test_cli_team_member_layout_flow(capsys):
    assert host_commands.run(["team", "create", "Alpha", "--bridge-team", "kirabridge-team"]) == 0
    team_id = capsys.readouterr().out.strip()
    assert (
        host_commands.run(["member", "add", team_id, "--cli", "claude", "--role", "coordinator"])
        == 0
    )
    member_id = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team_id, "--cli", "qwen"]) == 0
    capsys.readouterr()
    assert host_commands.run(["layout", "mode", team_id, "grid"]) == 0
    assert host_commands.run(["layout", "show", team_id, "--json"]) == 0
    shown = json.loads(capsys.readouterr().out)
    assert shown["mode"] == "grid" and len(shown["panes"]) == 2
    assert host_commands.run(["member", "list", team_id, "--json"]) == 0
    members = json.loads(capsys.readouterr().out)
    assert {m["cli"] for m in members} == {"claude", "qwen"}
    assert host_commands.run(["member", "remove", team_id, member_id]) == 0
    assert host_commands.run(["team", "delete", team_id]) == 0
    assert host.load()["teams"] == []


def test_cli_unknown_team_exits_two(capsys):
    assert host_commands.run(["layout", "show", "nope"]) == 2
    assert "nope" in capsys.readouterr().err
