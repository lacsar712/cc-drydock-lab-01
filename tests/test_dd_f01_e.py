"""功能01 补充：并发不变量、逐船锁隔离、争用后状态一致性。"""
from __future__ import annotations

import threading

from dd_f01_lib import formal_count, make_blocked_hailan, make_passable_ship, make_reconcile_scene


def test_per_ship_locks_are_distinct() -> None:
    from services.thickness_gate import ship_lock

    assert ship_lock(1) is ship_lock(1)
    assert ship_lock(1) is not ship_lock(2)


def test_repeated_blocked_attempts_all_reject_no_formal() -> None:
    """同一被拒船连续 12 次争签：全部闸拒，正式行恒 0，快照逐次留痕。"""
    sid, _ = make_blocked_hailan()
    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ThicknessGateRejected, list_gate_snapshots

    attempts = 12
    for i in range(attempts):
        draft = create_draft({"ship_id": sid, "cert_no": f"SWC-REP-{i}-DR"}, "dispatcher")
        try:
            issue_formal_from_draft(int(draft["id"]), f"SWC-REP-{i}-FM", "dispatcher")
            assert False, "未达标船不得签正式"
        except ThicknessGateRejected:
            pass
    assert formal_count(sid) == 0
    reject_snaps = [s for s in list_gate_snapshots(sid) if s["gate_pass"] == 0]
    assert len(reject_snaps) == attempts


def test_concurrent_different_ships_do_not_block_each_other() -> None:
    """不同闸键（不同船）的锁互不阻塞：合格船在被拒船争签期间仍可正常签发。"""
    blocked_sid, ok_sid = make_reconcile_scene()
    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ThicknessGateRejected

    results = {}

    def blocked_worker() -> None:
        draft = create_draft({"ship_id": blocked_sid, "cert_no": "SWC-ISO-B-DR"}, "dispatcher")
        try:
            issue_formal_from_draft(int(draft["id"]), "SWC-ISO-B-FM", "dispatcher")
            results["blocked"] = "issued"
        except ThicknessGateRejected:
            results["blocked"] = "rejected"

    def ok_worker() -> None:
        draft = create_draft({"ship_id": ok_sid, "cert_no": "SWC-ISO-G-DR"}, "dispatcher")
        issue_formal_from_draft(int(draft["id"]), "SWC-ISO-G-FM", "dispatcher")
        results["ok"] = "issued"

    t1 = threading.Thread(target=blocked_worker)
    t2 = threading.Thread(target=ok_worker)
    t1.start(); t2.start(); t1.join(); t2.join()

    assert results["blocked"] == "rejected"
    assert results["ok"] == "issued"
    assert formal_count(blocked_sid) == 0
    assert formal_count(ok_sid) == 1


def test_passable_ship_second_issue_raises_value_error_not_double_formal() -> None:
    """合格船首张正式签发后，其余并发草案转正必须报错而非产生第二张正式。"""
    sid = make_passable_ship()
    from services.seaworth_cert import create_draft, issue_formal_from_draft

    d1 = create_draft({"ship_id": sid, "cert_no": "SWC-SER-1-DR"}, "dispatcher")
    d2 = create_draft({"ship_id": sid, "cert_no": "SWC-SER-2-DR"}, "dispatcher")
    issue_formal_from_draft(int(d1["id"]), "SWC-SER-1-FM", "dispatcher")
    try:
        issue_formal_from_draft(int(d2["id"]), "SWC-SER-2-FM", "dispatcher")
        raised = False
    except ValueError:
        raised = True
    assert raised is True
    assert formal_count(sid) == 1


def test_race_barrier_never_double_formal_under_load() -> None:
    """16 路齐发争同键合格船：正式行严格 ≤1。"""
    sid = make_passable_ship()
    from services.seaworth_cert import create_draft, issue_formal_from_draft

    n = 16
    barrier = threading.Barrier(n)
    outcomes = []
    guard = threading.Lock()

    def worker(i: int) -> None:
        draft = create_draft({"ship_id": sid, "cert_no": f"SWC-LOAD-{i}-DR"}, "dispatcher")
        barrier.wait()
        try:
            issue_formal_from_draft(int(draft["id"]), f"SWC-LOAD-{i}-FM", "dispatcher")
            with guard:
                outcomes.append("ok")
        except Exception:
            with guard:
                outcomes.append("reject")

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert formal_count(sid) <= 1
    assert sum(1 for o in outcomes if o == "ok") == formal_count(sid)


def test_gate_rejected_is_value_error_subclass() -> None:
    """闸拒异常继承 ValueError，保证 API 统一回 400 而非 500。"""
    from services.thickness_gate import ThicknessGateRejected

    assert issubclass(ThicknessGateRejected, ValueError)
