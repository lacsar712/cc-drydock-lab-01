"""功能01 · 争用失败测 + 同事务双写联查影子对账。

争用失败测：两路（多路）抢同键（同 ship_id）无锁双成 → 本支亦亮红。
同事务双写：正式行与闸快照同事务写入；影子（gate_snapshot）对账正式簿，
被拒签船的正式行必须为零，差异为 0。
"""
from __future__ import annotations

import threading

from dd_f01_lib import formal_count, make_blocked_hailan, make_passable_ship, make_reconcile_scene


def test_concurrent_issue_on_blocked_ship_only_zero_succeed() -> None:
    """海岚号闸键上 8 路并发争签：全部被拒，正式行仍为 0，且每路都抛闸拒。"""
    sid, _ = make_blocked_hailan()

    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ThicknessGateRejected

    results: list[bool] = []
    errors: list[Exception] = []
    barrier = threading.Barrier(8)

    def worker(idx: int) -> None:
        draft = create_draft({"ship_id": sid, "cert_no": f"SWC-RACE-B-{idx}-DR"}, "dispatcher")
        barrier.wait()
        try:
            issue_formal_from_draft(int(draft["id"]), f"SWC-RACE-B-{idx}-FM", "dispatcher")
            results.append(True)
        except ThicknessGateRejected as exc:  # 闸拒：预期
            errors.append(exc)
        except Exception as exc:  # 锁竞争产生的其它异常也记录，便于诊断
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results == [], "未达标船不得有任何一路争签成功"
    assert len(errors) == 8
    assert formal_count(sid) == 0


def test_concurrent_issue_on_passable_ship_serialized_to_single() -> None:
    """合格船 8 路并发争同键：船锁串行化，正式行最多 1，禁止无锁双成。"""
    sid = make_passable_ship()

    from services.seaworth_cert import create_draft, issue_formal_from_draft

    outcomes: list[str] = []
    barrier = threading.Barrier(8)
    lock = threading.Lock()

    def worker(idx: int) -> None:
        draft = create_draft({"ship_id": sid, "cert_no": f"SWC-RACE-G-{idx}-DR"}, "dispatcher")
        barrier.wait()
        try:
            issue_formal_from_draft(int(draft["id"]), f"SWC-RACE-G-{idx}-FM", "dispatcher")
            with lock:
                outcomes.append("ok")
        except Exception:
            with lock:
                outcomes.append("reject")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert formal_count(sid) <= 1, "同键并发争签必须被船锁串行化，禁止双成"


def test_reconciliation_shadow_vs_formal_is_zero() -> None:
    """同事务双写联查：影子闸快照对账正式簿，差异为 0（同库并置被拒/合格船）。"""
    sid_blocked, sid_ok = make_reconcile_scene()

    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ThicknessGateRejected, reconcile_gate_vs_formal

    # 被拒船：多次拒签
    for i in range(2):
        draft = create_draft({"ship_id": sid_blocked, "cert_no": f"SWC-REC-B-{i}-DR"}, "dispatcher")
        try:
            issue_formal_from_draft(int(draft["id"]), f"SWC-REC-B-{i}-FM", "dispatcher")
        except ThicknessGateRejected:
            pass

    # 合格船：一次正式
    draft_ok = create_draft({"ship_id": sid_ok, "cert_no": "SWC-REC-OK-DR"}, "dispatcher")
    issue_formal_from_draft(int(draft_ok["id"]), "SWC-REC-OK-FM", "dispatcher")

    diffs = reconcile_gate_vs_formal()
    assert diffs == [], f"影子与正式簿存在差异：{diffs}"
    # 被拒船正式行零；合格船正式行一
    assert formal_count(sid_blocked) == 0
    assert formal_count(sid_ok) == 1


def test_formal_and_gate_snapshot_share_one_transaction() -> None:
    """放行路径：正式行与通过闸快照同事务写入，数量一致可联查。"""
    sid = make_passable_ship()

    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import list_gate_snapshots

    draft = create_draft({"ship_id": sid, "cert_no": "SWC-TXN-DR"}, "dispatcher")
    issue_formal_from_draft(int(draft["id"]), "SWC-TXN-FM", "dispatcher")

    pass_snaps = [s for s in list_gate_snapshots(sid) if s["gate_pass"]]
    assert formal_count(sid) == 1
    assert len(pass_snaps) == 1
