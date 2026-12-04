"""分户到达交班台台账集合的通用资源适配。

核心业务规则在 app.services.relocation_desk 与专用路由 /api/relocation-desk/* 中；
这里把 desk_* 集合登记到统一资源路由，使原始台账也能通过
GET /api/desk_household?keyword=HH-721、GET /api/desk_handover/1 等约定读取，
与既有 18 个模块保持同一套列表/分页/导出契约。
"""
from __future__ import annotations

from app.services.base import BaseModuleService


class DeskSiteService(BaseModuleService):
    MODULE = "desk_site"
    ENTITY = "安置站点"
    LIST_FIELDS = ["站点编号", "站点名称", "隐患点", "站点角色", "地址", "接站人", "联系电话", "备注说明"]
    REQUIRED_FIELDS = ["站点编号", "站点名称"]
    STATUS_ORDER = ["启用中", "停用"]


class DeskBatchService(BaseModuleService):
    MODULE = "desk_batch"
    ENTITY = "安置批次"
    LIST_FIELDS = ["批次编号", "批次名称", "隐患点", "分配站点", "批次负责人", "带队人", "发车时间", "备注说明"]
    REQUIRED_FIELDS = ["批次编号", "隐患点", "分配站点"]
    STATUS_ORDER = ["待出发", "搬迁中", "已完成"]


class DeskHouseholdService(BaseModuleService):
    MODULE = "desk_household"
    ENTITY = "搬迁家庭"
    LIST_FIELDS = ["家庭编号", "户主", "家庭住址", "隐患点", "分配批次", "分配站点", "当前状态", "当前去向站点", "备注说明"]
    REQUIRED_FIELDS = ["家庭编号", "户主", "分配批次"]
    STATUS_ORDER = ["待出发", "在途未签收", "去向待核", "已到达签收", "已解决结清"]


class DeskReceiptService(BaseModuleService):
    MODULE = "desk_receipt"
    ENTITY = "到达签收记录"
    LIST_FIELDS = ["家庭编号", "户主", "站点编号", "站点名称", "签收人", "签收时间", "签收方式", "转站单号", "备注"]
    REQUIRED_FIELDS = ["家庭编号", "站点编号", "签收时间"]
    STATUS_ORDER = ["已签收"]


class DeskTransferService(BaseModuleService):
    MODULE = "desk_transfer"
    ENTITY = "转站记录"
    LIST_FIELDS = ["转站编号", "家庭编号", "户主", "转出站点", "转入站点", "转站时间", "办理人", "状态", "备注说明"]
    REQUIRED_FIELDS = ["家庭编号", "转出站点", "转入站点"]
    STATUS_ORDER = ["已登记", "已完成"]


class DeskHandoverService(BaseModuleService):
    MODULE = "desk_handover"
    ENTITY = "交班清册"
    LIST_FIELDS = ["交班编号", "记录类型", "隐患点", "值班区域", "值班席", "交班人", "接班人", "状态", "实际交接时间", "备注说明"]
    REQUIRED_FIELDS = ["交班编号", "隐患点", "交班人"]
    STATUS_ORDER = ["待交班", "已交班"]
