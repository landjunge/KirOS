"""The role catalog gates new profiles while the v1 workspace keeps its existing IDs."""

from __future__ import annotations

import json

import pytest
from kirabridge import kiros_api

from kiros import cli, host, host_commands


def profile(role, *, scope="team", selectable=True):
    return {
        "id": role,
        "scope": scope,
        "team_selectable": selectable,
        "tasks": ["Review work"],
        "permissions": ["Workspace policy applies"],
        "tools": ["Team inbox"],
        "communication": ["Reply in the team"],
        "product": "kiros",
    }


def create_team(capsys):
    assert host_commands.run(["team", "create", "Alpha"]) == 0
    return capsys.readouterr().out.strip()


def test_catalog_shows_only_selectable_team_roles_with_their_profiles(monkeypatch, capsys):
    coordinator, worker = profile("coordinator"), profile("worker")

    def catalog(config=None, *, product=None):
        assert config is None and product == "kiros"
        return [
            coordinator,
            profile("housekeeper", scope="global"),
            profile("reviewer", selectable=False),
            worker,
        ]

    monkeypatch.setattr(kiros_api, "team_role_profiles", catalog, raising=False)
    assert cli.main(["--lang", "en", "host", "member", "roles", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "selectable_role_ids": ["coordinator", "worker"],
        "profiles": [coordinator, worker],
    }
    assert not host.workspace_path().exists()
    assert cli.main(["host", "member", "roles"]) == 0
    output = capsys.readouterr().out
    assert 'communication  ["Reply in the team"]' in output
    assert "housekeeper" not in output and "reviewer" not in output


def test_catalog_revalidates_new_members_and_keeps_old_ids_readable(monkeypatch, capsys):
    profiles = [profile("coordinator"), profile("worker")]
    monkeypatch.setattr(kiros_api, "team_role_profiles", lambda *_a, **_kw: profiles, raising=False)
    team = create_team(capsys)
    assert host_commands.run(["member", "add", team, "--cli", "codex", "--model", "demo"]) == 0
    capsys.readouterr()
    before = host.workspace_path().read_bytes()

    # Even a misclassified entry must not make a global or disabled role selectable.
    profiles[:] = [profile("worker", scope="global"), profile("coordinator", selectable=False)]
    assert host_commands.run(["member", "add", team, "--cli", "qwen"]) == 2
    assert "nicht auswählbar" in capsys.readouterr().err
    assert host_commands.run(["member", "add", team, "--cli", "qwen", "--role", "coordinator"]) == 2
    assert host.workspace_path().read_bytes() == before
    assert host_commands.run(["member", "list", team, "--json"]) == 0
    members = json.loads(capsys.readouterr().out)
    assert len(members) == 1 and members[0]["role"] == "worker" and members[0]["model"] == "demo"


def test_legacy_facade_keeps_wire_ids_and_reports_unknown_profiles(monkeypatch, capsys):
    monkeypatch.delattr(kiros_api, "team_role_profiles", raising=False)
    assert host_commands.run(["member", "roles", "--bridge-config", "missing.toml", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "selectable_role_ids": ["coordinator", "worker"],
        "profiles": None,
    }
    assert host_commands.run(["member", "roles"]) == 0
    assert "keine Rollenprofile" in capsys.readouterr().out
    team = create_team(capsys)
    assert (
        host_commands.run(["member", "add", team, "--cli", "codex", "--role", "coordinator"]) == 0
    )
    assert host_commands.run(["member", "add", team, "--cli", "claude"]) == 0
    assert [member["role"] for member in host.find_team(host.load(), team)["members"]] == [
        "coordinator",
        "worker",
    ]


def test_catalog_uses_an_explicit_operator_config(monkeypatch, capsys):
    settings = object()

    def load(path):
        assert path == "operator.toml"
        return settings

    def catalog(config, *, product):
        assert config is settings and product == "kiros"
        return [profile("worker") | {"tasks": ["check_index"]}]

    monkeypatch.setattr(kiros_api, "load_bridge_config", load)
    monkeypatch.setattr(kiros_api, "team_role_profiles", catalog, raising=False)
    assert host_commands.run(["member", "roles", "--bridge-config", "operator.toml", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["selectable_role_ids"] == ["worker"]
    assert result["profiles"][0]["tasks"] == ["check_index"]
    assert not host.workspace_path().exists()


@pytest.mark.parametrize(
    "broken", [None, lambda *_a, **_kw: None, lambda *_a, **_kw: [{"id": "worker"}]]
)
def test_a_present_but_invalid_export_does_not_enable_legacy_roles(monkeypatch, capsys, broken):
    monkeypatch.setattr(kiros_api, "team_role_profiles", broken, raising=False)
    team = create_team(capsys)
    before = host.workspace_path().read_bytes()
    assert host_commands.run(["member", "roles", "--json"]) == 2
    assert host_commands.run(["member", "add", team, "--cli", "codex"]) == 2
    assert "Rollenkatalog konnte nicht gelesen" in capsys.readouterr().err
    assert host.workspace_path().read_bytes() == before
