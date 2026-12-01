#!/usr/bin/env python3
"""race_dd_thick_01 · 测厚门槛适航闸并发争签脚本（打同锁）。

两路（默认 8 路）抢同一闸键 ship_id：
  - 海岚号（未达标）：期望 0 路成功、正式行 0、全部闸拒；
  - 顺达号（合格）  ：期望最多 1 路正式，船锁串行化，禁止无锁双成。
退出码 0 = 闸锁有效；非 0 = 复现「无锁双成」假绿。

用法：
  python -m tests.race_dd_thick_01            # 库内
  python tests/race_dd_thick_01.py --threads 8
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.setdefault("DRYDOCK_DATA", tempfile.mkdtemp(prefix="race-dd-thick-01-"))

from dd_f01_lib import (  # noqa: E402
    formal_count,
    make_blocked_hailan,
    make_passable_ship,
)


def race_blocked(threads_n: int) -> dict:
    sid, _ = make_blocked_hailan()
    from services.seaworth_cert import create_draft, issue_formal_from_draft
    from services.thickness_gate import ThicknessGateRejected

    ok, rejected, other = [], [], []
    barrier = threading.Barrier(threads_n)
    lock = threading.Lock()

    def worker(idx: int) -> None:
        draft = create_draft({"ship_id": sid, "cert_no": f"RACE-B-{idx}-DR"}, "dispatcher")
        barrier.wait()
        try:
            issue_formal_from_draft(int(draft["id"]), f"RACE-B-{idx}-FM", "dispatcher")
            with lock:
                ok.append(idx)
        except ThicknessGateRejected:
            with lock:
                rejected.append(idx)
        except Exception as exc:  # pragma: no cover - 诊断用
            with lock:
                other.append(f"{idx}:{exc!r}")

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(threads_n)]
    t0 = time.perf_counter()
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return {
        "case": "blocked_hailan",
        "ship_id": sid,
        "threads": threads_n,
        "succeeded": len(ok),
        "rejected": len(rejected),
        "other": other,
        "formal_rows": formal_count(sid),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def race_passable(threads_n: int) -> dict:
    sid = make_passable_ship()
    from services.seaworth_cert import create_draft, issue_formal_from_draft

    ok, failed = [], []
    barrier = threading.Barrier(threads_n)
    lock = threading.Lock()

    def worker(idx: int) -> None:
        draft = create_draft({"ship_id": sid, "cert_no": f"RACE-G-{idx}-DR"}, "dispatcher")
        barrier.wait()
        try:
            issue_formal_from_draft(int(draft["id"]), f"RACE-G-{idx}-FM", "dispatcher")
            with lock:
                ok.append(idx)
        except Exception as exc:
            with lock:
                failed.append(f"{idx}:{exc!r}")

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(threads_n)]
    t0 = time.perf_counter()
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return {
        "case": "passable_ship",
        "ship_id": sid,
        "threads": threads_n,
        "succeeded": len(ok),
        "failed": failed,
        "formal_rows": formal_count(sid),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="race_dd_thick_01 测厚闸并发争签")
    parser.add_argument("--threads", type=int, default=8)
    args = parser.parse_args()

    blocked = race_blocked(args.threads)
    passable = race_passable(args.threads)
    print("=== race_dd_thick_01 ===")
    for r in (blocked, passable):
        print(r)

    failed = False
    if blocked["succeeded"] != 0 or blocked["formal_rows"] != 0:
        failed = True
        print("[FAIL] 未达标海岚号出现争签成功/正式行增长 → 无锁双成假绿")
    if passable["formal_rows"] > 1:
        failed = True
        print("[FAIL] 合格船同键并发生成多张正式证 → 船锁未串行化")

    if failed:
        print("RESULT: RED（闸锁失效）")
        return 1
    print("RESULT: GREEN（同锁串行化，被拒船正式行零，合格船至多一证）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
