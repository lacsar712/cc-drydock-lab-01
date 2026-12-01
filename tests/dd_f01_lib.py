"""drydock-01 测厚门槛适航闸 · 共享夹具库（功能01 复现专用）.

每个用例使用独立临时 SQLite，键值显式、可点名，避免依赖种子数据的隐式排序。
海岚号现场补记01：左舷三点测厚未达门槛，签发席仍盖正式章 → 本夹具复现该假绿。
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

TMP_ROOT = Path(tempfile.mkdtemp(prefix="dd-f01-"))

# 先把 main 一次性导入（其模块级 seed_data 仅在首次导入执行一次），
# 让 seed 落在受控临时库，后续各用例重指 db 时不会再被 seed 污染。
import db as _bootstrap_db  # noqa: E402

_bootstrap_db.DATA_DIR = TMP_ROOT
_bootstrap_db.DB_PATH = TMP_ROOT / "_bootstrap.sqlite3"
_bootstrap_db.DB_PATH.unlink(missing_ok=True)
import main  # noqa: E402,F401

# 现场点名键值：海岚号左舷三点，最小允许板厚门槛 10.0mm
HAILAN_IMO = "9870123"
HAILAN_NAME = "海岚号"
THRESHOLD_MM = 10.0
PORT_FAIL_POINTS = [
    ("B-PORT-14", "左舷", 8.4),
    ("B-PORT-15", "左舷", 8.6),
    ("B-PORT-16", "左舷", 8.8),
]
GAUGE_SERIAL = "UT-4412"


def fresh_db(db_name: str):
    """把 db 模块指向本用例独占的库文件并重建 schema。"""
    import db

    db.DATA_DIR = TMP_ROOT
    db.DB_PATH = TMP_ROOT / db_name
    db.DB_PATH.unlink(missing_ok=True)
    db.init_schema()
    return db


def _create_ship(name: str, imo: str, actor: str = "dispatcher") -> int:
    from services.ship_registry import create_ship

    ship = create_ship(
        {
            "imo_code": imo,
            "ship_name": name,
            "ship_type": "散货船",
            "gross_tonnage": 58200.0,
            "flag_state": "中国",
        },
        actor,
    )
    return int(ship["id"])


def _add_reading(sid: int, zone: str, side: str, mm: float, actor: str = "dispatcher") -> dict:
    from services.hull_thickness import record_reading

    return record_reading(
        {
            "ship_id": sid,
            "zone_code": zone,
            "plate_side": side,
            "reading_mm": mm,
            "min_allow_mm": THRESHOLD_MM,
            "gauge_serial": GAUGE_SERIAL,
        },
        actor,
    )


def make_blocked_hailan(actor: str = "dispatcher") -> tuple[int, list[dict]]:
    """海岚号：左舷三点全部低于门槛（verdict 均为 不合格），适航闸应拒签。"""
    fresh_db("hailan_blocked.sqlite3")
    sid = _create_ship(HAILAN_NAME, HAILAN_IMO, actor)
    readings = [_add_reading(sid, zone, side, mm, actor) for zone, side, mm in PORT_FAIL_POINTS]
    return sid, readings


def make_passable_ship(name: str = "顺达号", imo: str = "9100001") -> int:
    """全部测点合格的船，适航闸应放行（用于对照绿灯与争用串行化）。"""
    fresh_db(f"passable_{imo}.sqlite3")
    sid = _create_ship(name, imo)
    for zone, side, mm in [
        ("B-PORT-14", "左舷", 12.4),
        ("B-STB-14", "右舷", 12.8),
        ("D-BOT-03", "底板", 11.6),
    ]:
        _add_reading(sid, zone, side, mm)
    return sid


def make_no_reading_ship(name: str = "空测号", imo: str = "9100002") -> int:
    """无任何测厚记录的船：缺测厚联查，闸也应拒（红灯）。"""
    fresh_db("no_reading.sqlite3")
    return _create_ship(name, imo)


def make_reconcile_scene() -> tuple[int, int]:
    """同一库内并置「被拒海岚号」与「合格顺达号」，供影子对账正式簿联查。"""
    fresh_db("reconcile.sqlite3")
    blocked_sid = _create_ship(HAILAN_NAME, HAILAN_IMO)
    for zone, side, mm in PORT_FAIL_POINTS:
        _add_reading(blocked_sid, zone, side, mm)
    ok_sid = _create_ship("顺达号", "9100001")
    for zone, side, mm in [
        ("B-PORT-14", "左舷", 12.4),
        ("B-STB-14", "右舷", 12.8),
        ("D-BOT-03", "底板", 11.6),
    ]:
        _add_reading(ok_sid, zone, side, mm)
    return blocked_sid, ok_sid


def formal_count(ship_id: int) -> int:
    import db

    with db.connect() as conn:
        row = db.fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM seaworth_certificates WHERE ship_id = ? AND status = '正式'",
            (ship_id,),
        )
        return int(row["n"]) if row else 0


def draft_count(ship_id: int) -> int:
    import db

    with db.connect() as conn:
        row = db.fetch_one(
            conn,
            "SELECT COUNT(*) AS n FROM seaworth_certificates WHERE ship_id = ? AND status = '草案'",
            (ship_id,),
        )
        return int(row["n"]) if row else 0


def make_logged_client(username: str = "dispatcher", password: str = "drydock"):
    """已登录的 Starlette TestClient，用于校验接口/页态（含中文拒因回包）。"""
    from starlette.testclient import TestClient

    import main

    client = TestClient(app=main.app)
    resp = client.post(
        "/login", data={"username": username, "password": password}, follow_redirects=False
    )
    assert resp.status_code in (302, 303), resp.status_code
    return client
