"""API tokens that query the system: permissions, reachable endpoints and /status."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from sqlalchemy import inspect, text

from rts.api.deps import TOKEN_LOG_PATHS, TOKEN_READ_PATHS
from rts.db import make_engine
from rts.migrations.runner import alembic_config, upgrade_to_head
from rts.models import ApiToken, RunStatus, RunTrigger, SequenceRun
from rts.services.runs import create_run
from tests.conftest import API


def new_token(client, **body) -> dict:
    """Creates a token; returns the headers that use it."""
    resp = client.post(f"{API}/auth/tokens", json={"name": "painel", **body})
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture
def reader(client) -> dict:
    return new_token(client, can_trigger=False, can_read=True)


def test_default_token_only_triggers(client, anon_client, make):
    _, _, t = make.tree()
    headers = new_token(client)
    info = client.get(f"{API}/auth/tokens").json()[0]
    assert (info["can_trigger"], info["can_read"], info["can_read_logs"]) == (True, False, False)
    assert anon_client.post(f"{API}/trigger/tasks/{t['id']}", headers=headers).status_code == 202
    for path in ("/status", "/runs", "/tasks"):
        assert anon_client.get(API + path, headers=headers).status_code == 403


@pytest.mark.parametrize(
    "body",
    [
        {"can_trigger": False},
        {"can_read_logs": True},
        {"can_read": True, "task_id": 1},
    ],
)
def test_invalid_permission_combinations(client, make, body):
    make.tree()
    resp = client.post(f"{API}/auth/tokens", json={"name": "x", **body})
    assert resp.status_code in (400, 422), resp.text


def test_reader_reads_but_never_writes(client, anon_client, make, db, reader):
    g, s, t = make.tree()
    run = create_run(db, t["id"], RunTrigger.MANUAL)
    db.commit()
    for path in (
        "/status",
        "/dashboard",
        "/tree",
        "/system/worker",
        "/groups",
        f"/groups/{g['id']}",
        f"/groups/{g['id']}/execution-times",
        f"/subcategories/{s['id']}",
        f"/subcategories/{s['id']}/sequences",
        "/tasks",
        f"/tasks/{t['id']}",
        "/runs",
        f"/runs/{run.id}",
    ):
        resp = anon_client.get(API + path, headers=reader)
        assert resp.status_code == 200, (path, resp.text)

    assert anon_client.post(f"{API}/trigger/tasks/{t['id']}", headers=reader).status_code == 403
    assert anon_client.post(f"{API}/groups", json={"name": "x"}, headers=reader).status_code == 403
    assert anon_client.delete(f"{API}/tasks/{t['id']}", headers=reader).status_code == 403
    assert (
        anon_client.post(f"{API}/subcategories/{s['id']}/run-all", headers=reader).status_code
        == 403
    )
    assert client.get(f"{API}/tasks/{t['id']}").status_code == 200


def test_every_other_get_is_closed_to_tokens(app, client, anon_client):
    """A new endpoint must be added on purpose to be readable with a token."""
    headers = new_token(client, can_read=True, can_read_logs=True)
    allowed = {API + path for path in TOKEN_READ_PATHS | TOKEN_LOG_PATHS}
    gets = {path for path, ops in app.openapi()["paths"].items() if "get" in ops}
    assert allowed <= gets
    closed = gets - allowed - {f"{API}/health"}  # health is public
    assert f"{API}/variables" in closed and f"{API}/settings" in closed
    for path in closed:
        url = path.replace("{", "").replace("}", "")
        url = "/".join("1" if part.endswith("_id") else part for part in url.split("/"))
        assert anon_client.get(url, headers=headers).status_code in (401, 403), path


def test_logs_need_their_own_permission(client, anon_client, make, db, reader):
    _, _, t = make.tree()
    run = create_run(db, t["id"], RunTrigger.MANUAL)
    db.commit()
    url = f"{API}/runs/{run.id}/log"
    assert anon_client.get(url, headers=reader).status_code == 403
    with_logs = new_token(client, can_read=True, can_read_logs=True)
    assert anon_client.get(url, headers=with_logs).status_code == 200


def test_invalid_and_revoked_tokens(client, anon_client, reader):
    assert anon_client.get(f"{API}/status").status_code == 401
    bad = {"Authorization": "Bearer rts_invalido"}
    assert anon_client.get(f"{API}/status", headers=bad).status_code == 401
    raw = reader["Authorization"].split()[1]
    assert anon_client.get(f"{API}/status", headers={"X-RTS-Token": raw}).status_code == 200
    token_id = client.get(f"{API}/auth/tokens").json()[0]["id"]
    client.delete(f"{API}/auth/tokens/{token_id}")
    assert anon_client.get(f"{API}/status", headers=reader).status_code == 401


def test_a_token_is_not_raised_to_the_session_that_comes_with_it(client, reader):
    assert client.get(f"{API}/variables").status_code == 200
    assert client.get(f"{API}/variables", headers=reader).status_code == 403


def test_last_used_is_not_written_on_every_poll(client, anon_client, db, reader):
    def last_used():
        db.expire_all()
        return db.query(ApiToken).one().last_used_at

    anon_client.get(f"{API}/status", headers=reader)
    first = last_used()
    assert first is not None
    anon_client.get(f"{API}/status", headers=reader)
    assert last_used() == first
    db.query(ApiToken).one().last_used_at = first - timedelta(minutes=5)
    db.commit()
    anon_client.get(f"{API}/status", headers=reader)
    assert last_used() >= first


def test_status_content(client, anon_client, make, db, reader):
    g, s, t = make.tree()
    waiting = make.task(s["id"], "segunda", cron_expressions=["*/5 * * * *"])
    seq = SequenceRun(
        subcategory_id=s["id"], trigger=RunTrigger.MANUAL, task_ids=[t["id"], waiting["id"]]
    )
    db.add(seq)
    db.flush()
    running = create_run(db, t["id"], RunTrigger.MANUAL)
    running.status = RunStatus.RUNNING
    running.started_at = datetime.now(UTC) - timedelta(seconds=90)
    running.sequence_run_id, running.sequence_index = seq.id, 0
    queued = create_run(db, waiting["id"], RunTrigger.SCHEDULED)
    db.commit()

    body = anon_client.get(f"{API}/status?upcoming=12", headers=reader).json()
    (now_running,) = body["running"]
    assert now_running["run_id"] == running.id
    assert (now_running["group_name"], now_running["subcategory_name"]) == (g["name"], s["name"])
    assert now_running["task_name"] == t["name"]
    assert 85 <= now_running["elapsed_seconds"] <= 120
    assert (now_running["sequence_step"], now_running["sequence_total"]) == (1, 2)
    (in_queue,) = body["waiting"]
    assert in_queue["run_id"] == queued.id
    assert in_queue["elapsed_seconds"] is None and in_queue["sequence_id"] is None
    assert body["worker"]["online"] is False

    # Really the next 12 runs: a frequent task is not cut short after a few.
    times = [u["at"] for u in body["upcoming"]]
    assert len(times) == 12 and times == sorted(times)
    assert sum(u["task_id"] == waiting["id"] for u in body["upcoming"]) >= 11

    assert anon_client.get(f"{API}/status?upcoming=0", headers=reader).json()["upcoming"] == []
    assert anon_client.get(f"{API}/status?upcoming=51", headers=reader).status_code == 422


def test_migration_keeps_existing_tokens_as_trigger_only(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'm.db').as_posix()}")
    insert = (
        "INSERT INTO api_tokens (name, token_hash, prefix, user_id, created_at{cols}) "
        "VALUES ('{name}', '{name}', 'rts_x', 1, '2026-01-01'{vals})"
    )

    def migrate(fn, revision):
        with engine.begin() as conn:
            cfg = alembic_config()
            cfg.attributes["connection"] = conn
            fn(cfg, revision)

    migrate(command.upgrade, "0004")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, username, password_hash, role, is_active, "
                "must_change_password, created_at, updated_at) "
                "VALUES (1, 'admin', 'x', 'admin', 1, 0, '2026-01-01', '2026-01-01')"
            )
        )
        conn.execute(text(insert.format(name="antigo", cols="", vals="")))
    upgrade_to_head(engine)
    with engine.begin() as conn:
        row = conn.execute(text("SELECT can_trigger, can_read, can_read_logs FROM api_tokens"))
        assert tuple(row.one()) == (1, 0, 0)
        cols, vals = ", can_trigger, can_read, can_read_logs", ", 0, 1, 0"
        conn.execute(text(insert.format(name="leitura", cols=cols, vals=vals)))
    migrate(command.downgrade, "0004")
    assert "can_read" not in {c["name"] for c in inspect(engine).get_columns("api_tokens")}
    with engine.begin() as conn:
        revoked = dict(conn.execute(text("SELECT name, revoked_at FROM api_tokens")).all())
    assert revoked["antigo"] is None and revoked["leitura"] is not None
    engine.dispose()
