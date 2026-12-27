"""Launch provenance without a daemon, child, PTY, process probe or live input."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from kiros import host, host_commands, host_origin, host_overview, host_session
from kiros.errors import KirosError


@pytest.fixture
def saved():
    with host.edit() as data:
        team = host.create_team(data, "One", thread_id="td-A", bridge_team_id="kb-A")
        member = host.add_member(team, "codex")
    return data, team, member


def session(team, member, n=1):
    pid = 4200 + n
    generation = f"{pid}-1234"
    return dict(
        id=f"codex#{n}",
        cli="codex",
        owner="python",
        team_id=team["id"],
        member_id=member["id"],
        pid=pid,
        generation=generation,
        started=1000,
        bridge_session=f"codex#{n}",
        state="running",
        origin={**host_origin.snapshot(team, member), "generation": generation},
    )


def overview(data, *rows):
    return host_overview.collect(
        data, records=list(rows), alive=lambda _: True, age=lambda _: 60, now=1060
    )


def profile(data, row):
    return overview(data, row)["teams"][0]["profiles"][0]


def test_two_teams_three_processes_relink_does_not_move_sessions(saved):
    data, team, member = saved
    other = host.create_team(data, "Two", thread_id="td-B", bridge_team_id="kb-B")
    rows = [
        session(team, member),
        session(team, host.add_member(team, "codex"), 2),
        session(other, host.add_member(other, "codex"), 3),
    ]
    before = deepcopy(rows)
    team.update(bridgeTeamID="kb-C", threadID="td-C")
    result = overview(data, *rows)
    first, second = result["teams"]
    assert first["bridge_team_id"] == "kb-C" and first["thread_id"] == "td-C"
    for r in first["profiles"]:
        assert (r["state"], r["reason"]) == ("unknown", "origin_changed")
        b = r["session"]["binding"]
        assert b["changed"] == ["bridge_team_id", "thread_id"]
        assert b["origin"]["bridge_team_id"] == "kb-A" and b["origin"]["thread_id"] == "td-A"
        assert b["live_state"] == "unknown"
    assert second["profiles"][0]["session"]["binding"]["status"] == "matching"
    assert rows == before
    with pytest.raises(KirosError) as err:
        host_commands._confirmed(rows[0], team, None)
    assert err.value.key == "host.session_conflict"


@pytest.mark.parametrize("key", host_origin.FIELDS)
def test_independent_changes_and_partial_records(saved, key):
    data, team, member = saved
    row = session(team, member)
    row["origin"][key] = "changed"
    binding = profile(data, row)["session"]["binding"]
    assert binding["changed"] == [key]
    del row["origin"][key]
    binding = profile(data, row)["session"]["binding"]
    assert binding["status"] == "incomplete" and binding["missing"] == [key]
    assert binding["origin"][key] is None


def test_legacy_and_orphan_are_never_backfilled(saved):
    data, team, member = saved
    row = session(team, member)
    del row["origin"]
    assert profile(data, row)["state"] == "running"
    info = profile(data, row)["session"]["binding"]
    assert info["origin"] is None and info["status"] == "legacy"
    original = session(team, member)
    data["teams"].clear()
    b = overview(data, original)["unattributed"][0]["binding"]
    assert b["origin"]["thread_id"] == "td-A" and b["live_state"] == "unknown"


def test_pane_explicit_or_unique_never_selection(saved):
    data, team, member = saved
    row = session(team, member)
    first = row["origin"]["pane_id"]
    second = host.append_pane(team, member["id"])
    assert host_origin.snapshot(team, member)["pane_id"] is None
    assert host_origin.snapshot(team, member, first.lower())["pane_id"] == first
    assert profile(data, row)["session"]["binding"]["status"] == "matching"
    with pytest.raises(KirosError):
        host_commands._confirmed(row, team, second["id"])
    host.remove_pane(team, first)
    assert profile(data, row)["session"]["binding"]["changed"] == ["pane_id"]
    with pytest.raises(KirosError):
        host_origin.snapshot(team, member, first)


def test_swift_reservation_keeps_original_workspace_after_relink(saved):
    data, team, member = saved
    record = dict(
        id="codex#9",
        bridge_session="codex#9",
        cli="codex",
        owner="swift",
        team_id=team["id"].lower(),
        member_id=member["id"].lower(),
    )
    claimed = host_session.claim_external(record)
    assert claimed["state"] == "starting"
    assert claimed["origin"]["thread_id"] == "td-A"
    # KiraBridge report_start publishes a single generation on the reserved row.
    row = {
        **claimed,
        "state": "running",
        "owner_confirmed": True,
        "pid": 4321,
        "generation": "boot:4321:1000.000000",
        "started": 1000,
        "reserved_at": claimed["started"],
    }
    host_session.write_registry([row])
    info = profile(data, row)["session"]["binding"]
    assert info["status"] == "unconfirmed" and info["origin"]["generation"] == row["generation"]
    assert host_session.read_registry() == [row]
    with host.edit() as edited:
        edited["teams"][0]["threadID"] = "td-B"
    updated = host_session.register_external(
        {**record, "pid": 4321, "generation": row["generation"]}
    )
    assert profile(edited, updated)["session"]["binding"]["changed"] == ["thread_id"]
    assert updated["origin"]["thread_id"] == "td-A"


@pytest.mark.parametrize("managed", [True, False])
def test_capture_before_spawn_and_preserve_across_detach(saved, monkeypatch, managed):
    # This fixture exercises the Linux supervisor, bypassed by the visible Mac host.
    monkeypatch.setattr(host_commands, "platform", "linux")
    data, team, member = saved

    def prepare(*args):
        host_session.claim_external(
            dict(
                id="codex#1",
                cli="codex",
                team_id=team["id"],
                member_id=member["id"],
                owner="python",
            )
        )
        return ["fake"], ".", {}, "codex#1"

    monkeypatch.setattr(host_commands, "_prepare", prepare)
    launched = []

    def spawn(record, *args):
        assert record["origin"] == host_origin.snapshot(team, member)
        launched.append(record)
        raise OSError("synthetic")

    monkeypatch.setattr(host_commands, "_spawn_supervisor", spawn)
    args = SimpleNamespace(
        team=team["id"],
        member=member["id"],
        command=None if managed else "fake",
        workdir=None,
        pane=team["layout"]["panes"][0]["id"],
    )
    with pytest.raises(KirosError):
        host_commands._start_session(args)
    (record,) = launched
    # Fake only the system calls. No process or actual PTY is created.
    monkeypatch.setattr(host_session.pty, "fork", lambda: (4242, 99))
    monkeypatch.setattr(host_session.os, "set_blocking", lambda *_: None)
    child = host_session.HostSession.start(
        ["fake"],
        session_id=record["id"],
        cli="codex",
        team_id=team["id"],
        member_id=member["id"],
        cwd=".",
        origin=record["origin"],
    )
    expected = {**record["origin"], "generation": child.generation}
    assert child.record()["origin"] == expected
    host_session.write_registry([child.record()])
    child.detach()
    host_session._mark_detached(child)
    assert host_session.read_registry()[0]["origin"] == expected
    child.attach()
    child.ended = 2000
    host_session._mark_ended(child)
    assert host_session.read_registry()[0]["origin"] == expected


def test_render_conflicting_thread_safely(saved):
    data, team, member = saved
    row = session(team, member)
    team["threadID"] = "new\n\x1b[31m"
    output = "\n".join(host_overview.render(overview(data, row), "unknown", "empty"))
    assert "start.thread_id=td-A" in output and "changed=thread_id" in output
    assert "\x1b" not in output and "new\n" not in output


@pytest.mark.parametrize("duplicate", ["team", "member"])
def test_ambiguous_names_do_not_select_a_session(saved, duplicate, monkeypatch):
    with host.edit() as data:
        if duplicate == "team":
            host.create_team(data, "One")
        else:
            host.add_member(data["teams"][0], "codex")
    monkeypatch.setattr(host_commands, "_prepare", lambda *_: pytest.fail("ambiguous preparation"))
    assert host_commands.run(["session", "start", "One", "codex"]) == 2
    assert host_session.read_registry() == []


def test_repeated_registration_never_upgrades_a_legacy_row(saved):
    data, team, member = saved
    row = session(team, member)
    del row["origin"]
    row["owner"] = "swift"
    host_session.write_registry([row])
    refreshed = host_session.register_external(row)
    assert "origin" not in refreshed
    assert profile(data, refreshed)["session"]["binding"]["status"] == "legacy"
