"""功能01 · 失败测甲：海岚厚度未达标仍签正式时，正式行仍增 → 本支先亮红。

夹具：海岚号左舷三点 B-PORT-14/15/16，读数 8.4/8.6/8mm，门槛 10.0mm，
verdict 全为「不合格」。签发席若仍盖正式章，正式行（status='正式'）不得增加，
且必须留下中文拒因，并在适航/测厚同窗对照中亮红。
"""
from __future__ import annotations

import pytest

from dd_f01_lib import (
    HAILAN_NAME,
    PORT_FAIL_POINTS,
    THRESHOLD_MM,
    formal_count,
    make_blocked_hailan,
    make_logged_client,
    make_passable_ship,
)


def test_hailan_three_port_points_are_all_below_threshold() -> None:
    """夹具点名键值：三点读数与门槛、判定可点名。"""
    sid, readings = make_blocked_hailan()
    assert sid > 0
    assert len(readings) == 3
    for row, (_zone, side, mm) in zip(readings, PORT_FAIL_POINTS):
        assert row["plate_side"] == side
        assert row["reading_mm"] == mm
        assert row["min_allow_mm"] == THRESHOLD_MM
        assert mm < THRESHOLD_MM
        assert row["verdict"] == "不合格"


def test_issue_formal_blocked_adds_no_formal_row() -> None:
    """失败测甲核心：未达标船签正式 → 抛闸拒，正式行零增长。"""
    sid, _ = make_blocked_hailan()

    from services.seaworth_cert import create_draft, issue_formal_from_draft

    draft = create_draft(
        {"ship_id": sid, "cert_no": "SWC-F01A-DR", "remarks": "海岚闸拒复现"},
        "dispatcher",
    )
    assert formal_count(sid) == 0

    from services.thickness_gate import ThicknessGateRejected

    with pytest.raises(ThicknessGateRejected) as excinfo:
        issue_formal_from_draft(int(draft["id"]), "SWC-F01A-FM", "dispatcher")

    # 中文拒因必须可点名
    assert "测厚" in str(excinfo.value)
    assert formal_count(sid) == 0  # 正式行不得增加（当前实现会增 → 红）


def test_blocked_ship_gate_snapshot_records_reject_reason() -> None:
    """闸键写入坞检快照表，拒因中文留痕。"""
    sid, _ = make_blocked_hailan()

    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ThicknessGateRejected

    draft = create_draft({"ship_id": sid, "cert_no": "SWC-F01A-DR2"}, "dispatcher")
    with pytest.raises(ThicknessGateRejected):
        issue_formal_from_draft(int(draft["id"]), "SWC-F01A-FM2", "dispatcher")

    from services.thickness_gate import list_gate_snapshots

    snaps = [s for s in list_gate_snapshots(sid)]
    assert snaps, "被拒签必须留下闸快照"
    latest = snaps[0]
    assert latest["ship_id"] == sid
    assert latest["gate_pass"] in (0, False)
    assert latest["reject_reason"]  # 非空中文拒因
    assert "测厚" in latest["reject_reason"]


def test_http_issue_returns_400_with_chinese_reason() -> None:
    """接口页态：拒签回 400，error 为中文拒因；正式行零增长。"""
    sid, _ = make_blocked_hailan()

    from services.seaworth_cert import create_draft

    draft = create_draft({"ship_id": sid, "cert_no": "SWC-F01A-HTTP-DR"}, "dispatcher")
    client = make_logged_client()
    resp = client.post(
        f"/api/certificates/draft/{int(draft['id'])}/issue",
        json={"cert_no": "SWC-F01A-HTTP-FM"},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert "测厚" in body["error"]
    assert formal_count(sid) == 0


def test_gate_board_marks_hailan_red_with_reading_context() -> None:
    """总览闸板：海岚号红灯、中文拒因，并带测厚列同窗对照所需字段。"""
    sid, _ = make_blocked_hailan()

    from services.thickness_gate import gate_board

    board = gate_board()
    hail = next((b for b in board if b["ship_id"] == sid), None)
    assert hail is not None
    assert hail["ship_name"] == HAILAN_NAME
    assert hail["gate_pass"] in (0, False)
    assert hail["reject_reason"]
    # 测厚列同窗对照：至少能数出 3 个未达标点
    assert int(hail["fail_points"]) >= 3
    assert float(hail["min_reading_mm"]) < THRESHOLD_MM


def test_passable_ship_can_still_be_issued() -> None:
    """对照：合格船不被误伤，闸放行且正式行增 1。"""
    sid = make_passable_ship()

    from services.seaworth_cert import create_draft, issue_formal_from_draft

    draft = create_draft({"ship_id": sid, "cert_no": "SWC-F01A-OK-DR"}, "dispatcher")
    formal = issue_formal_from_draft(int(draft["id"]), "SWC-F01A-OK-FM", "dispatcher")
    assert formal["status"] == "正式"
    assert formal_count(sid) == 1
