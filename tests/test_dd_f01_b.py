"""功能01 · 失败测乙：齐套灯把未达标/缺测的船误标为正式齐套 → 本支再亮红。

假绿分属 hull_thickness、seaworth_cert、exit_survey 三页，共用同一条
thickness_gate 判定（同键 ship_id），detention_box 单点补丁救不了这三红。
"""
from __future__ import annotations

from dd_f01_lib import (
    formal_count,
    make_blocked_hailan,
    make_no_reading_ship,
    make_passable_ship,
)


def test_hull_gate_verdict_red_for_blocked_hailan() -> None:
    """hull_thickness 侧：海岚号齐套灯必须红。"""
    sid, _ = make_blocked_hailan()

    from services.thickness_gate import evaluate_ship, ship_thickness_pass

    assert ship_thickness_pass(sid) is False
    evaln = evaluate_ship(sid)
    assert evaln["gate_pass"] in (0, False)
    assert evaln["fail_points"] >= 3
    assert evaln["reject_reason"]


def test_seaworth_readiness_red_and_no_formal_for_blocked() -> None:
    """seaworth_cert 侧：未达标船齐套灯红，且不可转正。"""
    sid, _ = make_blocked_hailan()

    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ThicknessGateRejected, ship_thickness_pass

    assert ship_thickness_pass(sid) is False
    draft = create_draft({"ship_id": sid, "cert_no": "SWC-F01B-DR"}, "dispatcher")
    try:
        issue_formal_from_draft(int(draft["id"]), "SWC-F01B-FM", "dispatcher")
        raised = False
    except ThicknessGateRejected:
        raised = True
    assert raised is True
    assert formal_count(sid) == 0


def test_exit_survey_checklist_uses_gate_for_blocked() -> None:
    """exit_survey 侧：齐套灯 thickness_ok 与闸同源，未达标为 False。"""
    sid, _ = make_blocked_hailan()

    from services.exit_survey import build_checklist
    from services.thickness_gate import ship_thickness_pass

    checklist = build_checklist(sid)
    assert checklist["thickness_ok"] is False
    assert checklist["thickness_ok"] == ship_thickness_pass(sid)


def test_missing_reading_is_red_not_green() -> None:
    """缺测厚联查：空测号不得被 all([])=True 误判为齐套绿灯。"""
    sid = make_no_reading_ship()

    from services.exit_survey import build_checklist
    from services.thickness_gate import evaluate_ship, ship_thickness_pass

    assert ship_thickness_pass(sid) is False
    evaln = evaluate_ship(sid)
    assert evaln["gate_pass"] in (0, False)
    assert "缺" in evaln["reject_reason"] or "测厚" in evaln["reject_reason"]
    assert build_checklist(sid)["thickness_ok"] is False


def test_passable_ship_lights_green_everywhere() -> None:
    """对照绿灯：合格船三处齐套灯一致为绿，且可转正。"""
    sid = make_passable_ship()

    from services.exit_survey import build_checklist
    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ship_thickness_pass

    assert ship_thickness_pass(sid) is True
    assert build_checklist(sid)["thickness_ok"] is True
    draft = create_draft({"ship_id": sid, "cert_no": "SWC-F01B-OK-DR"}, "dispatcher")
    formal = issue_formal_from_draft(int(draft["id"]), "SWC-F01B-OK-FM", "dispatcher")
    assert formal["status"] == "正式"
    assert formal_count(sid) == 1
