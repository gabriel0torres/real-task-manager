"""SQLite busy ("database is locked"): runs must survive it and never leave orphans."""

from __future__ import annotations

import sqlite3
import threading
import time

import psutil
import pytest

import rts.db
from rts.engine.context import EngineContext
from rts.engine.logwriter import LogWriter
from rts.engine.scheduler import SchedulerEngine
from rts.models import LogStream, Run, RunStatus
from rts.security.masking import SecretMasker
from tests.conftest import API


@pytest.fixture
def short_busy_timeout(app, monkeypatch):
    """Fail fast when locked (0.3 s instead of 30 s), so tests reproduce it quickly."""
    monkeypatch.setattr(rts.db, "SQLITE_BUSY_TIMEOUT_MS", 300)
    app.state.engine.dispose()  # new connections pick up the short timeout


@pytest.fixture
def engine(app):
    eng = SchedulerEngine(
        EngineContext(app.state.settings, app.state.session_factory, app.state.secret_box),
        poll_interval=0.1,
    )
    yield eng
    eng.stop(timeout=20)


def hold_write_lock(app, seconds: float, after: float = 0.0) -> threading.Thread:
    """Another connection takes SQLite's write lock (like a long delete) for a while."""
    path = app.state.engine.url.database

    def hold():
        time.sleep(after)
        conn = sqlite3.connect(path, timeout=5)
        conn.execute("BEGIN IMMEDIATE")
        time.sleep(seconds)
        conn.rollback()
        conn.close()

    thread = threading.Thread(target=hold, daemon=True)
    thread.start()
    return thread


def make_task(make, command: str) -> dict:
    g = make.group("g")
    s = make.subcategory(g["id"], "s")
    return make.task(s["id"], "robo", shell="python", command=command, cron_expressions=[])


def test_run_survives_a_locked_database_and_keeps_its_whole_log(
    app, client, db, make, engine, short_busy_timeout
):
    task = make_task(
        make,
        "import time\n"
        "for i in range(30):\n"
        "    print(f'linha {i}', flush=True)\n"
        "    time.sleep(0.1)\n",
    )
    run_id = client.post(f"{API}/tasks/{task['id']}/run").json()["id"]
    assert engine.dispatch() == [run_id]
    locker = hold_write_lock(app, seconds=1.5, after=0.6)  # in the middle of the run
    assert engine.wait_idle(60)
    locker.join()

    db.expire_all()
    run = db.get(Run, run_id)
    assert run.status is RunStatus.SUCCESS, run.status_reason
    text = client.get(f"{API}/runs/{run_id}/log.txt").text
    lines = [line for line in text.splitlines() if line.startswith("linha ")]
    assert lines == [f"linha {i}" for i in range(30)]  # nothing lost, in order
    assert "Erro interno" not in text


def test_log_writer_keeps_chunks_while_busy(app, short_busy_timeout, make, client):
    task = make_task(make, "print(1)")
    run_id = client.post(f"{API}/tasks/{task['id']}/run").json()["id"]
    writer = LogWriter(app.state.session_factory, run_id, SecretMasker([]), 1_000_000)
    writer.write(LogStream.STDOUT, "antes\n")
    locker = hold_write_lock(app, seconds=1.0)
    time.sleep(0.2)
    assert writer.flush() is False  # busy: kept, not raised
    locker.join()
    assert writer.flush() is True
    assert client.get(f"{API}/runs/{run_id}/log.txt").text == "antes\n"


def test_internal_error_kills_the_task_process(app, client, db, make, engine, monkeypatch):
    task = make_task(make, "import time\nprint('robo aberto', flush=True)\ntime.sleep(60)\n")

    def broken_write(self, stream, text):
        raise RuntimeError("falha simulada ao gravar o log")

    monkeypatch.setattr(LogWriter, "write", broken_write)
    run_id = client.post(f"{API}/tasks/{task['id']}/run").json()["id"]
    engine.dispatch()
    assert engine.wait_idle(30)

    db.expire_all()
    run = db.get(Run, run_id)
    assert run.status is RunStatus.FAILED and "Erro interno do RTS" in run.status_reason
    assert run.pid is not None
    deadline = time.monotonic() + 10
    while psutil.pid_exists(run.pid) and time.monotonic() < deadline:
        time.sleep(0.1)
    alive = psutil.pid_exists(run.pid) and psutil.Process(run.pid).status() != psutil.STATUS_ZOMBIE
    assert not alive, "the task process was left running"
