from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from rts.api.deps import SessionDep, SettingsDep
from rts.api.routes.runs import run_to_out, worker_status
from rts.schemas.overview import DashboardOut, StatusOut, TreeGroup
from rts.services.overview import build_tree, dashboard_data, status_data
from rts.services.settings import get_default_timezone

router = APIRouter(tags=["Visão geral"])


@router.get(
    "/tree",
    response_model=list[TreeGroup],
    summary="Árvore Grupos > Subcategorias > Tarefas com indicadores de status",
)
def tree(session: SessionDep):
    return build_tree(session)


@router.get(
    "/status",
    response_model=StatusOut,
    summary="Resumo: rodando agora, na fila e próximas execuções",
    description=(
        "Feito para outros sistemas (painéis, bots, monitoramento). Aceita um token de API com "
        "a permissão de consultar: `Authorization: Bearer <token>`."
    ),
)
def status(
    session: SessionDep,
    settings: SettingsDep,
    upcoming: Annotated[
        int, Query(ge=0, le=50, description="Quantas próximas execuções devolver.")
    ] = 10,
):
    tz = get_default_timezone(session, settings.default_timezone)
    return {**status_data(session, tz, upcoming), "worker": worker_status(session)}


@router.get("/dashboard", response_model=DashboardOut, summary="Dados do painel inicial")
def dashboard(session: SessionDep, settings: SettingsDep):
    data = dashboard_data(session, get_default_timezone(session, settings.default_timezone))
    data["running"] = [run_to_out(r) for r in data["running"]]
    data["recent_failures"] = [run_to_out(r) for r in data["recent_failures"]]
    data["worker"] = worker_status(session)
    return data
