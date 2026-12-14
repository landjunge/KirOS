"""Host overview: one verified state per saved profile; unknown is never free."""

from __future__ import annotations

import json

import pytest

from kiros import host, host_commands, host_overview, host_session

NOW = 10_000.0


def workspace():
    data = host.empty_workspace()
    one = host.create_team(data, "One", bridge_team_id="bridge-1")
    two = host.create_team(data, "Two")
    return data, one, host.add_member(one, "codex"), host.add_member(one, "claude"), two


def record(team, member, **extra):
    base = {
        "id": "codex#1",
        "cli": "codex",
        "team_id": team["id"],
        "member_id": member["id"],
        "owner": "python",
        "bridge_session": "codex#1",
        "pid": 4242,
        "generation": "4242-1700000000000000000",
        "state": "running",
        "detached": False,
        "started": NOW - 60,
    }
    base.update(extra)
    return base


def view(data, records, *, alive=lambda pid: True, age=lambda pid: 60.0):
    return host_overview.collect(data, records=records, alive=alive, age=age, now=NOW)


def states(result, team_index=0):
    return {row["cli"]: row for row in result["teams"][team_index]["profiles"]}


def test_profile_without_any_record_is_free_and_others_are_independent():
    data, one, codex, claude, _ = workspace()
    rows = states(view(data, [record(one, codex)]))
    assert rows["codex"]["state"] == "running"
    assert rows["codex"]["session"]["pid"] == 4242
    assert rows["codex"]["session"]["generation"].startswith("4242-")
    assert rows["claude"]["state"] == "free" and rows["claude"]["session"] is None


def test_the_same_member_in_another_team_does_not_count():
    data, one, codex, _, two = workspace()
    other = host.add_member(two, "codex")
    result = view(data, [record(two, other, id="codex#1")])
    assert states(result, 0)["codex"]["state"] == "free"
    assert states(result, 1)["codex"]["state"] == "running"


def test_spelling_of_the_workspace_uuid_does_not_change_attribution():
    data, one, codex, _, _ = workspace()
    shouted = record(one, codex, team_id=one["id"].upper(), member_id=codex["id"].upper())
    assert states(view(data, [shouted]))["codex"]["state"] == "running"


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"pid": None}, "pid_missing"),
        ({"pid": 0}, "pid_missing"),
        ({"pid": True}, "pid_missing"),
        ({"generation": None}, "generation_missing"),
        ({"generation": ""}, "generation_missing"),
        ({"generation": "999-1"}, "generation_mismatch"),
        ({"state": "unconfirmed"}, "state_unrecognized"),
        ({"state": "mystery"}, "state_unrecognized"),
    ],
)
def test_unverifiable_records_are_unknown_never_free(changes, reason):
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, **changes)]))["codex"]
    assert row["state"] == "unknown" and row["reason"] == reason


def test_reused_pid_is_unknown():
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex)], age=lambda pid: 86_400.0))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "pid_reused"


def test_unreadable_process_age_is_unknown():
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex)], age=lambda pid: None))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "pid_identity_unverified"


def test_a_missing_start_time_cannot_be_verified():
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, started=None)]))["codex"]
    assert row["state"] == "unknown"


def test_own_child_that_is_gone_is_free_but_a_foreign_holder_is_unknown():
    data, one, codex, _, _ = workspace()
    gone = states(view(data, [record(one, codex)], alive=lambda pid: False))["codex"]
    assert gone["state"] == "free" and gone["session"] is None
    swift = record(one, codex, owner="swift", generation="native-1")
    foreign = states(view(data, [swift], alive=lambda pid: False))["codex"]
    assert foreign["state"] == "unknown" and foreign["reason"] == "pid_gone_foreign"


def test_a_probe_error_is_unknown():
    data, one, codex, _, _ = workspace()

    def broken(pid):
        raise OSError("no")

    row = states(view(data, [record(one, codex)], alive=broken))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "pid_unreadable"


@pytest.mark.parametrize("state", ["starting", "launching"])
def test_reservations_occupy_the_profile(state):
    data, one, codex, _, _ = workspace()
    pending = record(one, codex, state=state, pid=None, generation=None)
    row = states(view(data, [pending]))["codex"]
    assert row["state"] == "starting"


def test_ended_records_free_the_profile():
    data, one, codex, _, _ = workspace()
    assert states(view(data, [record(one, codex, state="ended")]))["codex"]["state"] == "free"


def test_two_live_records_for_one_profile_are_unknown():
    data, one, codex, _, _ = workspace()
    twice = [record(one, codex), record(one, codex, id="codex#2", pid=4343, generation="4343-1")]
    row = states(view(data, twice))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "multiple_sessions"


@pytest.mark.parametrize("missing", [{"team_id": None}, {"member_id": None}, {"member_id": ""}])
def test_a_record_that_may_belong_to_the_profile_blocks_free(missing):
    data, one, codex, claude, _ = workspace()
    loose = record(one, codex, **missing)
    result = states(view(data, [loose]))
    assert result["codex"]["state"] == "unknown"
    assert result["codex"]["reason"] == "unattributed_record"
    assert result["claude"]["state"] == "free"


def test_unattributed_live_records_are_listed_separately():
    data, one, codex, _, _ = workspace()
    stray = record(one, codex, id="grok#1", cli="grok", team_id="elsewhere", member_id="x")
    result = view(data, [stray])
    assert [row["id"] for row in result["unattributed"]] == ["grok#1"]
    assert result["unattributed"][0]["state"] == "unknown"
    assert states(result)["codex"]["state"] == "free"


def test_unreadable_registry_makes_every_profile_unknown(tmp_path, monkeypatch):
    data, *_ = workspace()
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    host_session.registry_path().parent.mkdir(parents=True)
    host_session.registry_path().write_text("{broken")
    result = host_overview.collect(data)
    assert result["registry"] == "unreadable"
    assert {row["state"] for row in result["teams"][0]["profiles"]} == {"unknown"}
    assert all(row["reason"] == "registry_unreadable" for row in result["teams"][0]["profiles"])


def test_collect_never_writes_the_registry(tmp_path, monkeypatch):
    data, one, codex, _, _ = workspace()
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    host_session.write_registry([record(one, codex)])
    before = host_session.registry_path().read_bytes()
    host_overview.collect(data, alive=lambda pid: False, age=lambda pid: None)
    assert host_session.registry_path().read_bytes() == before
    assert json.loads(before)[0]["state"] == "running"


def test_team_carries_its_bridge_link():
    data, *_ = workspace()
    assert view(data, [])["teams"][0]["bridge_team_id"] == "bridge-1"


def test_render_escapes_untrusted_names_and_marks_unknown():
    data, one, codex, claude, _ = workspace()
    codex["name"] = "evil\x1b[31m"
    text = "\n".join(
        host_overview.render(view(data, [record(one, codex, pid=None)]), "Unknown", "No profiles.")
    )
    assert "\x1b" not in text and "\\u001b" in text and "UNKNOWN" in text


def test_process_age_parses_ps_output(monkeypatch):
    class Done:
        returncode = 0
        stdout = " 1-02:03:04\n"

    monkeypatch.setattr(host_overview.subprocess, "run", lambda *a, **k: Done())
    assert host_overview.process_age(1) == ((24 + 2) * 60 + 3) * 60 + 4
    Done.stdout = "   03:04\n"
    assert host_overview.process_age(1) == 184
    Done.stdout = "garbage"
    assert host_overview.process_age(1) is None
    Done.returncode = 1
    Done.stdout = "00:01"
    assert host_overview.process_age(1) is None


def test_process_age_without_ps_is_none(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError

    monkeypatch.setattr(host_overview.subprocess, "run", missing)
    assert host_overview.process_age(1) is None


def test_command_prints_json_and_text(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("KIROS_WORKSPACE_FILE", str(tmp_path / "workspace.json"))
    assert host_commands.run(["team", "create", "Solo"]) == 0
    team_id = capsys.readouterr().out.strip()
    assert host_commands.run(["member", "add", team_id, "--cli", "codex"]) == 0
    capsys.readouterr()
    assert host_commands.run(["overview", team_id, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["teams"][0]["profiles"][0]["state"] == "free"
    assert host_commands.run(["overview"]) == 0
    assert "free" in capsys.readouterr().out
    assert host_commands.run(["overview", "missing"]) == 2
