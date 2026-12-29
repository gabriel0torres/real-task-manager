from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from rts.models import RunStatus, RunTrigger
from rts.schemas.runs import RunOut, WorkerStatusOut


class TreeTask(BaseModel):
    id: int
    name: str
    is_active: bool
    is_effectively_active: bool
    running: bool
    last_run_status: RunStatus | None
    last_run_at: datetime | None


class TreeSubcategory(BaseModel):
    id: int
    name: str
    is_active: bool
    is_effectively_active: bool
    has_failure: bool
    tasks: list[TreeTask]


class TreeGroup(BaseModel):
    id: int
    name: str
    is_active: bool
    has_failure: bool
    subcategories: list[TreeSubcategory]


class UpcomingRun(BaseModel):
    task_id: int
    task_name: str
    subcategory_name: str
    group_name: str
    at: datetime


class StatusRun(BaseModel):
    """A running or waiting run, flat and self-explanatory for other systems."""

    run_id: int
    status: RunStatus
    task_id: int
    task_name: str
    subcategory_name: str
    group_name: str
    trigger: RunTrigger
    attempt: int
    created_at: datetime
    scheduled_for: datetime | None
    started_at: datetime | None
    elapsed_seconds: int | None = Field(description="Há quanto tempo está rodando.")
    sequence_id: int | None
    sequence_step: int | None = Field(description="Etapa atual (1..) da sequência.")
    sequence_total: int | None


class StatusOut(BaseModel):
    version: str
    now: datetime
    worker: WorkerStatusOut = Field(description="Motor que executa as tarefas.")
    running: list[StatusRun]
    waiting: list[StatusRun] = Field(description="Na fila ou aguardando nova tentativa.")
    upcoming: list[UpcomingRun] = Field(description="Próximas execuções, em ordem de horário.")


class PeriodStats(BaseModel):
    success: int
    failed: int
    timeout: int
    total: int
    success_rate: float | None


class DashboardStats(BaseModel):
    last_24h: PeriodStats
    last_7d: PeriodStats


class DashboardCounts(BaseModel):
    groups: int
    subcategories: int
    tasks: int
    tasks_active: int
    tasks_paused: int


class DashboardOut(BaseModel):
    running: list[RunOut]
    upcoming: list[UpcomingRun]
    recent_failures: list[RunOut]
    stats: DashboardStats
    counts: DashboardCounts
    worker: WorkerStatusOut
