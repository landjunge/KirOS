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
    assert row["state"] == "unknown" and row["reason"] == "pid_age_mismatch"


def test_an_hour_old_record_with_a_ten_second_old_process_is_not_running():
    data, one, codex, _, _ = workspace()
    old = record(one, codex, started=NOW - 3600)
    row = states(view(data, [old], age=lambda pid: 10.0))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "pid_age_mismatch"


def test_the_process_age_must_match_in_both_directions():
    data, one, codex, _, _ = workspace()
    assert states(view(data, [record(one, codex)], age=lambda pid: 63.0))["codex"]["state"] == (
        "running"
    )
    for age in (50.0, 70.0, 0.0, 3600.0):
        row = states(view(data, [record(one, codex)], age=lambda pid, age=age: age))["codex"]
        assert row["state"] == "unknown" and row["reason"] == "pid_age_mismatch"


def test_a_start_time_in_the_future_is_unknown():
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, started=NOW + 600)], age=lambda pid: 0.0))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "start_in_future"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), "1", True, [1]])
def test_a_non_finite_or_mistyped_start_time_is_unknown(bad):
    data, one, codex, _, _ = workspace()
    result = view(data, [record(one, codex, started=bad)])
    row = states(result)["codex"]
    assert row["state"] == "unknown" and row["reason"] == "pid_identity_unverified"
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1.0, -0.0001, None, "5"])
def test_a_non_finite_or_negative_process_age_is_unknown(bad):
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex)], age=lambda pid: bad))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "pid_identity_unverified"


def test_a_non_finite_clock_is_unknown():
    data, one, codex, _, _ = workspace()
    result = host_overview.collect(
        data,
        records=[record(one, codex)],
        alive=lambda pid: True,
        age=lambda pid: 60.0,
        now=float("nan"),
    )
    assert states(result)["codex"]["state"] == "unknown"


@pytest.mark.parametrize("pid", [2**31, 2**63, 10**30, -5, 4242.0, "4242"])
def test_an_out_of_range_pid_is_unknown_and_never_probed(pid):
    data, one, codex, _, _ = workspace()
    probed = []
    row = states(
        view(
            data,
            [record(one, codex, pid=pid, generation=f"{pid}-1")],
            alive=lambda p: probed.append(p) or True,
        )
    )["codex"]
    assert row["state"] == "unknown" and row["reason"] == "pid_missing"
    assert probed == []


def test_an_overflowing_probe_is_unknown():
    data, one, codex, _, _ = workspace()

    def overflow(pid):
        raise OverflowError

    row = states(view(data, [record(one, codex)], alive=overflow))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "pid_unreadable"


def test_a_record_with_another_cli_than_the_profile_is_unknown():
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, cli="claude", id="claude#1")]))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "cli_mismatch"


@pytest.mark.parametrize("owner", ["root", None, "", 7, "Python"])
def test_an_unknown_owner_is_unknown(owner):
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, owner=owner)]))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "owner_invalid"


@pytest.mark.parametrize(
    "row",
    [
        "text",
        7,
        None,
        [],
        {},
        {"state": "running"},
        {"id": "", "cli": "codex", "state": "running"},
        {"id": "x#1", "cli": "nope", "state": "running"},
        {"id": "x#1", "cli": "codex", "state": None},
        {"id": 5, "cli": "codex", "state": "running"},
    ],
)
def test_a_defective_row_makes_every_profile_unknown(row):
    data, one, codex, claude, _ = workspace()
    result = view(data, [row])
    assert {p["state"] for t in result["teams"] for p in t["profiles"]} == {"unknown"}
    assert {p["reason"] for t in result["teams"] for p in t["profiles"]} == {"defective_record"}
    json.dumps(result, allow_nan=False)


def test_an_ended_defective_row_does_not_block():
    data, one, codex, _, _ = workspace()
    ended = {"id": "x", "cli": "nope", "state": "ended"}
    assert states(view(data, [ended]))["codex"]["state"] == "free"


@pytest.mark.parametrize("text", ["{}", '"x"', "null", "7"])
def test_a_registry_that_is_not_a_list_is_unreadable(tmp_path, monkeypatch, text):
    data, *_ = workspace()
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    host_session.registry_path().parent.mkdir(parents=True)
    host_session.registry_path().write_text(text)
    result = host_overview.collect(data)
    assert result["registry"] == "unreadable"
    assert {p["state"] for p in result["teams"][0]["profiles"]} == {"unknown"}


def test_a_missing_registry_means_free(tmp_path, monkeypatch):
    data, *_ = workspace()
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    result = host_overview.collect(data)
    assert result["registry"] == "ok"
    assert {p["state"] for p in result["teams"][0]["profiles"]} == {"free"}


def test_json_output_has_no_non_finite_numbers():
    data, one, codex, _, _ = workspace()
    result = view(data, [record(one, codex, started=float("nan"), pid=2**70)])
    json.dumps(result, allow_nan=False)


def test_a_codex_profile_with_a_foreign_bridge_session_is_unknown():
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, bridge_session="claude#99")]))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "identity_conflict"
    assert row["session"]["id"] == "codex#1"


@pytest.mark.parametrize(
    "bridge",
    ["codex#2", "claude#99", "", "codex", 7, ["codex#1"], {"id": "codex#1"}, False],
)
def test_any_bridge_session_that_differs_from_the_id_is_unknown(bridge):
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, bridge_session=bridge)]))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "identity_conflict"


@pytest.mark.parametrize(
    "ident",
    [
        "claude#2",
        "codex",
        "codex#",
        "codex#0",
        "codex#01",
        "Codex#1",
        "codex #1",
        "codex#1x",
        "codex#12345678",
        "#1",
        "codex#1\n",
        None,
        1,
    ],
)
def test_an_id_that_is_not_this_clis_local_identity_is_unknown(ident):
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, id=ident, bridge_session=ident)]))["codex"]
    assert row["state"] in {"unknown"}
    assert row["reason"] in {"identity_invalid", "defective_record"}


@pytest.mark.parametrize("ident", ["codex#1", "codex#2", "codex#42", "codex#1234567"])
def test_valid_local_ids_are_kept(ident):
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, id=ident, bridge_session=ident)]))["codex"]
    assert row["state"] == "running" and row["session"]["id"] == ident


def test_a_command_session_without_a_bridge_session_is_kept():
    data, one, codex, _, _ = workspace()
    row = states(view(data, [record(one, codex, bridge_session=None)]))["codex"]
    assert row["state"] == "running" and row["session"]["bridge_session"] is None


def test_reservations_keep_valid_ids_and_reject_contradictions():
    data, one, codex, _, _ = workspace()
    fine = record(one, codex, state="starting", pid=None, generation=None, bridge_session=None)
    assert states(view(data, [fine]))["codex"]["state"] == "starting"
    bad = record(one, codex, state="launching", pid=None, generation=None, bridge_session="x#1")
    row = states(view(data, [bad]))["codex"]
    assert row["state"] == "unknown" and row["reason"] == "identity_conflict"


def test_two_live_records_claiming_one_identity_are_both_unknown():
    data, one, codex, claude, _ = workspace()
    real = record(
        one,
        claude,
        id="claude#99",
        cli="claude",
        bridge_session="claude#99",
        pid=4343,
        generation="4343-1",
    )
    liar = record(one, codex, bridge_session="claude#99")
    rows = states(view(data, [real, liar]))
    assert rows["codex"]["reason"] == "identity_conflict"
    assert rows["claude"]["state"] == "unknown" and rows["claude"]["reason"] == "identity_duplicate"


def test_an_ended_record_does_not_make_an_identity_duplicate():
    data, one, codex, _, _ = workspace()
    old = record(one, codex, state="ended", pid=1, generation="1-1")
    assert states(view(data, [old, record(one, codex)]))["codex"]["state"] == "running"


def test_an_issued_id_used_in_two_teams_is_a_duplicate():
    data, one, codex, _, two = workspace()
    other = host.add_member(two, "codex")
    twin = record(two, other, pid=4343, generation="4343-1")
    result = view(data, [record(one, codex), twin])
    assert states(result, 0)["codex"]["reason"] == "identity_duplicate"
    assert states(result, 1)["codex"]["reason"] == "identity_duplicate"


def test_command_sessions_numbered_per_team_may_share_an_id():
    data, one, codex, _, two = workspace()
    other = host.add_member(two, "codex")
    mine = record(one, codex, bridge_session=None)
    theirs = record(two, other, bridge_session=None, pid=4343, generation="4343-1")
    result = view(data, [mine, theirs])
    assert states(result, 0)["codex"]["state"] == "running"
    assert states(result, 1)["codex"]["state"] == "running"


def test_command_sessions_with_one_id_in_one_team_are_a_duplicate():
    data, one, codex, claude, _ = workspace()
    other = record(one, claude, id="codex#1", bridge_session=None, pid=4343, generation="4343-1")
    result = view(data, [record(one, codex, bridge_session=None), other])
    assert states(result)["codex"]["reason"] == "identity_duplicate"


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
