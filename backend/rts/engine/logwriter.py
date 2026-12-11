"""Buffered, masked writer of run log chunks."""

from __future__ import annotations

import logging
import threading
import time

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from rts.db import is_locked_error
from rts.models import LogStream, RunLogChunk
from rts.models.base import utcnow
from rts.security.masking import SecretMasker
from rts.services.runs import SYSTEM_PREFIX, next_log_seq

log = logging.getLogger(__name__)


class LogWriter:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        run_id: int,
        masker: SecretMasker,
        max_bytes: int,
    ) -> None:
        self._factory = session_factory
        self._run_id = run_id
        self._masker = masker
        self._max_bytes = max_bytes
        self._pending: list[tuple[LogStream, str]] = []
        self._written_bytes = 0
        self._truncated = False
        self._seq: int | None = None
        self._lock = threading.Lock()
        self._busy_since: float | None = None

    def write(self, stream: LogStream, text: str) -> None:
        if not text:
            return
        with self._lock:
            if self._truncated:
                return
            text = self._masker.mask(text.replace("\r\n", "\n"))
            remaining = self._max_bytes - self._written_bytes
            if len(text) > remaining:
                text = text[: max(remaining, 0)]
                self._truncated = True
            self._written_bytes += len(text)
            if text:
                self._pending.append((stream, text))
            if self._truncated:
                limit_mb = self._max_bytes / 1_000_000
                self._pending.append(
                    (
                        LogStream.SYSTEM,
                        f"\n{SYSTEM_PREFIX}Log truncado: limite de {limit_mb:g} MB atingido.\n",
                    )
                )

    def system(self, message: str) -> None:
        """System messages bypass the size limit (but are still masked)."""
        with self._lock:
            self._pending.append(
                (LogStream.SYSTEM, self._masker.mask(f"{SYSTEM_PREFIX}{message}\n"))
            )

    def flush(self) -> bool:
        """Write the pending chunks. If SQLite is busy, keep them for the next flush.

        A busy database must never fail the run: the output stays buffered (bounded by
        the log size limit) and is written as soon as the database is free again.
        """
        with self._lock:
            pending, self._pending = self._pending, []
        if not pending:
            return True
        seq_before = self._seq
        try:
            self._write(pending)
        except OperationalError as exc:
            if not is_locked_error(exc):
                raise
            with self._lock:
                self._pending = pending + self._pending
            self._seq = seq_before
            if self._busy_since is None:
                self._busy_since = time.monotonic()
                log.warning(
                    "Execução #%s: banco ocupado; o log será gravado em seguida.", self._run_id
                )
            return False
        if self._busy_since is not None:
            log.info(
                "Execução #%s: log gravado após %.0fs de banco ocupado.",
                self._run_id,
                time.monotonic() - self._busy_since,
            )
            self._busy_since = None
        return True

    def flush_final(self, timeout: float = 300.0) -> bool:
        """Last flush of a run: keep trying while the database is busy."""
        deadline = time.monotonic() + timeout
        while not self.flush():
            if time.monotonic() >= deadline:
                log.error("Execução #%s: não foi possível gravar o fim do log.", self._run_id)
                return False
            time.sleep(1.0)
        return True

    def _write(self, pending: list[tuple[LogStream, str]]) -> None:
        merged: list[tuple[LogStream, str]] = []
        for stream, text in pending:
            if merged and merged[-1][0] is stream:
                merged[-1] = (stream, merged[-1][1] + text)
            else:
                merged.append((stream, text))
        with self._factory() as session:
            if self._seq is None:
                self._seq = next_log_seq(session, self._run_id) - 1
            now = utcnow()
            for stream, text in merged:
                self._seq += 1
                session.add(
                    RunLogChunk(
                        run_id=self._run_id, seq=self._seq, ts=now, stream=stream, content=text
                    )
                )
            session.commit()
