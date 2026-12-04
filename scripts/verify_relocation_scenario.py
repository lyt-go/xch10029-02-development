#!/usr/bin/env python3
"""HH-721 转站 + SH-824 交班 端到端验收脚本（仅用标准库）。

用法：
    python3 scripts/verify_relocation_scenario.py --base-url http://127.0.0.1:8000

脚本按任务书顺序办理：
  1. 核对两个安置批次同属 HP-25002 且只能按各自安置记录接收家庭；
  2. 按家庭编号关联出发清册与接班工作台，核验转站冲突时
     「已经收到的去向=MV-393/赵启明」与「仍负责联系的接站人=MV-394/林禾」；
  3. 办理 HH-721 转站 MV-393→MV-394（转站只算一户，在途未签收）；
  4. 办理 SH-824 交班：值班席签收 4 户跟进、结清 HH-734，封存缺口快照与时间；
  5. 对 HH-721 在 MV-394 补签到达；
  6. 回查 SH-824 原交班记录：封存缺口/时间/哈希不变，实时状态已推进；
  7. 分别核对应急安置人数（去重 5 户 18 人）与值班席实际接走名单（5 户 17 人）；
  8. 负向校验：跨批次无转站单签收必须被批次隔离规则拒绝。

对已办理过的库重复运行时，动作接口返回 replayed/sealed，最终不变量依然成立。
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from typing import Any

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> bool:
    CHECKS.append((name, bool(cond), detail))
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail and not cond else ""))
    return bool(cond)


class Client:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        url = f"{self.base}{path}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                return exc.code, json.loads(exc.read().decode("utf-8"))
            except Exception:
                return exc.code, {"detail": exc.reason}

    def get(self, path: str) -> dict[str, Any]:
        status, payload = self.call("GET", path)
        if status >= 400:
            raise AssertionError(f"GET {path} -> {status}: {payload}")
        return payload

    def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        status, payload = self.call("POST", path, body)
        if status >= 500:
            raise AssertionError(f"POST {path} -> {status}: {payload}")
        return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    api = Client(args.base_url)
    print(f"== 避让搬迁分户到达/交班场景验收：{args.base_url} ==\n")

    # 0. 健康检查与既有模块基线
    health = api.get("/api/health")
    check("健康检查 ok", health.get("ok") is True, str(health))
    check("既有 18 个业务模块保持不变", health.get("modules") == 18, str(health.get("modules")))
    overview = api.get("/api/overview")
    check("运营概览不含 desk_* 内部集合",
          all(not str(m["name"]).startswith("desk_") for m in overview["modules"]),
          str([m["name"] for m in overview["modules"]]))
    base_list = api.get("/api/relocate_record?size=200")
    check("通用 relocate_record 基线仍为 3 条", base_list["total"] == 3, str(base_list["total"]))
    duty_list = api.get("/api/duty_schedule?size=200")
    check("通用 duty_schedule 基线含既有 4 条 + 12-04 值班席 1 条", duty_list["total"] == 5,
          str(duty_list["total"]))
    duty_sh824 = next((r for r in duty_list["items"] if "SH-824" in str(r.get("交班人", ""))), None)
    check("值班安排中存在 SH-824 交接记录（刘工→苏晚，关联 HP-25002）",
          bool(duty_sh824) and duty_sh824.get("值班人员") == "苏晚"
          and duty_sh824.get("关联隐患点") == "HP-25002",
          json.dumps(duty_sh824, ensure_ascii=False)[:200] if duty_sh824 else "未找到")

    # 1. 工作台总览与两个批次
    desk = api.get("/api/relocation-desk/overview?hazard_point=HP-25002")
    check("总览 ok", desk.get("ok") is True)
    batches = desk["批次"]
    check("同一隐患点 HP-25002 有两个安置批次", len(batches) == 2,
          str([b["批次编号"] for b in batches]))
    batch_codes = {b["批次编号"]: b for b in batches}
    check("批次 AZ-25002-01 分配 MV-393",
          batch_codes.get("AZ-25002-01", {}).get("分配站点") == "MV-393")
    check("批次 AZ-25002-02 分配 MV-394",
          batch_codes.get("AZ-25002-02", {}).get("分配站点") == "MV-394")
    summ = desk["到达汇总"]
    check("场景台账共 9 户 31 人", summ["总户数"] == 9 and summ["总人数"] == 31,
          f"{summ['总户数']}户{summ['总人数']}人")
    check("初始已到达签收 4 户 14 人",
          summ["已到达签收"] == {"户数": 4, "人数": 14}, str(summ["已到达签收"]))
    check("初始转站在途 HH-721 为 1 户 4 人",
          summ["转站在途未签收"] == {"户数": 1, "人数": 4}, str(summ["转站在途未签收"]))
    check("初始普通在途 2 户 7 人",
          summ["在途未签收"] == {"户数": 2, "人数": 7}, str(summ["在途未签收"]))
    check("初始去向待核 1 户 3 人（HH-725）",
          summ["去向待核"] == {"户数": 1, "人数": 3}, str(summ["去向待核"]))
    check("初始已解决待结清 1 户 3 人（HH-734）",
          summ["已解决待结清"] == {"户数": 1, "人数": 3}, str(summ["已解决待结清"]))
    check("SH-824 初始为待交班", desk["当前交班单"]["状态"] == "待交班",
          str(desk["当前交班单"]))

    # 2. 分户到达视图按批次隔离
    b2 = api.get("/api/relocation-desk/batches/AZ-25002-02/arrivals")
    b2_codes = [i["家庭编号"] for i in b2["items"]]
    check("第二批到达视图只含本批 4 户（HH-731~HH-734）",
          b2_codes == ["HH-731", "HH-732", "HH-733", "HH-734"], str(b2_codes))
    b1 = api.get("/api/relocation-desk/batches/AZ-25002-01/arrivals")
    b1_codes = [i["家庭编号"] for i in b1["items"]]
    check("第一批到达视图含 HH-721 等 5 户",
          b1_codes == ["HH-721", "HH-722", "HH-723", "HH-724", "HH-725"], str(b1_codes))

    # 3. 家庭编号关联：出发清册 × 接班工作台 × 转站冲突分列
    link = api.get("/api/relocation-desk/families/HH-721/link")
    check("家庭关联查询 ok", link.get("ok") is True)
    dep = link["出发清册"]
    check("出发清册中 HH-721 属于 AZ-25002-01 / 分配 MV-393",
          dep["分配批次"] == "AZ-25002-01" and dep["分配站点"] == "MV-393",
          f"{dep['分配批次']}/{dep['分配站点']}")
    wb = link["接班工作台"]
    check("接班工作台指向 SH-824", wb["交班编号"] == "SH-824")
    conflict = link["转站冲突"]
    check("HH-721 存在转站冲突", bool(conflict and conflict.get("存在转站冲突")),
          json.dumps(conflict, ensure_ascii=False)[:200] if conflict else "null")
    if conflict:
        recv = conflict["已经收到的去向"]
        contact = conflict["仍负责联系的接站人"]
        check("已经收到的去向 = MV-393 且接站人赵启明 08:20 已签收",
              recv["站点编号"] == "MV-393" and recv["接站人"] == "赵启明"
              and str(recv["签收时间"]).startswith("2026-12-04 08:20"),
              json.dumps(recv, ensure_ascii=False))
        check("仍负责联系的接站人 = MV-394 林禾（13908373942）",
              contact["站点编号"] == "MV-394" and contact["接站人"] == "林禾"
              and contact["联系电话"] == "13908373942",
              json.dumps(contact, ensure_ascii=False))

    # 4. 实时缺口清册
    roster = api.get("/api/relocation-desk/gap-roster?hazard_point=HP-25002")
    gap_codes = {i["家庭编号"] for i in roster["items"]}
    check("缺口清册为 5 户 17 人",
          roster["summary"]["缺口户数"] == 5 and roster["summary"]["缺口人数"] == 17,
          str(roster["summary"]))
    check("缺口家庭集合正确",
          gap_codes == {"HH-721", "HH-724", "HH-725", "HH-733", "HH-734"}, str(gap_codes))
    h721_roster = next(i for i in roster["items"] if i["家庭编号"] == "HH-721")
    check("HH-721 在清册中分类为转站在途未签收",
          h721_roster["类别"] == "transfer_transit", h721_roster["缺口类别"])

    # 5. 办理 HH-721 转站
    tr = api.post("/api/relocation-desk/transfers", {
        "家庭编号": "HH-721", "转出站点": "MV-393", "转入站点": "MV-394",
        "转站时间": "2026-12-04 08:50", "办理人": "苏晚",
        "备注": "MV-393 渗漏调整，临时改道，补办转站单",
    })
    check("转站办理 ok", tr.get("ok") is True, tr.get("message", ""))
    transfer = tr.get("transfer", {})
    check("转站单记录 MV-393→MV-394 且编号 TR- 开头",
          transfer.get("转出站点") == "MV-393" and transfer.get("转入站点") == "MV-394"
          and str(transfer.get("转站编号", "")).startswith("TR-"),
          json.dumps(transfer, ensure_ascii=False))
    check("转站后 HH-721 仍为转站在途未签收（一户，不重复计数）",
          tr.get("household", {}).get("类别") == "transfer_transit")
    tr_again = api.post("/api/relocation-desk/transfers", {
        "家庭编号": "HH-721", "转出站点": "MV-393", "转入站点": "MV-394"})
    check("同一转站重复办理幂等返回原单", tr_again.get("ok") and tr_again.get("replayed") is True)

    # 6. 批次隔离负向校验：HH-725（AZ-25002-01/MV-393）不能在 MV-394（AZ-25002-02）直接签收
    neg = api.post("/api/relocation-desk/families/HH-725/sign-arrival", {"站点编号": "MV-394"})
    check("跨批次无转站单签收被拒绝", neg.get("ok") is False and neg.get("批次隔离") is True,
          neg.get("message", ""))
    link725 = api.get("/api/relocation-desk/families/HH-725/link")
    check("被拒签收未改变 HH-725 去向待核状态",
          link725["当前到达"]["类别"] == "pending_verify", str(link725["当前到达"]))

    # 7. 办理 SH-824 交班并封存缺口快照
    handover_body = {
        "交班人": "刘工", "接班人": "苏晚", "接班人职务": "接班值班长",
        "值班席": "映秀 HP-25002 避让搬迁值班席", "交接时间": "2026-12-04 09:30",
        "备注": "应急白班交接，按缺口清册逐条签收",
        "跟进条目": [
            {"家庭编号": "HH-721", "处置": "签收跟进", "去向": "MV-394 映秀中学操场（MV-393转站）",
             "去向核实状态": "已知去向·转站在途", "责任人": "苏晚", "接站责任人": "林禾",
             "联系电话": "13908373942", "备注": "盯紧转站车，到站即补签"},
            {"家庭编号": "HH-724", "处置": "签收跟进", "去向": "MV-393 映秀镇文体中心",
             "去向核实状态": "车队在途", "责任人": "苏晚", "接站责任人": "赵启明",
             "联系电话": "13908373931"},
            {"家庭编号": "HH-725", "处置": "签收跟进", "去向": "疑似都江堰市灌口街道投亲靠友",
             "去向核实状态": "仍待核", "责任人": "邓瑶（张家坪村网格员）",
             "接站责任人": "", "备注": "电话未接通，下午由村组上门核实"},
            {"家庭编号": "HH-733", "处置": "签收跟进", "去向": "MV-394 映秀中学操场",
             "去向核实状态": "车队在途", "责任人": "苏晚", "接站责任人": "林禾",
             "联系电话": "13908373942"},
            {"家庭编号": "HH-734", "处置": "结清", "去向": "都江堰市灌口街道其女家中（投亲靠友）",
             "去向核实状态": "已双核实", "责任人": "邓瑶（渔子溪村网格员）",
             "结清方式": "投亲靠友安置：电话核实+村组回执双确认，不占用 MV-394 床位，缺口户结清归档",
             "结清时间": "2026-12-04 09:05", "备注": "已有通话记录与村组签字回执"},
        ],
    }
    ho = api.post("/api/relocation-desk/handovers/SH-824/complete", handover_body)
    check("SH-824 交班办理 ok", ho.get("ok") is True, ho.get("message", ""))
    handover = ho.get("handover", {})
    check("SH-824 状态=已交班，接班人=苏晚",
          handover.get("状态") == "已交班" and handover.get("接班人") == "苏晚")
    snap = handover.get("缺口快照") or {}
    check("交班封存缺口 5 户 17 人",
          (snap.get("summary") or {}).get("缺口户数") == 5
          and (snap.get("summary") or {}).get("缺口人数") == 17,
          str(snap.get("summary")))
    snap721 = next((i for i in snap.get("items", []) if i["家庭编号"] == "HH-721"), {})
    check("快照中 HH-721 定格为转站在途未签收且缺口时间=09:30",
          snap721.get("类别") == "transfer_transit"
          and snap721.get("交班时缺口登记时间") == "2026-12-04 09:30",
          json.dumps(snap721, ensure_ascii=False)[:300])
    signed = handover.get("跟进签收", [])
    check("值班席实际签收 5 条跟进/结清记录", len(signed) == 5, str(len(signed)))
    closed = next((e for e in signed if e["家庭编号"] == "HH-734"), {})
    check("已解决的 HH-734 明确结清方式与时间、责任人",
          closed.get("处置") == "结清" and "投亲靠友" in closed.get("结清方式", "")
          and closed.get("结清时间") == "2026-12-04 09:05" and closed.get("责任人"),
          json.dumps(closed, ensure_ascii=False))
    pending_verify = next((e for e in signed if e["家庭编号"] == "HH-725"), {})
    check("HH-725 登记仍待核去向与责任人",
          pending_verify.get("去向核实状态") == "仍待核" and "都江堰" in pending_verify.get("去向", "")
          and pending_verify.get("责任人"), json.dumps(pending_verify, ensure_ascii=False))

    # 重复交班不得改写封存件
    ho_again = api.post("/api/relocation-desk/handovers/SH-824/complete",
                        {"接班人": "另一个人", "跟进条目": []})
    check("重复交班返回 sealed 且原接班人保持苏晚",
          ho_again.get("ok") and ho_again.get("sealed") is True
          and ho_again.get("handover", {}).get("接班人") == "苏晚")

    frozen_roster = api.get("/api/relocation-desk/gap-roster?handover=SH-824")
    check("按 handover 取到封存清册且封存标记为真",
          frozen_roster.get("封存") is True and frozen_roster.get("交班编号") == "SH-824")
    fr721 = next(i for i in frozen_roster["items"] if i["家庭编号"] == "HH-721")
    check("封存清册中 HH-721 仍是转站在途（补签前的交班事实）",
          fr721["类别"] == "transfer_transit")

    # 8. 后续站点补签到达 HH-721 @ MV-394
    sign = api.post("/api/relocation-desk/families/HH-721/sign-arrival", {
        "站点编号": "MV-394", "签收人": "林禾", "签收时间": "2026-12-04 10:05",
        "补签": True, "备注": "转站后到站补签，4人全部到场",
    })
    check("HH-721 在 MV-394 补签到达 ok", sign.get("ok") is True, sign.get("message", ""))
    receipt = sign.get("receipt", {})
    check("补签流水为转站补签且站点 MV-394/签收人林禾/时间10:05",
          "补签" in str(receipt.get("签收方式", "")) and receipt.get("站点编号") == "MV-394"
          and receipt.get("签收人") == "林禾" and receipt.get("签收时间") == "2026-12-04 10:05",
          json.dumps(receipt, ensure_ascii=False))
    check("补签后 HH-721 当前类别=已到达签收",
          sign.get("household", {}).get("类别") == "arrived")
    sign_again = api.post("/api/relocation-desk/families/HH-721/sign-arrival",
                          {"站点编号": "MV-394", "签收人": "林禾"})
    check("重复补签幂等", sign_again.get("ok") and sign_again.get("replayed") is True)

    # 9. 回查原交班记录
    recheck = api.get("/api/relocation-desk/handovers/SH-824/recheck")
    check("回查 ok", recheck.get("ok") is True)
    check("SH-824 快照哈希一致（封存件未被改写）", recheck.get("快照哈希一致") is True)
    cmp721 = next(c for c in recheck["逐项比对"] if c["家庭编号"] == "HH-721")
    check("回查 HH-721：交班时=转站在途@09:30，当前=已到达@10:05，原记录未改写",
          cmp721["交班时缺口类别"] == "转站在途未签收"
          and cmp721["交班时缺口登记时间"] == "2026-12-04 09:30"
          and cmp721["当前类别"] == "已到达签收"
          and cmp721["当前签收时间"] == "2026-12-04 10:05"
          and cmp721["原交班记录是否被改写"] is False
          and cmp721["状态是否已推进"] is True,
          json.dumps(cmp721, ensure_ascii=False))
    check("全部比对项均标注原交班记录未被改写",
          all(c["原交班记录是否被改写"] is False for c in recheck["逐项比对"]))
    frozen_summary = recheck["原交班记录"]["缺口汇总"]
    check("回查中原交班缺口仍为 5 户 17 人",
          frozen_summary.get("缺口户数") == 5 and frozen_summary.get("缺口人数") == 17)

    # 10. 两本账分别核对
    rec = api.get("/api/relocation-desk/reconcile?hazard_point=HP-25002&handover=SH-824")
    check("核对接口 ok", rec.get("ok") is True)
    em = rec["应急安置人数核对"]
    arrived = em["已到达签收_应急安置人数"]
    check("应急安置人数（去重）= 5 户 18 人，含 HH-721@MV-394 仅一户",
          arrived["户数"] == 5 and arrived["人数"] == 18
          and any(f["家庭编号"] == "HH-721" and f["签收站点"] == "MV-394" for f in arrived["家庭"]),
          json.dumps(arrived, ensure_ascii=False))
    dd = em["转站去重核对"]
    check("转站去重：HH-721 1 户 4 人，跨站重复已排除",
          dd["转站户数"] == 1 and dd["转站人数"] == 4 and dd["跨站重复计数已排除"] is True
          and dd["转站家庭"] == ["HH-721"], str(dd))
    flow = {f["站点编号"]: f for f in em["站点签收流水"]}
    check("MV-393 流水口径 3 户 12 人（含 HH-721 首站）",
          flow["MV-393"]["签收户数(去重)"] == 3 and flow["MV-393"]["签收人数(流水口径)"] == 12,
          str(flow.get("MV-393")))
    check("MV-394 流水口径 3 户 10 人（含 HH-721 补签）",
          flow["MV-394"]["签收户数(去重)"] == 3 and flow["MV-394"]["签收人数(流水口径)"] == 10,
          str(flow.get("MV-394")))
    check("流水口径 22 人 vs 去重签收 18 人（HH-721 跨两站差 4 人）",
          em["流水口径签收人次人数"] == 22 and em["按家庭去重签收人数"] == 18,
          f"flow={em['流水口径签收人次人数']} dedup={em['按家庭去重签收人数']}")
    duty = rec["值班席接走名单核对"]
    total = duty.get("实际接走合计", {})
    check("值班席实际接走名单 = 5 户 17 人（SH-824 签收）",
          duty.get("已办理交班") is True and total.get("户数") == 5 and total.get("人数") == 17,
          str(total))
    check("其中签收跟进 4 户 14 人、结清 1 户 3 人（HH-734）",
          duty["签收跟进"]["户数"] == 4 and duty["签收跟进"]["人数"] == 14
          and duty["已结清"]["户数"] == 1 and duty["已结清"]["人数"] == 3
          and [e["家庭编号"] for e in duty["已结清"]["名单"]] == ["HH-734"],
          f"follow={duty['签收跟进'].get('户数')}/{duty['签收跟进'].get('人数')} "
          f"closed={duty['已结清'].get('户数')}/{duty['已结清'].get('人数')}")
    conclusion = rec["核对结论"]
    check("核对结论同时给出两本账口径",
          "18" in conclusion["应急安置人数_去重"] and "17" in conclusion["值班席实际接走"],
          json.dumps(conclusion, ensure_ascii=False))

    # 11. 终态家庭关联：冲突分列仍可查，接班工作台已有签收条目
    link_after = api.get("/api/relocation-desk/families/HH-721/link")
    check("终态 link 中接班工作台已有 HH-721 跟进签收（责任人苏晚）",
          (link_after["接班工作台"]["跟进条目"] or {}).get("责任人") == "苏晚"
          and (link_after["接班工作台"]["跟进条目"] or {}).get("处置") == "签收跟进")
    check("终态 link 冲突分列保持：已收去向 MV-393 / 负责接站人 MV-394 林禾",
          link_after["转站冲突"]["已经收到的去向"]["站点编号"] == "MV-393"
          and link_after["转站冲突"]["仍负责联系的接站人"]["接站人"] == "林禾")
    check("终态 HH-721 当前到达为已签收", link_after["当前到达"]["类别"] == "arrived")

    # 汇总
    passed = sum(1 for _, ok, _ in CHECKS if ok)
    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f"\n== 验收结果：{passed}/{len(CHECKS)} 项通过 ==")
    if failed:
        print("失败项：")
        for name in failed:
            print(f"  - {name}")
        return 1
    print("全部业务不变量核对通过：转站一户、两态分算、批次隔离、交班快照不可回改、"
          "补签后回查一致、应急安置人数与值班席接走名单两账分离。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
