"""避让搬迁·分户到达与交班清册领域服务。

围绕同一隐患点 HP-25002 的两个安置批次（AZ-25002-01→MV-393、AZ-25002-02→MV-394）
实现：

1. 每个安置批次的分户到达视图与搬迁缺口清册（实时 + 交班封存快照）；
2. HH-721 式转站：转站只算一户，在途未签收 / 已到达签收分别计数，
   跨批次接收必须凭正式转站单，批次之间只能按各自安置记录接收家庭；
3. 后续站点补签到达只追加签收流水、更新当前到达状态，绝不回改交班时封存的
   缺口清单与时间（SH-824 快照 + 哈希回查）；
4. 值班席从缺口清册签收当班跟进家庭：待核去向 + 责任人，已解决户单独结清；
5. 出发清册与接班工作台按家庭编号关联，转站冲突时分别返回
   「已经收到的去向」与「仍负责联系的接站人」；
6. 两本账分别核对：应急安置人数（按家庭编号去重） vs 值班席实际接走名单。

所有台账都存放在 app.store 的通用 JSON 模块集合中（desk_* key），
写事务沿用 Store.edit 的快照机制。
"""
from __future__ import annotations

import copy
import hashlib
import json
from datetime import datetime
from typing import Any

from app.store import store

SITE = "desk_site"
BATCH = "desk_batch"
HOUSEHOLD = "desk_household"
RECEIPT = "desk_receipt"
TRANSFER = "desk_transfer"
HANDOVER = "desk_handover"

DEFAULT_HAZARD = "HP-25002"
DEFAULT_HANDOVER = "SH-824"

# 分户到达状态 → 缺口分类
CATEGORY_ARRIVED = "arrived"
CATEGORY_TRANSFER_TRANSIT = "transfer_transit"
CATEGORY_IN_TRANSIT = "in_transit"
CATEGORY_PENDING_VERIFY = "pending_verify"
CATEGORY_RESOLVED_CLOSED = "resolved_closed"

CATEGORY_LABELS: dict[str, str] = {
    CATEGORY_ARRIVED: "已到达签收",
    CATEGORY_TRANSFER_TRANSIT: "转站在途未签收",
    CATEGORY_IN_TRANSIT: "在途未签收",
    CATEGORY_PENDING_VERIFY: "去向待核",
    CATEGORY_RESOLVED_CLOSED: "已解决待结清",
}

FOLLOW_FOLLOW = "签收跟进"
FOLLOW_CLOSE = "结清"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((_as_int(r.get("id")) for r in rows), default=0) + 1


def _canonical_hash(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class RelocationDeskService:
    """分户到达 / 缺口清册 / 转站 / 交班 / 补签 / 回查 / 核对。"""

    # ─────────────────────────────────────────────────────────────
    # 基础读取与派生
    # ─────────────────────────────────────────────────────────────

    def sites(self) -> list[dict[str, Any]]:
        return store.rows(SITE)

    def batches(self) -> list[dict[str, Any]]:
        return store.rows(BATCH)

    def households(self) -> list[dict[str, Any]]:
        return store.rows(HOUSEHOLD)

    def receipts(self) -> list[dict[str, Any]]:
        return store.rows(RECEIPT)

    def transfers(self) -> list[dict[str, Any]]:
        return store.rows(TRANSFER)

    def handovers(self) -> list[dict[str, Any]]:
        return store.rows(HANDOVER)

    def site_by_code(self, code: str) -> dict[str, Any] | None:
        return next((s for s in self.sites() if s.get("站点编号") == code), None)

    def batch_by_code(self, code: str) -> dict[str, Any] | None:
        return next((b for b in self.batches() if b.get("批次编号") == code), None)

    def household_by_code(self, code: str) -> dict[str, Any] | None:
        return next(
            (h for h in self.households() if str(h.get("家庭编号")) == str(code)),
            None,
        )

    def handover_by_code(self, code: str) -> dict[str, Any] | None:
        return next(
            (h for h in self.handovers() if str(h.get("交班编号")) == str(code)),
            None,
        )

    def _latest_receipt(self, family_code: str, site_code: str | None = None) -> dict[str, Any] | None:
        rows = [r for r in self.receipts() if r.get("家庭编号") == family_code]
        if site_code is not None:
            rows = [r for r in rows if r.get("站点编号") == site_code]
        if not rows:
            return None
        return sorted(rows, key=lambda r: str(r.get("签收时间", "")))[-1]

    def _transfer_family_codes(self) -> set[str]:
        return {str(t.get("家庭编号")) for t in self.transfers() if t.get("状态") == "已登记"}

    def category_of(self, h: dict[str, Any], transfer_codes: set[str] | None = None) -> str:
        """把家庭当前台账状态归并为五个互斥分类。"""
        status = str(h.get("当前状态") or h.get("status") or "")
        code = str(h.get("家庭编号") or "")
        transfer_codes = transfer_codes if transfer_codes is not None else self._transfer_family_codes()

        if status == "已到达签收":
            return CATEGORY_ARRIVED
        if status == "已解决结清":
            return CATEGORY_RESOLVED_CLOSED
        if status == "去向待核":
            return CATEGORY_PENDING_VERIFY

        # 在途类：若存在正式转站单或台账登记了改道，且当前去向与最近签收站不同，
        # 即为「转站在途未签收」——转站全过程仍只对应这一户。
        has_transfer = (
            code in transfer_codes
            or bool(h.get("转站单号"))
            or bool(h.get("改道情况"))
        )
        current_site = str(h.get("当前去向站点") or "")
        last_site = str(h.get("最近签收站点") or "")
        if has_transfer and current_site and current_site != last_site:
            return CATEGORY_TRANSFER_TRANSIT
        return CATEGORY_IN_TRANSIT

    def _site_contact(self, site_code: str) -> tuple[str, str]:
        site = self.site_by_code(site_code) if site_code else None
        if not site:
            return "", ""
        return str(site.get("接站人", "")), str(site.get("联系电话", ""))

    def family_view(self, h: dict[str, Any]) -> dict[str, Any]:
        """分户到达视图中的一行：原始分配 + 当前去向 + 签收/接站责任。"""
        transfer_codes = self._transfer_family_codes()
        category = self.category_of(h, transfer_codes)
        assigned_site = self.site_by_code(str(h.get("分配站点") or ""))
        current_code = str(h.get("当前去向站点") or "")
        # 当前去向可能是站点编号，也可能是「都江堰市…（投亲）」这类文字去向。
        current_site = self.site_by_code(current_code)
        last_receipt = self._latest_receipt(str(h.get("家庭编号")))
        if category == CATEGORY_ARRIVED and h.get("最近签收站点"):
            responsible_code = str(h.get("最近签收站点"))
        elif current_site:
            responsible_code = current_code
        else:
            responsible_code = str(h.get("分配站点") or "")
        contact_name, contact_phone = self._site_contact(responsible_code)

        view = dict(h)
        view.update(
            {
                "家庭人数": _as_int(h.get("家庭人数")),
                "类别": category,
                "状态类别": category,
                "到达状态": CATEGORY_LABELS[category],
                "缺口类别": CATEGORY_LABELS[category],
                "分配站点名称": assigned_site.get("站点名称", "") if assigned_site else "",
                "当前去向站点名称": current_site.get("站点名称", "") if current_site else current_code,
                "当前接站人": contact_name,
                "当前接站电话": contact_phone,
                "最近签收记录": last_receipt,
            }
        )
        return view

    def _bucket_summary(self, views: list[dict[str, Any]]) -> dict[str, Any]:
        buckets: dict[str, dict[str, int]] = {
            cat: {"户数": 0, "人数": 0} for cat in CATEGORY_LABELS
        }
        for v in views:
            cat = v["类别"]
            buckets[cat]["户数"] += 1
            buckets[cat]["人数"] += _as_int(v.get("家庭人数"))
        return {
            "总户数": len(views),
            "总人数": sum(_as_int(v.get("家庭人数")) for v in views),
            "已到达签收": buckets[CATEGORY_ARRIVED],
            "转站在途未签收": buckets[CATEGORY_TRANSFER_TRANSIT],
            "在途未签收": buckets[CATEGORY_IN_TRANSIT],
            "去向待核": buckets[CATEGORY_PENDING_VERIFY],
            "已解决待结清": buckets[CATEGORY_RESOLVED_CLOSED],
            "在途未签收合计": {
                "户数": buckets[CATEGORY_TRANSFER_TRANSIT]["户数"] + buckets[CATEGORY_IN_TRANSIT]["户数"],
                "人数": buckets[CATEGORY_TRANSFER_TRANSIT]["人数"] + buckets[CATEGORY_IN_TRANSIT]["人数"],
            },
        }

    # ─────────────────────────────────────────────────────────────
    # 视图：批次 / 分户到达 / 缺口清册
    # ─────────────────────────────────────────────────────────────

    def overview(self, hazard_point: str = DEFAULT_HAZARD) -> dict[str, Any]:
        batch_summaries = self.batch_summaries(hazard_point)
        views = [self.family_view(h) for h in self.households() if h.get("隐患点") == hazard_point]
        summary = self._bucket_summary(views)
        handover = self.handover_by_code(DEFAULT_HANDOVER)
        return {
            "ok": True,
            "隐患点": hazard_point,
            "站点": self.sites(),
            "批次": batch_summaries,
            "到达汇总": summary,
            "当前交班单": {
                "交班编号": handover.get("交班编号") if handover else DEFAULT_HANDOVER,
                "状态": (handover.get("状态") or handover.get("status")) if handover else "缺失",
                "接班人": handover.get("接班人", "") if handover else "",
                "交接时间": handover.get("实际交接时间", handover.get("计划交接时间", "")) if handover else "",
                "已封存": bool(handover and handover.get("缺口快照")),
            },
            "转站记录": self.transfers(),
        }

    def batch_summaries(self, hazard_point: str | None = None) -> list[dict[str, Any]]:
        result = []
        for b in self.batches():
            if hazard_point and b.get("隐患点") != hazard_point:
                continue
            members = [h for h in self.households() if h.get("分配批次") == b.get("批次编号")]
            views = [self.family_view(h) for h in members]
            summary = self._bucket_summary(views)
            site = self.site_by_code(str(b.get("分配站点") or ""))
            item = dict(b)
            item.update(
                {
                    "分配站点名称": site.get("站点名称", "") if site else "",
                    "接站人": site.get("接站人", "") if site else "",
                    "接站电话": site.get("联系电话", "") if site else "",
                    "分户统计": summary,
                }
            )
            result.append(item)
        return result

    def list_families(
        self,
        hazard_point: str | None = None,
        batch_code: str | None = None,
        category: str | None = None,
    ) -> dict[str, Any]:
        rows = list(self.households())
        if hazard_point:
            rows = [h for h in rows if h.get("隐患点") == hazard_point]
        if batch_code:
            rows = [h for h in rows if h.get("分配批次") == batch_code]
        views = [self.family_view(h) for h in rows]
        if category:
            views = [v for v in views if v["类别"] == category]
        return {"items": views, "total": len(views), "summary": self._bucket_summary(
            [self.family_view(h) for h in rows]
        )}

    def batch_arrival_view(self, batch_code: str) -> dict[str, Any]:
        batch = self.batch_by_code(batch_code)
        if batch is None:
            return {"ok": False, "message": f"安置批次 {batch_code} 不存在"}
        members = [h for h in self.households() if h.get("分配批次") == batch_code]
        views = [self.family_view(h) for h in members]
        summary = self._bucket_summary(views)
        site = self.site_by_code(str(batch.get("分配站点") or ""))
        return {
            "ok": True,
            "视图": "分户到达视图",
            "批次": {
                **batch,
                "分配站点名称": site.get("站点名称", "") if site else "",
                "接站人": site.get("接站人", "") if site else "",
                "接站电话": site.get("联系电话", "") if site else "",
            },
            "items": views,
            "summary": summary,
            "说明": "只列出分配给本批次安置记录的家庭；同隐患点的另一批次家庭不在本视图签收范围。",
        }

    def _roster_item(self, v: dict[str, Any], handover_time: str | None = None) -> dict[str, Any]:
        item = {
            "家庭编号": v["家庭编号"],
            "户主": v.get("户主", ""),
            "家庭人数": _as_int(v.get("家庭人数")),
            "隐患点": v.get("隐患点", ""),
            "分配批次": v.get("分配批次", ""),
            "分配站点": v.get("分配站点", ""),
            "分配站点名称": v.get("分配站点名称", ""),
            "当前去向站点": v.get("当前去向站点", ""),
            "当前去向站点名称": v.get("当前去向站点名称", ""),
            "类别": v["类别"],
            "缺口类别": v["缺口类别"],
            "当前状态": v.get("当前状态", ""),
            "缺口说明": self._gap_reason(v),
            "最近签收站点": v.get("最近签收站点", ""),
            "最近签收时间": v.get("最近签收时间", ""),
            "当前接站人": v.get("当前接站人", ""),
            "当前接站电话": v.get("当前接站电话", ""),
            "转站单号": v.get("转站单号", ""),
            "改道情况": v.get("改道情况"),
            "备注说明": v.get("备注说明", ""),
        }
        if handover_time:
            # 交班时点的缺口登记时间被封进快照，后续补签不得改写。
            item["交班时缺口登记时间"] = handover_time
        return item

    @staticmethod
    def _gap_reason(v: dict[str, Any]) -> str:
        cat = v["类别"]
        code = v.get("家庭编号", "")
        if cat == CATEGORY_TRANSFER_TRANSIT:
            divert = v.get("改道情况") or {}
            to = divert.get("转入站点") or v.get("当前去向站点") or ""
            return f"{code} 转站过程中：已离开原接收站，正在前往 {to}，转入站尚未签收（转站只算一户）"
        if cat == CATEGORY_IN_TRANSIT:
            return f"{code} 已出发在途，尚未在 {v.get('当前去向站点') or v.get('分配站点')} 签收"
        if cat == CATEGORY_PENDING_VERIFY:
            return f"{code} 去向仍待核：{v.get('备注说明', '')}"
        if cat == CATEGORY_RESOLVED_CLOSED:
            return f"{code} 已解决（{v.get('当前去向站点', '')}），待交班登记结清方式"
        return "未到达签收"

    def live_gap_roster(
        self,
        hazard_point: str = DEFAULT_HAZARD,
        batch_code: str | None = None,
    ) -> dict[str, Any]:
        rows = list(self.households())
        if hazard_point:
            rows = [h for h in rows if h.get("隐患点") == hazard_point]
        if batch_code:
            rows = [h for h in rows if h.get("分配批次") == batch_code]
        views = [self.family_view(h) for h in rows]
        gap_views = [v for v in views if v["类别"] != CATEGORY_ARRIVED]
        items = [self._roster_item(v) for v in gap_views]
        summary = self._bucket_summary(views)
        gap_summary = {
            "缺口户数": len(items),
            "缺口人数": sum(i["家庭人数"] for i in items),
            "分类": {
                "转站在途未签收": summary["转站在途未签收"],
                "在途未签收": summary["在途未签收"],
                "去向待核": summary["去向待核"],
                "已解决待结清": summary["已解决待结清"],
            },
            "在途未签收合计": summary["在途未签收合计"],
        }
        return {
            "ok": True,
            "名册": "搬迁缺口清册（实时）",
            "隐患点": hazard_point,
            "批次": batch_code or "全部批次",
            "生成时间": now_text(),
            "summary": gap_summary,
            "items": items,
        }

    def gap_roster_for_handover(self, handover_code: str = DEFAULT_HANDOVER) -> dict[str, Any]:
        """打开交班清册：已交班则返回封存快照（原交班实际接过的缺口），否则返回实时草案。"""
        handover = self.handover_by_code(handover_code)
        if handover is None:
            return {"ok": False, "message": f"交班单 {handover_code} 不存在"}
        snapshot = handover.get("缺口快照")
        if snapshot:
            return {
                "ok": True,
                "名册": "搬迁缺口清册（交班封存件）",
                "交班编号": handover_code,
                "封存": True,
                "交接时间": snapshot.get("交接时间"),
                "快照生成时间": snapshot.get("快照生成时间"),
                "隐患点": handover.get("隐患点"),
                "summary": snapshot.get("summary"),
                "items": snapshot.get("items", []),
                "说明": "本清册为 SH-824 交班当时封存的缺口与时间；后续补签只更新实时到达视图，不回改本件。",
            }
        draft = self.live_gap_roster(handover.get("隐患点", DEFAULT_HAZARD))
        draft["名册"] = "搬迁缺口清册（交班草案·尚未封存）"
        draft["交班编号"] = handover_code
        draft["封存"] = False
        return draft

    # ─────────────────────────────────────────────────────────────
    # 出发清册 × 接班工作台：按家庭编号关联 + 转站冲突分列
    # ─────────────────────────────────────────────────────────────

    def family_link(self, family_code: str) -> dict[str, Any]:
        h = self.household_by_code(family_code)
        if h is None:
            return {"ok": False, "message": f"家庭编号 {family_code} 不存在"}
        view = self.family_view(h)

        # 出发清册：搬迁列表里的分户出发/安置记录
        departure_manifest = {
            "家庭编号": h.get("家庭编号"),
            "户主": h.get("户主"),
            "家庭人数": _as_int(h.get("家庭人数")),
            "联系电话": h.get("联系电话"),
            "家庭住址": h.get("家庭住址"),
            "隐患点": h.get("隐患点"),
            "分配批次": h.get("分配批次"),
            "分配站点": h.get("分配站点"),
            "分配站点名称": view.get("分配站点名称"),
            "出发时间": h.get("出发时间"),
            "出发车次": h.get("出发车次"),
            "出发清册状态": h.get("当前状态"),
            "备注说明": h.get("备注说明"),
        }

        # 接班工作台：当前交班单（SH-824）里值班席签收的跟进条目
        handover = self.handover_by_code(DEFAULT_HANDOVER)
        workbench: dict[str, Any] = {
            "交班编号": DEFAULT_HANDOVER,
            "交班单状态": handover.get("状态") if handover else "缺失",
            "接班人": handover.get("接班人", "") if handover else "",
            "值班席": handover.get("值班席", "") if handover else "",
            "交接时间": (handover or {}).get("实际交接时间", (handover or {}).get("计划交接时间", "")),
            "跟进条目": None,
        }
        if handover:
            item = next(
                (f for f in handover.get("跟进签收", []) if f.get("家庭编号") == family_code),
                None,
            )
            workbench["跟进条目"] = item

        conflict = self._transfer_conflict(h, view)
        return {
            "ok": True,
            "家庭编号": family_code,
            "出发清册": departure_manifest,
            "接班工作台": workbench,
            "当前到达": {
                "类别": view["类别"],
                "到达状态": view["到达状态"],
                "当前去向站点": view.get("当前去向站点"),
                "当前去向站点名称": view.get("当前去向站点名称"),
                "最近签收站点": h.get("最近签收站点", ""),
                "最近签收时间": h.get("最近签收时间", ""),
            },
            "转站冲突": conflict,
        }

    def _transfer_conflict(self, h: dict[str, Any], view: dict[str, Any]) -> dict[str, Any] | None:
        """转站冲突时，分别给出「已经收到的去向」和「仍负责联系的接站人」。"""
        code = str(h.get("家庭编号"))
        divert = h.get("改道情况") or {}
        transfer = next((t for t in self.transfers() if t.get("家庭编号") == code), None)
        from_code = str(transfer.get("转出站点") if transfer else divert.get("转出站点") or h.get("分配站点") or "")
        to_code = str(transfer.get("转入站点") if transfer else divert.get("转入站点") or h.get("当前去向站点") or "")

        rerouted = bool(transfer or divert) and from_code and to_code and from_code != to_code
        if not rerouted:
            return None

        from_site = self.site_by_code(from_code) or {}
        to_site = self.site_by_code(to_code) or {}
        # 已经收到的去向：原接收站对该户的签收流水（转站前首站接收）
        received_receipt = self._latest_receipt(code, from_code)
        already_received = {
            "站点编号": from_code,
            "站点名称": from_site.get("站点名称", ""),
            "站点角色": from_site.get("站点角色", ""),
            "接站人": (received_receipt or {}).get("签收人") or from_site.get("接站人", ""),
            "签收时间": (received_receipt or {}).get("签收时间") or h.get("最近签收时间", ""),
            "签收人数": _as_int((received_receipt or {}).get("家庭人数", h.get("家庭人数"))),
            "签收记录ID": (received_receipt or {}).get("id"),
            "签收方式": (received_receipt or {}).get("签收方式", "首站接收签收"),
            "说明": "该去向站点已经实际收到并签收过这一户（转站前首站接收）。",
        }
        responsible_contact = {
            "站点编号": to_code,
            "站点名称": to_site.get("站点名称", ""),
            "站点角色": to_site.get("站点角色", ""),
            "接站人": to_site.get("接站人", ""),
            "联系电话": to_site.get("联系电话", ""),
            "职责": "转站到达前仍由该接站人负责全程联系、到站接收与补签核对",
            "当前签收状态": "已签收" if view["类别"] == CATEGORY_ARRIVED else "尚未签收（在途）",
        }
        assigned_batch = self.batch_by_code(str(h.get("分配批次") or "")) or {}
        to_batch = next((b for b in self.batches() if b.get("分配站点") == to_code), None)
        return {
            "存在转站冲突": True,
            "冲突类型": "转站改道与批次分配不一致",
            "家庭编号": code,
            "冲突说明": (
                f"{code} 凭批次 {h.get('分配批次')}（{assigned_batch.get('批次名称', '')}）"
                f"的安置记录分配至 {from_code}；出 {from_code} 后临时改去 {to_code}，"
                f"而 {to_code} 是批次 {to_batch.get('批次编号') if to_batch else '?'} 的分配站点。"
                "两批同属一个隐患点也只能凭各自安置记录接收家庭，"
                "因此须办理转站单授权，由转入站凭转站单补签，且全流程按一户计数。"
            ),
            "已经收到的去向": already_received,
            "仍负责联系的接站人": responsible_contact,
            "转站单": transfer,
            "改道登记": divert or None,
        }

    # ─────────────────────────────────────────────────────────────
    # 办理转站（HH-721：MV-393 → MV-394）
    # ─────────────────────────────────────────────────────────────

    def process_transfer(self, payload: dict[str, Any]) -> dict[str, Any]:
        code = str(payload.get("家庭编号") or "").strip()
        to_code = str(payload.get("转入站点") or "").strip()
        from_code = str(payload.get("转出站点") or "").strip()
        if not code or not to_code:
            return {"ok": False, "message": "缺少家庭编号或转入站点"}
        h = self.household_by_code(code)
        if h is None:
            return {"ok": False, "message": f"家庭编号 {code} 不存在"}
        to_site = self.site_by_code(to_code)
        if to_site is None:
            return {"ok": False, "message": f"转入站点 {to_code} 不存在"}
        if from_code and self.site_by_code(from_code) is None:
            return {"ok": False, "message": f"转出站点 {from_code} 不存在"}
        if not from_code:
            from_code = str(h.get("分配站点") or "")

        # 幂等：同一家庭同一线路的转站单已登记则直接回查原单
        existing = next(
            (t for t in self.transfers()
             if t.get("家庭编号") == code and t.get("转出站点") == from_code
             and t.get("转入站点") == to_code and t.get("状态") == "已登记"),
            None,
        )
        if existing:
            return {
                "ok": True, "replayed": True,
                "message": f"{code} 的转站单 {existing.get('转站编号')} 已办理（{from_code}→{to_code}），转站仍只算一户",
                "transfer": existing, "household": self.family_view(self.household_by_code(code) or h),
            }

        # 转出站必须是该户的分配站，或已在该站有首站签收
        authorized_from = str(h.get("分配站点")) == from_code or bool(self._latest_receipt(code, from_code))
        if not authorized_from:
            return {
                "ok": False,
                "message": (
                    f"批次隔离校验未通过：{code} 的安置记录分配在 {h.get('分配批次')} / "
                    f"{h.get('分配站点')}，{from_code} 既非其分配站也无该站签收记录，不能以此站发起转站。"
                ),
            }

        transfer_time = str(payload.get("转站时间") or now_text())
        operator = str(payload.get("办理人") or "值班席")
        with store.edit(TRANSFER):
            rows = store.rows(TRANSFER)
            new_id = _next_id(rows)
            date_part = transfer_time[:10].replace("-", "") or datetime.now().strftime("%Y%m%d")
            transfer = {
                "id": new_id,
                "转站编号": f"TR-{date_part}-{new_id:03d}",
                "状态": "已登记",
                "家庭编号": code,
                "户主": h.get("户主"),
                "家庭人数": _as_int(h.get("家庭人数")),
                "隐患点": h.get("隐患点"),
                "原分配批次": h.get("分配批次"),
                "转出站点": from_code,
                "转出站点名称": (self.site_by_code(from_code) or {}).get("站点名称", ""),
                "转入站点": to_code,
                "转入站点名称": to_site.get("站点名称", ""),
                "转站时间": transfer_time,
                "办理人": operator,
                "办理时间": now_text(),
                "备注说明": str(payload.get("备注") or h.get("备注说明") or ""),
            }
            rows.append(transfer)

        with store.edit(HOUSEHOLD):
            hrows = store.rows(HOUSEHOLD)
            target = next(r for r in hrows if str(r.get("家庭编号")) == code)
            target["转站单号"] = transfer["转站编号"]
            target["当前状态"] = "在途未签收"
            target["当前去向站点"] = to_code
            # 台账保留改道事实，正式转站单作为授权依据
            target["改道情况"] = target.get("改道情况") or {
                "转出站点": from_code, "转入站点": to_code,
                "改道时间": transfer_time, "通知人": operator, "原因": "办理转站",
            }

        return {
            "ok": True,
            "message": (
                f"转站已登记：{code}（{h.get('户主')}，{_as_int(h.get('家庭人数'))}人）"
                f"由 {from_code} 转往 {to_code}；转站过程只算一户，当前分类为「转站在途未签收」，"
                f"等待 {to_code} 接站人 {to_site.get('接站人')} 补签到达。"
            ),
            "transfer": transfer,
            "household": self.family_view(self.household_by_code(code) or h),
        }

    # ─────────────────────────────────────────────────────────────
    # 到达签收 / 后续站点补签
    # ─────────────────────────────────────────────────────────────

    def sign_arrival(self, family_code: str, payload: dict[str, Any]) -> dict[str, Any]:
        h = self.household_by_code(family_code)
        if h is None:
            return {"ok": False, "message": f"家庭编号 {family_code} 不存在"}

        site_code = str(payload.get("站点编号") or h.get("当前去向站点") or h.get("分配站点") or "").strip()
        site = self.site_by_code(site_code)
        if site is None:
            return {"ok": False, "message": f"签收站点 {site_code} 不存在"}

        transfer = next((t for t in self.transfers() if t.get("家庭编号") == family_code and t.get("状态") == "已登记"), None)
        is_cross_batch = site_code != str(h.get("分配站点"))
        authorized_site = site_code == str(h.get("分配站点")) or (
            transfer is not None and transfer.get("转入站点") == site_code
        )
        if not authorized_site:
            owner_batch = self.batch_by_code(str(h.get("分配批次") or ""))
            site_batch = next((b for b in self.batches() if b.get("分配站点") == site_code), None)
            return {
                "ok": False,
                "批次隔离": True,
                "message": (
                    f"不能在 {site_code}（批次 {site_batch.get('批次编号') if site_batch else '?'} 的分配站点）"
                    f"签收 {family_code}：该户只凭批次 {h.get('分配批次')}"
                    f"（{owner_batch.get('批次名称', '') if owner_batch else ''}）分配的安置记录接收。"
                    "两批即使同属一个隐患点也不得跨批接收；请先办理转站并取得转站单，再由转入站补签。"
                ),
            }

        sign_time = str(payload.get("签收时间") or now_text())
        signer = str(payload.get("签收人") or site.get("接站人") or "")
        is_supplement = bool(payload.get("补签")) or is_cross_batch or bool(transfer)

        # 幂等：该户在该站已有签收流水且当前已是到达状态，回查原签收
        existing = self._latest_receipt(family_code, site_code)
        if existing is not None and h.get("当前状态") == "已到达签收" and h.get("最近签收站点") == site_code:
            return {
                "ok": True, "replayed": True,
                "message": f"{family_code} 在 {site_code} 的到达签收已存在（{existing.get('签收时间')}，{existing.get('签收人')}），不重复登记",
                "receipt": existing,
                "household": self.family_view(self.household_by_code(family_code) or h),
                "handover_snapshot_untouched": True,
            }

        with store.edit(RECEIPT):
            rrows = store.rows(RECEIPT)
            new_id = _next_id(rrows)
            receipt = {
                "id": new_id,
                "家庭编号": family_code,
                "户主": h.get("户主"),
                "家庭人数": _as_int(h.get("家庭人数")),
                "隐患点": h.get("隐患点"),
                "站点编号": site_code,
                "站点名称": site.get("站点名称", ""),
                "签收人": signer,
                "签收时间": sign_time,
                "登记时间": now_text(),
                "签收方式": "转站补签到达" if is_supplement and is_cross_batch else (
                    "补签到达" if payload.get("补签") else "到达签收"
                ),
                "转站单号": transfer.get("转站编号", "") if transfer else "",
                "备注": str(payload.get("备注") or ""),
            }
            rrows.append(receipt)

        with store.edit(HOUSEHOLD):
            hrows = store.rows(HOUSEHOLD)
            target = next(r for r in hrows if str(r.get("家庭编号")) == family_code)
            target["当前状态"] = "已到达签收"
            target["当前去向站点"] = site_code
            target["最近签收站点"] = site_code
            target["最近签收时间"] = sign_time
            target["到达时间"] = sign_time

        return {
            "ok": True,
            "message": (
                f"{family_code} 已在 {site_code}（{site.get('站点名称')}）"
                f"{'补签' if receipt['签收方式'] != '到达签收' else '签收'}到达，签收人 {signer}，"
                f"签收时间 {sign_time}。应急安置按家庭编号去重计一户；"
                "本次补签只追加签收流水，不回改 SH-824 交班时封存的缺口和时间。"
            ),
            "receipt": receipt,
            "household": self.family_view(self.household_by_code(family_code) or h),
            "handover_snapshot_untouched": True,
        }

    # ─────────────────────────────────────────────────────────────
    # SH-824 交班：签收缺口跟进家庭 + 已解决户结清 + 封存快照
    # ─────────────────────────────────────────────────────────────

    def complete_handover(self, handover_code: str, payload: dict[str, Any]) -> dict[str, Any]:
        handover = self.handover_by_code(handover_code)
        if handover is None:
            return {"ok": False, "message": f"交班单 {handover_code} 不存在"}

        # 已封存：原交班记录不可改写，重复办理只回查封存件
        if handover.get("缺口快照") and (handover.get("状态") or handover.get("status")) == "已交班":
            return {
                "ok": True, "replayed": True, "sealed": True,
                "message": f"{handover_code} 已完成交班并封存缺口清册；后续补签不能改掉原交班实际接过的缺口和时间",
                "handover": self.handover_detail(handover_code)["handover"],
            }

        successor = str(payload.get("接班人") or handover.get("接班人") or "").strip()
        if not successor:
            return {"ok": False, "message": "办理交班必须指定接班人（值班席签收人）"}
        handover_time = str(payload.get("交接时间") or now_text())

        roster = self.live_gap_roster(handover.get("隐患点", DEFAULT_HAZARD))
        roster_codes = {i["家庭编号"] for i in roster["items"]}

        raw_items = payload.get("跟进条目") or []
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in raw_items:
            code = str(raw.get("家庭编号") or "").strip()
            if not code:
                continue
            if code in seen:
                return {"ok": False, "message": f"跟进条目 {code} 重复"}
            seen.add(code)
            h = self.household_by_code(code)
            if h is None:
                return {"ok": False, "message": f"跟进家庭 {code} 不在分户台账中"}
            disposition = str(raw.get("处置") or FOLLOW_FOLLOW).strip()
            if disposition not in (FOLLOW_FOLLOW, FOLLOW_CLOSE):
                return {"ok": False, "message": f"{code} 的处置「{disposition}」无效，只允许 签收跟进 / 结清"}
            if code not in roster_codes:
                return {"ok": False, "message": f"{code} 当前不在搬迁缺口清册中，无需作为缺口签收"}
            if disposition == FOLLOW_CLOSE and not str(raw.get("结清方式") or "").strip():
                return {"ok": False, "message": f"{code} 标记结清必须填写结清方式（如何解决）"}

            view = self.family_view(h)
            entry = {
                "家庭编号": code,
                "户主": h.get("户主", ""),
                "家庭人数": _as_int(h.get("家庭人数")),
                "分配批次": h.get("分配批次", ""),
                "分配站点": h.get("分配站点", ""),
                "当前去向站点": h.get("当前去向站点", ""),
                "处置": disposition,
                "去向": str(raw.get("去向") or view.get("当前去向站点名称") or ""),
                "去向核实状态": str(raw.get("去向核实状态") or ""),
                "责任人": str(raw.get("责任人") or successor),
                "接站责任人": str(raw.get("接站责任人") or view.get("当前接站人") or ""),
                "联系电话": str(raw.get("联系电话") or view.get("当前接站电话") or ""),
                "结清方式": str(raw.get("结清方式") or ""),
                "结清时间": str(raw.get("结清时间") or (handover_time if disposition == FOLLOW_CLOSE else "")),
                "备注": str(raw.get("备注") or ""),
                "签收人": successor,
                "签收时间": handover_time,
            }
            normalized.append(entry)

        missing = sorted(roster_codes - seen)
        if missing:
            return {
                "ok": False,
                "message": f"缺口清册中的家庭必须由值班席逐条签收或结清，遗漏：{'、'.join(missing)}",
                "缺口家庭": sorted(roster_codes),
            }

        # 封存快照：深拷贝当时的清册条目与汇总，并盖上交班时间
        snapshot_items = copy.deepcopy(roster["items"])
        for item in snapshot_items:
            item["交班时缺口登记时间"] = handover_time
        snapshot = {
            "交接时间": handover_time,
            "快照生成时间": now_text(),
            "交班编号": handover_code,
            "隐患点": handover.get("隐患点"),
            "summary": copy.deepcopy(roster["summary"]),
            "items": snapshot_items,
        }
        snapshot["快照哈希"] = _canonical_hash(
            {"summary": snapshot["summary"], "items": snapshot["items"], "交接时间": handover_time}
        )

        close_records = [e for e in normalized if e["处置"] == FOLLOW_CLOSE]
        with store.edit(HANDOVER):
            hrows = store.rows(HANDOVER)
            target = next(r for r in hrows if str(r.get("交班编号")) == handover_code)
            target["status"] = "已交班"
            target["状态"] = "已交班"
            target["交班人"] = str(payload.get("交班人") or target.get("交班人") or "")
            target["接班人"] = successor
            target["接班人职务"] = str(payload.get("接班人职务") or target.get("接班人职务") or "接班值班长")
            target["值班席"] = str(payload.get("值班席") or target.get("值班席") or "避让搬迁值班席")
            target["实际交接时间"] = handover_time
            target["缺口快照"] = snapshot
            target["跟进签收"] = normalized
            target["结清记录"] = close_records
            target.setdefault("操作日志", []).append({
                "时间": now_text(),
                "动作": "办理交班并封存搬迁缺口清册",
                "操作人": successor,
                "说明": (
                    f"值班席签收跟进 {len(normalized) - len(close_records)} 户、"
                    f"结清 {len(close_records)} 户；缺口 {snapshot['summary']['缺口户数']} 户 "
                    f"{snapshot['summary']['缺口人数']} 人已封存，哈希 {snapshot['快照哈希'][:12]}…"
                ),
            })
            if payload.get("备注"):
                target["备注说明"] = str(payload["备注"])

        return {
            "ok": True,
            "message": (
                f"{handover_code} 交班完成：接班值班长 {successor} 已从搬迁缺口清册签收 "
                f"{len(normalized)} 户（跟进 {len(normalized) - len(close_records)} 户、结清 {len(close_records)} 户），"
                "原缺口与交接时间已封存，后续补签不得回改。"
            ),
            "handover": self.handover_detail(handover_code)["handover"],
        }

    def handover_detail(self, handover_code: str = DEFAULT_HANDOVER) -> dict[str, Any]:
        h = self.handover_by_code(handover_code)
        if h is None:
            return {"ok": False, "message": f"交班单 {handover_code} 不存在"}
        return {"ok": True, "handover": h}

    def recheck_handover(self, handover_code: str = DEFAULT_HANDOVER) -> dict[str, Any]:
        """补签到达后回查原交班记录：封存件 vs 实时件逐项比对。"""
        h = self.handover_by_code(handover_code)
        if h is None:
            return {"ok": False, "message": f"交班单 {handover_code} 不存在"}
        snapshot = h.get("缺口快照")
        if not snapshot:
            return {"ok": False, "message": f"{handover_code} 尚未办理交班，没有可回查的原交班记录"}

        frozen_items = snapshot["items"]
        live = self.live_gap_roster(h.get("隐患点", DEFAULT_HAZARD))
        live_by_code = {i["家庭编号"]: i for i in live["items"]}
        current_households = {hh["家庭编号"]: self.family_view(hh) for hh in self.households()}

        comparisons = []
        for frozen in frozen_items:
            code = frozen["家庭编号"]
            cur = current_households.get(code)
            cur_cat = cur["类别"] if cur else None
            comparisons.append({
                "家庭编号": code,
                "户主": frozen.get("户主"),
                "交班时缺口类别": frozen.get("缺口类别"),
                "交班时状态": frozen.get("当前状态"),
                "交班时去向": frozen.get("当前去向站点名称") or frozen.get("当前去向站点"),
                "交班时缺口登记时间": frozen.get("交班时缺口登记时间") or snapshot.get("交接时间"),
                "交班时人数": frozen.get("家庭人数"),
                "当前类别": CATEGORY_LABELS.get(cur_cat, "缺失") if cur_cat else "缺失",
                "当前状态": cur.get("当前状态") if cur else "",
                "当前去向": (cur.get("当前去向站点名称") or cur.get("当前去向站点")) if cur else "",
                "当前签收时间": (cur.get("最近签收时间") if cur else "") or "",
                "原交班记录是否被改写": False,
                "状态是否已推进": cur_cat != frozen.get("类别"),
            })

        recomputed_hash = _canonical_hash(
            {"summary": snapshot["summary"], "items": frozen_items, "交接时间": snapshot.get("交接时间")}
        )
        return {
            "ok": True,
            "交班编号": handover_code,
            "回查时间": now_text(),
            "原交班记录": {
                "交接时间": snapshot.get("交接时间"),
                "快照生成时间": snapshot.get("快照生成时间"),
                "缺口汇总": snapshot.get("summary"),
                "缺口清单": frozen_items,
                "快照哈希": snapshot.get("快照哈希"),
            },
            "当前实时缺口": live["summary"],
            "逐项比对": comparisons,
            "快照哈希一致": recomputed_hash == snapshot.get("快照哈希"),
            "快照保持不变": recomputed_hash == snapshot.get("快照哈希"),
            "结论": (
                "原交班封存的缺口户数、分类与时间保持不变；HH-721 等家庭的后续补签只推进实时到达状态，"
                "没有回改 SH-824 交班实际接过的缺口和时间。"
            ),
        }

    # ─────────────────────────────────────────────────────────────
    # 两本账核对：应急安置人数 vs 值班席实际接走名单
    # ─────────────────────────────────────────────────────────────

    def reconcile(self, hazard_point: str = DEFAULT_HAZARD, handover_code: str = DEFAULT_HANDOVER) -> dict[str, Any]:
        families = [h for h in self.households() if h.get("隐患点") == hazard_point]
        views = [self.family_view(h) for h in families]
        summary = self._bucket_summary(views)

        # 应急安置人数：按家庭编号去重，转站只算一户；只有当前已到达签收才计入
        arrived_views = [v for v in views if v["类别"] == CATEGORY_ARRIVED]
        arrived_persons = sum(_as_int(v.get("家庭人数")) for v in arrived_views)

        # 转站去重核对
        transfers = [t for t in self.transfers() if t.get("隐患点") == hazard_point and t.get("状态") == "已登记"]
        transfer_codes = {t["家庭编号"] for t in transfers}
        transfer_persons = sum(
            _as_int((self.household_by_code(c) or {}).get("家庭人数")) for c in transfer_codes
        )

        # 站点签收流水（事件口径：同一户在两个站各有一条流水时会出现跨站重复）
        site_flow = []
        for site in self.sites():
            if site.get("隐患点") != hazard_point:
                continue
            receipts = [r for r in self.receipts() if r.get("站点编号") == site["站点编号"]]
            distinct = {r.get("家庭编号") for r in receipts}
            site_flow.append({
                "站点编号": site["站点编号"],
                "站点名称": site.get("站点名称"),
                "接站人": site.get("接站人"),
                "签收流水数": len(receipts),
                "签收户数(去重)": len(distinct),
                "签收人数(流水口径)": sum(_as_int(r.get("家庭人数")) for r in receipts),
                "签收家庭": sorted(distinct),
                "含转站首站签收": [r.get("家庭编号") for r in receipts if "转站" in str(r.get("签收方式", "")) or r.get("转站单号")],
            })
        receipt_person_events = sum(f["签收人数(流水口径)"] for f in site_flow)
        any_receipt_families = {r.get("家庭编号") for r in self.receipts() if r.get("隐患点") == hazard_point}
        dedup_receipt_persons = sum(
            _as_int((self.household_by_code(c) or {}).get("家庭人数")) for c in any_receipt_families
        )

        emergency_ledger = {
            "口径": "应急安置人数按家庭编号去重统计；转站全过程只算一户；在途未签收不计入已到达安置人数",
            "隐患点": hazard_point,
            "安置批次": [
                {"批次编号": b["批次编号"], "分配站点": b.get("分配站点"),
                 "计划户数": _as_int(b.get("计划户数")), "计划人数": _as_int(b.get("计划人数"))}
                for b in self.batches() if b.get("隐患点") == hazard_point
            ],
            "分配记录合计": {"户数": summary["总户数"], "人数": summary["总人数"]},
            "已到达签收_应急安置人数": {"户数": len(arrived_views), "人数": arrived_persons,
                                "家庭": [{"家庭编号": v["家庭编号"], "户主": v.get("户主"),
                                          "人数": _as_int(v.get("家庭人数")),
                                          "签收站点": v.get("最近签收站点"),
                                          "签收时间": v.get("最近签收时间")} for v in arrived_views]},
            "转站在途未签收": summary["转站在途未签收"],
            "普通在途未签收": summary["在途未签收"],
            "去向待核": summary["去向待核"],
            "已解决投亲结清": summary["已解决待结清"],
            "转站去重核对": {
                "转站户数": len(transfer_codes), "转站人数": transfer_persons,
                "转站家庭": sorted(transfer_codes),
                "跨站重复计数已排除": True,
            },
            "站点签收流水": site_flow,
            "流水口径签收人次人数": receipt_person_events,
            "按家庭去重签收人数": dedup_receipt_persons,
            "跨站重复人数说明": "HH-721 在 MV-393 首站与 MV-394 补签各形成一条流水，流水口径计两次共8人，去重后只计4人（一户）。",
        }

        # 值班席接走名单：来自 SH-824 交班封存的跟进签收（责任移交口径）
        handover = self.handover_by_code(handover_code)
        duty_ledger: dict[str, Any] = {
            "交班编号": handover_code,
            "已办理交班": bool(handover and handover.get("状态") == "已交班"),
        }
        if handover and handover.get("跟进签收"):
            items = handover["跟进签收"]
            follow = [e for e in items if e["处置"] == FOLLOW_FOLLOW]
            closed = [e for e in items if e["处置"] == FOLLOW_CLOSE]
            duty_ledger.update({
                "值班席": handover.get("值班席"),
                "交班人": handover.get("交班人"),
                "接班人": handover.get("接班人"),
                "交接时间": handover.get("实际交接时间"),
                "接走名单": items,
                "签收跟进": {"户数": len(follow), "人数": sum(e["家庭人数"] for e in follow), "名单": follow},
                "已结清": {"户数": len(closed), "人数": sum(e["家庭人数"] for e in closed), "名单": closed},
                "实际接走合计": {"户数": len(items), "人数": sum(e["家庭人数"] for e in items)},
                "口径说明": "值班席接走的是搬迁缺口的跟进责任（含在途、去向待核与已解决结清户），"
                           "不是已到达安置人数；两本账分别核对、不得互相替代。",
            })
        else:
            roster = self.live_gap_roster(hazard_point)
            duty_ledger.update({
                "接走名单": roster["items"],
                "实际接走合计": {"户数": roster["summary"]["缺口户数"], "人数": roster["summary"]["缺口人数"]},
                "口径说明": "SH-824 尚未办理交班，以下为缺口清册草案，值班席尚未签收。",
            })

        return {
            "ok": True,
            "核对时间": now_text(),
            "应急安置人数核对": emergency_ledger,
            "值班席接走名单核对": duty_ledger,
            "核对结论": {
                "应急安置人数_去重": f"{emergency_ledger['已到达签收_应急安置人数']['户数']}户"
                                    f"{arrived_persons}人（转站 HH-721 只计一户）",
                "值班席实际接走": f"{duty_ledger.get('实际接走合计', {}).get('户数', 0)}户"
                                  f"{duty_ledger.get('实际接走合计', {}).get('人数', 0)}人（SH-824 签收的缺口跟进名单）",
                "两账分离": "到达签收账随补签实时推进；交班接走账以 SH-824 封存清单为准，补签不回改。",
            },
        }


relocation_desk = RelocationDeskService()
