# cc-drydock-lab · 坞检台

**领域**：其他垂类 · 其他（船舶坞修适航）  
**题号前缀**：`drydock-*`  
**端口**：12920  
**栈**：Starlette + Uvicorn + SQLite；多 HTML 真翻页 + 左侧钢蓝导航轨

## 主链（中文 UI）

船名册 → 进坞申请 → 船体测厚 → 缺陷分级 → 修复工单 → 适航放行证（草案/正式，正式签发作废草案）→ 扣留匣 → 出坞贯验

## 测厚门槛适航闸（drydock-01 主能力）

- **定边（正式边）**：适航正式签发与测厚主表 `thickness_readings` 同键 `ship_id` 联查；读数低于最小允许板厚（含临界/不合格）或缺测厚记录即拒签，正式行零增长。
- **闸快照表** `thickness_gate_snapshots`：每次闸评写闸键、红/绿、中文拒因与测厚对照字段；放行路径正式行与通过快照**同事务双写**，与扣留匣 `detention_vault` 分流（匣册/正式簿不并轨）。
- **并发同锁**：每船一把进程锁 + 写事务 `BEGIN IMMEDIATE`，串行化「争签」与「测厚回写」，禁止无锁双成。并发脚本 `tests/race_dd_thick_01.py`。
- 下游只读这一条正式边：适航页、出坞贯验齐套灯均调用同一闸判定，缺测/未达标一律红灯。
- 拒因中文与测厚列同窗对照；测厚页与适航页支持列表点击 → 详情卡片。
- 只读联查接口：`GET /api/thickness-gate/board`、`/api/thickness-gate/snapshots`、`/api/thickness-gate/reconcile`。

## 账号

| 用户名 | 密码 | 权限 |
|--------|------|------|
| dispatcher | drydock | 写库 |
| observer | drydock | 只读 |

## 启动

```powershell
cd claude-workspace/cc-drydock-lab
docker compose up -d --build
```

登录：http://127.0.0.1:12920/login

## 自检

```powershell
cd claude-workspace/scripts
python _baseline_thickness.py cc-drydock-lab
python _smoke_lab_access.py --dir ../cc-drydock-lab
```

## 外部设备占位

- `GET/POST /api/stubs/ultrasonic-gauge` → 501
- `GET/POST /api/stubs/dock-gate-plc` → 501

## 目录

- `backend/` Starlette 路由、services、seed、db
- `frontend/` 多页 HTML + `js/pages/*.js`
- `tests/` 主链与 seed 单测