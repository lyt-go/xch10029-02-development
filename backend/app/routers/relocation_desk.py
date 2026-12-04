"""避让搬迁分户到达与交班清册工作台路由。

路径统一挂在 /api/relocation-desk 下，与通用 /api/{module} 资源路由互不冲突；
业务判断全部在 app.services.relocation_desk 中，路由层只做参数收发。
动作接口沿用全站契约：成功/业务不通过都返回 200 + {ok, message, ...}，
只有编号不存在等资源问题返回 404。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.relocation_desk import (
    DEFAULT_HANDOVER,
    DEFAULT_HAZARD,
    relocation_desk,
)

router = APIRouter(prefix="/api/relocation-desk", tags=["分户到达交班台"])


class TransferPayload(BaseModel):
    家庭编号: str = Field(..., description="家庭编号，如 HH-721")
    转出站点: str | None = Field(default=None, description="转出安置站点编号，如 MV-393")
    转入站点: str = Field(..., description="转入安置站点编号，如 MV-394")
    转站时间: str | None = None
    办理人: str | None = None
    备注: str | None = None


class SignArrivalPayload(BaseModel):
    站点编号: str | None = None
    签收人: str | None = None
    签收时间: str | None = Field(default=None, description="补签对应的实际到达时间")
    登记人: str | None = None
    补签: bool = False
    备注: str | None = None


class FollowupItem(BaseModel):
    家庭编号: str
    处置: str = "签收跟进"  # 签收跟进 / 结清
    去向: str = ""
    去向核实状态: str = ""
    责任人: str = ""
    接站责任人: str = ""
    联系电话: str = ""
    结清方式: str = ""
    结清时间: str = ""
    备注: str = ""


class HandoverPayload(BaseModel):
    交班人: str | None = None
    接班人: str = ""
    接班人职务: str | None = None
    值班席: str | None = None
    交接时间: str | None = None
    跟进条目: list[FollowupItem] = Field(default_factory=list)
    备注: str | None = None


@router.get("/overview")
def desk_overview(hazard_point: str = Query(default=DEFAULT_HAZARD)) -> dict[str, Any]:
    """工作台总览：两个批次、站点、实时到达分类计数与当前交班单状态。"""
    return relocation_desk.overview(hazard_point)


@router.get("/batches")
def list_batches(hazard_point: str | None = Query(default=None)) -> dict[str, Any]:
    """同一隐患点的全部安置批次（含每批分户到达统计）。"""
    items = relocation_desk.batch_summaries(hazard_point)
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/batches/{batch_code}/arrivals")
def batch_arrival_view(batch_code: str) -> dict[str, Any]:
    """为每个安置批次新增的分户到达视图：只含分配给本批次安置记录的家庭。"""
    result = relocation_desk.batch_arrival_view(batch_code)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


@router.get("/families")
def list_families(
    hazard_point: str | None = Query(default=None),
    batch: str | None = Query(default=None, description="批次编号，如 AZ-25002-01"),
    category: str | None = Query(default=None, description="到达分类"),
) -> dict[str, Any]:
    """分户台账列表（出发清册 + 当前到达状态）。"""
    return relocation_desk.list_families(
        hazard_point=hazard_point, batch_code=batch, category=category
    )


@router.get("/gap-roster")
def gap_roster(
    hazard_point: str = Query(default=DEFAULT_HAZARD),
    batch: str | None = Query(default=None),
    handover: str | None = Query(default=None, description="传入交班编号 SH-824 则返回封存清册"),
) -> dict[str, Any]:
    """搬迁缺口清册：默认实时；带 handover 时返回该交班单封存的缺口件。"""
    if handover:
        return relocation_desk.gap_roster_for_handover(handover)
    return relocation_desk.live_gap_roster(hazard_point, batch)


@router.get("/families/{family_code}/link")
def family_link(family_code: str) -> dict[str, Any]:
    """出发清册与接班工作台按家庭编号关联；转站冲突时分列两类责任去向。"""
    result = relocation_desk.family_link(family_code)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


@router.post("/transfers")
def process_transfer(payload: TransferPayload) -> dict[str, Any]:
    """办理一次转站（如 HH-721：MV-393 → MV-394）。转站只算一户。"""
    return relocation_desk.process_transfer(payload.model_dump())


@router.post("/families/{family_code}/sign-arrival")
def sign_arrival(family_code: str, payload: SignArrivalPayload) -> dict[str, Any]:
    """到达签收 / 后续站点补签；跨批次无转站单会被批次隔离规则拒绝。"""
    return relocation_desk.sign_arrival(family_code, payload.model_dump())


@router.get("/handovers/{handover_code}")
def handover_detail(handover_code: str) -> dict[str, Any]:
    """交班清册详情：封存缺口快照、值班席跟进签收与结清记录。"""
    result = relocation_desk.handover_detail(handover_code)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


@router.post("/handovers/{handover_code}/complete")
def complete_handover(handover_code: str, payload: HandoverPayload) -> dict[str, Any]:
    """办理交班：值班席从缺口清册逐条签收跟进家庭/结清已解决户，并封存缺口与时间。"""
    return relocation_desk.complete_handover(handover_code, payload.model_dump())


@router.get("/handovers/{handover_code}/recheck")
def recheck_handover(handover_code: str) -> dict[str, Any]:
    """补签到达后回查原交班记录：封存件与实时件逐项比对 + 哈希校验。"""
    result = relocation_desk.recheck_handover(handover_code)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


@router.get("/reconcile")
def reconcile(
    hazard_point: str = Query(default=DEFAULT_HAZARD),
    handover: str = Query(default=DEFAULT_HANDOVER),
) -> dict[str, Any]:
    """两本账分别核对：应急安置人数（去重）与值班席实际接走名单。"""
    return relocation_desk.reconcile(hazard_point, handover)
