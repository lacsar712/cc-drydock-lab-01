"""功能01 补充：门槛判定参数化、HTTP 守卫、缺测/临界边界、快照与对账不变量。

加厚 P6 压迫面：单点判定、边界值、只读权限、接口页态、影子对账全覆盖。
"""
from __future__ import annotations

import pytest

from dd_f01_lib import (
    THRESHOLD_MM,
    formal_count,
    fresh_db,
    make_blocked_hailan,
    make_logged_client,
    make_no_reading_ship,
    make_passable_ship,
    make_reconcile_scene,
)


# ---------- 门槛权威判定（不依赖缓存 verdict，按数值） ----------
@pytest.mark.parametrize(
    "reading,minimum,expected_pass",
    [
        (10.0, 10.0, True),    # 恰等门槛 → 合格放行
        (10.01, 10.0, True),
        (9.99, 10.0, False),   # 临界（差 0.01）→ 仍未达门槛
        (9.5, 10.0, False),    # 临界带内 → 拒
        (9.49, 10.0, False),   # 不合格边界 → 拒
        (8.4, 10.0, False),
        (12.8, 10.0, True),
    ],
)
def test_verdict_threshold_matrix(reading, minimum, expected_pass) -> None:
    fresh_db(f"matrix_{reading}_{minimum}.sqlite3")
    from dd_f01_lib import _create_ship, _add_reading
    from services.thickness_gate import ship_thickness_pass

    sid = _create_ship(f"矩阵船{reading}", f"990{int(reading*100)}")
    _add_reading(sid, "Z-1", "左舷", reading)
    # 直接以本用例门槛覆盖
    from services.hull_thickness import record_reading
    record_reading(
        {"ship_id": sid, "zone_code": "Z-2", "plate_side": "底板",
         "reading_mm": reading, "min_allow_mm": minimum},
        "dispatcher",
    )
    assert ship_thickness_pass(sid) is expected_pass


def test_any_single_below_threshold_blocks_whole_ship() -> None:
    """多点中只要 1 点未达门槛，整船闸拒。"""
    fresh_db("one_bad.sqlite3")
    from dd_f01_lib import _create_ship, _add_reading
    from services.thickness_gate import evaluate_ship

    sid = _create_ship("一坏点船", "9910001")
    _add_reading(sid, "B-STB-14", "右舷", 12.8)
    _add_reading(sid, "D-BOT-03", "底板", 11.6)
    _add_reading(sid, "B-PORT-14", "左舷", 9.8)  # 唯一坏点
    ev = evaluate_ship(sid)
    assert ev["gate_pass"] is False
    assert ev["fail_points"] == 1
    assert "B-PORT-14" in ev["reject_reason"]


def test_missing_reading_reason_mentions_gap() -> None:
    sid = make_no_reading_ship()
    from services.thickness_gate import evaluate_ship

    ev = evaluate_ship(sid)
    assert ev["gate_pass"] is False
    assert ev["total_points"] == 0
    assert ("缺" in ev["reject_reason"]) or ("测厚" in ev["reject_reason"])


# ---------- HTTP 权限与页态 ----------
def test_observer_cannot_issue_even_for_passable_ship() -> None:
    sid = make_passable_ship()
    from services.seaworth_cert import create_draft

    draft = create_draft({"ship_id": sid, "cert_no": "SWC-RO-DR"}, "dispatcher")
    client = make_logged_client("observer", "drydock")
    resp = client.post(
        f"/api/certificates/draft/{int(draft['id'])}/issue",
        json={"cert_no": "SWC-RO-FM"},
    )
    assert resp.status_code == 403
    assert formal_count(sid) == 0


def test_board_endpoint_shape_and_lamps() -> None:
    make_blocked_hailan()
    client = make_logged_client()
    items = client.get("/api/thickness-gate/board").json()["items"]
    assert items
    required = {"ship_id", "ship_name", "gate_pass", "reject_reason", "fail_points",
                "total_points", "min_reading_mm", "min_allow_mm"}
    for row in items:
        assert required.issubset(row.keys())
        assert row["gate_pass"] in (0, 1)


def test_reconcile_endpoint_reports_balanced() -> None:
    make_reconcile_scene()
    client = make_logged_client()
    payload = client.get("/api/thickness-gate/reconcile").json()
    assert payload["balanced"] is True
    assert payload["diffs"] == []


def test_snapshots_endpoint_filterable_by_ship() -> None:
    sid, _ = make_blocked_hailan()
    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ThicknessGateRejected

    draft = create_draft({"ship_id": sid, "cert_no": "SWC-SNAP-DR"}, "dispatcher")
    with pytest.raises(ThicknessGateRejected):
        issue_formal_from_draft(int(draft["id"]), "SWC-SNAP-FM", "dispatcher")
    client = make_logged_client()
    items = client.get(f"/api/thickness-gate/snapshots?ship_id={sid}").json()["items"]
    assert items and all(i["ship_id"] == sid for i in items)
    assert items[0]["gate_pass"] == 0
    assert items[0]["gate_key"] == f"ship:{sid}"


# ---------- 不变量 ----------
def test_blocked_ship_keeps_draft_but_never_formal() -> None:
    sid, _ = make_blocked_hailan()
    from services.seaworth_cert import create_draft, issue_formal_from_draft, list_certificates
    from services.thickness_gate import ThicknessGateRejected

    create_draft({"ship_id": sid, "cert_no": "SWC-INV-DR"}, "dispatcher")
    draft2 = create_draft({"ship_id": sid, "cert_no": "SWC-INV-DR2"}, "dispatcher")
    for d in (draft2,):
        with pytest.raises(ThicknessGateRejected):
            issue_formal_from_draft(int(d["id"]), "SWC-INV-FM", "dispatcher")
    certs = list_certificates(sid)
    assert all(c["status"] != "正式" for c in certs)
    assert formal_count(sid) == 0


def test_rejection_snapshot_persists_after_error() -> None:
    """拒签抛错后快照仍须留痕（独立短事务，不被外层回滚带走）。"""
    sid, _ = make_blocked_hailan()
    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ThicknessGateRejected, list_gate_snapshots

    draft = create_draft({"ship_id": sid, "cert_no": "SWC-PERSIST-DR"}, "dispatcher")
    with pytest.raises(ThicknessGateRejected):
        issue_formal_from_draft(int(draft["id"]), "SWC-PERSIST-FM", "dispatcher")
    snaps = list_gate_snapshots(sid)
    assert any(s["gate_pass"] == 0 and s["reject_reason"] for s in snaps)


def test_hailan_threshold_constant_is_10mm() -> None:
    assert THRESHOLD_MM == 10.0
