"""适航放行证 service — draft/formal，正式签发作废草案；测厚门槛适航闸联防."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from db import connect, execute, fetch_all, fetch_one, write_tx
from services.thickness_gate import (
    ThicknessGateRejected,
    evaluate_ship,
    gate_lock,
    record_pass_in_tx,
    record_rejection,
)


def list_certificates(ship_id: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        sql = """
        SELECT c.*, s.ship_name, s.imo_code
        FROM seaworth_certificates c
        JOIN ships s ON s.id = c.ship_id
        """
        if ship_id:
            return fetch_all(conn, sql + " WHERE c.ship_id = ? ORDER BY c.id DESC", (ship_id,))
        return fetch_all(conn, sql + " ORDER BY c.id DESC")


def create_draft(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with connect() as conn:
        cid = execute(
            conn,
            """
            INSERT INTO seaworth_certificates
            (ship_id, cert_no, cert_kind, issued_at, issued_by, void_reason, superseded_by, status, remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(payload["ship_id"]),
                payload["cert_no"],
                payload.get("cert_kind", "适航"),
                None,
                None,
                None,
                None,
                "草案",
                payload.get("remarks", ""),
            ),
        )
        execute(
            conn,
            "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
            (actor, "draft", "seaworth_certificates", cid, payload["cert_no"], now),
        )
    with connect() as conn:
        return fetch_one(conn, "SELECT * FROM seaworth_certificates WHERE id = ?", (cid,)) or {}


def issue_formal_from_draft(draft_id: int, formal_cert_no: str, actor: str) -> dict[str, Any]:
    """正式签发作废同船草案；测厚门槛适航闸未过即拒签（正式行零增长）。

    同键 ship_id 船锁串行化争签；写事务 BEGIN IMMEDIATE 内复评测厚，
    放行时正式行与通过闸快照同事务双写。
    """
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    # 先取草案确定闸键（在锁外只读）
    with connect() as conn:
        draft = fetch_one(conn, "SELECT * FROM seaworth_certificates WHERE id = ?", (draft_id,))
    if not draft or draft["status"] != "草案":
        raise ValueError("只能由草案转正")
    ship_id = int(draft["ship_id"])

    with gate_lock(ship_id):
        # 锁内首次闸评；未过则独立短事务留拒签快照并拒回刷
        evaln = evaluate_ship(ship_id)
        if not evaln["gate_pass"]:
            record_rejection(ship_id, actor, cert_no=formal_cert_no)
            raise ThicknessGateRejected(evaln["reject_reason"])

        with write_tx() as conn:
            # 写锁内二次复评，杜绝 TOCTOU 争用
            evaln = evaluate_ship(ship_id)
            if not evaln["gate_pass"]:
                conn.rollback()
                record_rejection(ship_id, actor, cert_no=formal_cert_no)
                raise ThicknessGateRejected(evaln["reject_reason"])

            # 复核草案在写锁内仍是「草案」，防止并发争签把已作废草案再转正
            current_draft = fetch_one(
                conn, "SELECT status FROM seaworth_certificates WHERE id = ?", (draft_id,)
            )
            if not current_draft or current_draft["status"] != "草案":
                raise ValueError("该草案已被其他签发动作作废，禁止重复转正")

            execute(
                conn,
                """
                UPDATE seaworth_certificates
                SET status = '作废', void_reason = '正式证签发替代'
                WHERE ship_id = ? AND status = '草案' AND id != ?
                """,
                (ship_id, draft_id),
            )
            execute(
                conn,
                "UPDATE seaworth_certificates SET status = '作废', void_reason = '已转正' WHERE id = ?",
                (draft_id,),
            )
            formal_id = execute(
                conn,
                """
                INSERT INTO seaworth_certificates
                (ship_id, cert_no, cert_kind, issued_at, issued_by, void_reason, superseded_by, status, remarks)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ship_id,
                    formal_cert_no,
                    draft["cert_kind"],
                    now,
                    actor,
                    None,
                    draft_id,
                    "正式",
                    "由草案签发",
                ),
            )
            # 同事务双写：正式行 + 通过闸快照（影子账册）
            record_pass_in_tx(conn, ship_id, actor, formal_cert_no, evaln)
            execute(
                conn,
                "UPDATE ships SET dock_status = '适航待证' WHERE id = ?",
                (ship_id,),
            )
            execute(
                conn,
                "INSERT INTO audit_log (actor, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
                (actor, "issue_formal", "seaworth_certificates", formal_id, formal_cert_no, now),
            )

    with connect() as conn:
        row = fetch_one(conn, "SELECT * FROM seaworth_certificates WHERE id = ?", (formal_id,))
        return row or {}