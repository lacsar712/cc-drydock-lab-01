"""测厚门槛适航闸（drydock-01 主能力）.

定边：正式边。适航签发与测厚主表 thickness_readings 同键 ship_id 联查；
未达标或缺测厚即拒签，并把闸键写入坞检快照表 thickness_gate_snapshots（影子账册，
与扣留匣 detention_vault 分流）。下游（适航/出坞）只读本闸判定，禁止并轨旁路。

并发：进程内每船一把锁，配合写事务 BEGIN IMMEDIATE，串行化「争签」与「测厚回写」。
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Iterator

from contextlib import contextmanager

from db import connect, execute, fetch_all, fetch_one, write_tx


class ThicknessGateRejected(ValueError):
    """测厚门槛未通过，正式签发作废并拒回刷（继承 ValueError → API 统一回 400）。"""


# 进程内每船闸锁注册表（同键争用串行化）
_SHIP_LOCKS: dict[int, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


def ship_lock(ship_id: int) -> threading.RLock:
    with _LOCKS_GUARD:
        lock = _SHIP_LOCKS.get(ship_id)
        if lock is None:
            lock = threading.RLock()
            _SHIP_LOCKS[ship_id] = lock
        return lock


@contextmanager
def gate_lock(ship_id: int) -> Iterator[threading.RLock]:
    lock = ship_lock(ship_id)
    lock.acquire()
    try:
        yield lock
    finally:
        lock.release()


def _now() -> str:
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def _read_readings(conn, ship_id: int) -> list[dict[str, Any]]:
    return fetch_all(
        conn,
        "SELECT * FROM thickness_readings WHERE ship_id = ? ORDER BY id ASC",
        (ship_id,),
    )


def evaluate_ship(ship_id: int) -> dict[str, Any]:
    """按测厚主表权威数值判定该船是否越过测厚门槛（同键联查，不依赖缓存 verdict）。"""
    with connect() as conn:
        ship = fetch_one(conn, "SELECT id, ship_name FROM ships WHERE id = ?", (ship_id,))
        readings = _read_readings(conn, ship_id)

    ship_name = ship["ship_name"] if ship else ""
    total = len(readings)
    if total == 0:
        return {
            "ship_id": ship_id,
            "ship_name": ship_name,
            "gate_pass": False,
            "reject_reason": "缺少测厚联查记录，未达测厚门槛，禁止签发适航证",
            "fail_points": 0,
            "total_points": 0,
            "min_reading_mm": None,
            "min_allow_mm": None,
        }

    fail_rows = [r for r in readings if float(r["reading_mm"]) < float(r["min_allow_mm"])]
    min_row = min(readings, key=lambda r: float(r["reading_mm"]))
    min_reading = float(min_row["reading_mm"])
    min_allow = float(min_row["min_allow_mm"])

    if fail_rows:
        zones = "、".join(
            f"{r['plate_side']}{r['zone_code']}({r['reading_mm']}mm<{r['min_allow_mm']}mm)"
            for r in fail_rows
        )
        reason = (
            f"测厚未达门槛：{len(fail_rows)}个测点低于最小允许板厚（{zones}），"
            "禁止签发正式适航证"
        )
        return {
            "ship_id": ship_id,
            "ship_name": ship_name,
            "gate_pass": False,
            "reject_reason": reason,
            "fail_points": len(fail_rows),
            "total_points": total,
            "min_reading_mm": min_reading,
            "min_allow_mm": min_allow,
        }

    return {
        "ship_id": ship_id,
        "ship_name": ship_name,
        "gate_pass": True,
        "reject_reason": "",
        "fail_points": 0,
        "total_points": total,
        "min_reading_mm": min_reading,
        "min_allow_mm": min_allow,
    }


def ship_thickness_pass(ship_id: int) -> bool:
    return bool(evaluate_ship(ship_id)["gate_pass"])


def _insert_snapshot(
    conn,
    ship_id: int,
    gate_pass: bool,
    actor: str,
    reject_reason: str = "",
    cert_no: str | None = None,
    evaln: dict[str, Any] | None = None,
) -> int:
    evaln = evaln or evaluate_ship(ship_id)
    return execute(
        conn,
        """
        INSERT INTO thickness_gate_snapshots
        (ship_id, gate_key, gate_pass, reject_reason, fail_points, total_points,
         min_reading_mm, min_allow_mm, cert_no, actor, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ship_id,
            f"ship:{ship_id}",
            1 if gate_pass else 0,
            reject_reason or None,
            int(evaln.get("fail_points", 0)),
            int(evaln.get("total_points", 0)),
            evaln.get("min_reading_mm"),
            evaln.get("min_allow_mm"),
            cert_no,
            actor,
            _now(),
        ),
    )


def record_rejection(ship_id: int, actor: str, cert_no: str | None = None) -> dict[str, Any]:
    """拒签路径：独立短事务落闸快照（即使外层拒签也必须留痕）。"""
    evaln = evaluate_ship(ship_id)
    with write_tx() as conn:
        sid = _insert_snapshot(
            conn, ship_id, False, actor, reject_reason=evaln["reject_reason"],
            cert_no=cert_no, evaln=evaln,
        )
    return {"snapshot_id": sid, "evaluation": evaln}


def record_pass_in_tx(
    conn, ship_id: int, actor: str, cert_no: str | None, evaln: dict[str, Any]
) -> int:
    """放行路径：与正式行同一事务内写通过快照（同事务双写）。"""
    return _insert_snapshot(
        conn, ship_id, True, actor, reject_reason="", cert_no=cert_no, evaln=evaln
    )


def list_gate_snapshots(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        if ship_id:
            return fetch_all(
                conn,
                """
                SELECT g.*, s.ship_name, s.imo_code
                FROM thickness_gate_snapshots g
                JOIN ships s ON s.id = g.ship_id
                WHERE g.ship_id = ? ORDER BY g.id DESC
                """,
                (ship_id,),
            )
        return fetch_all(
            conn,
            """
            SELECT g.*, s.ship_name, s.imo_code
            FROM thickness_gate_snapshots g
            JOIN ships s ON s.id = g.ship_id
            ORDER BY g.id DESC
            """,
        )


def gate_board() -> list[dict[str, Any]]:
    """总览闸板：每船当前闸状态 + 测厚同窗对照字段（红/绿灯）。"""
    with connect() as conn:
        ships = fetch_all(conn, "SELECT id, ship_name, imo_code FROM ships ORDER BY id")
    board: list[dict[str, Any]] = []
    for ship in ships:
        evaln = evaluate_ship(int(ship["id"]))
        board.append(
            {
                "ship_id": evaln["ship_id"],
                "ship_name": evaln["ship_name"],
                "imo_code": ship["imo_code"],
                "gate_pass": 1 if evaln["gate_pass"] else 0,
                "reject_reason": evaln["reject_reason"],
                "fail_points": evaln["fail_points"],
                "total_points": evaln["total_points"],
                "min_reading_mm": evaln["min_reading_mm"],
                "min_allow_mm": evaln["min_allow_mm"],
            }
        )
    return board


def reconcile_gate_vs_formal() -> list[dict[str, Any]]:
    """影子闸快照对账正式簿：被闸拒（存在拒绝快照）的船不得有正式证，差异为 0 才平账。"""
    with connect() as conn:
        rejected_ships = fetch_all(
            conn,
            """
            SELECT ship_id,
                   SUM(CASE WHEN gate_pass = 0 THEN 1 ELSE 0 END) AS reject_n,
                   SUM(CASE WHEN gate_pass = 1 THEN 1 ELSE 0 END) AS pass_n
            FROM thickness_gate_snapshots
            GROUP BY ship_id
            HAVING reject_n > 0
            """,
        )
        diffs: list[dict[str, Any]] = []
        for row in rejected_ships:
            ship_id = int(row["ship_id"])
            # 该船最后一次闸判定若为拒绝，则当前不得持有正式证
            latest = fetch_one(
                conn,
                "SELECT gate_pass FROM thickness_gate_snapshots WHERE ship_id = ? ORDER BY id DESC LIMIT 1",
                (ship_id,),
            )
            formal = fetch_one(
                conn,
                "SELECT COUNT(*) AS n FROM seaworth_certificates WHERE ship_id = ? AND status = '正式'",
                (ship_id,),
            )
            formal_n = int(formal["n"]) if formal else 0
            if latest and int(latest["gate_pass"]) == 0 and formal_n != 0:
                diffs.append(
                    {
                        "ship_id": ship_id,
                        "reason": "闸拒船仍持有正式适航证",
                        "formal_rows": formal_n,
                        "reject_snapshots": int(row["reject_n"]),
                    }
                )
        return diffs
