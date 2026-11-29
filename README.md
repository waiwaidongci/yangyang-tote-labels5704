# 周转箱码标复印优先序

迁羽剧场巡演道具仓的纯后端工作流。把条码对比度、褶皱面积、扫码延迟和涂胶龄关联到标签重印结论。供装车岗按重印风险派单，保留弱分类器权重和漏判结果。

## 本机启动

```bash
cp .env.example .env
docker compose up -d --build --wait
curl --fail http://127.0.0.1:18242/healthz
curl --fail http://127.0.0.1:18242/api/workflow
```

直接访问 API 使用端口 19242，通过网关使用 18242，PostgreSQL 映射至 17742。所有对外端口绑定到回环地址。`/openapi.json` 提供请求与响应结构。Redis、PostgreSQL、API、后台作业和 Nginx 网关各自带健康检查。

首次启动会按 `SEED_DEMO=true` 准备 `tour-tote-Z17.csv` 的合成观测及三种角色。可在容器里执行 `docker compose exec -T backend python -m scripts.seed_demo` 重跑装载。密码 `Local-tote-2026!` 仅供本地演示。非演示部署应设置独立的 `JWT_SECRET` 和 `POSTGRES_PASSWORD`，禁用 `SEED_DEMO`，并按部署环境配置 TLS。手工清理使用 `docker compose down`。只有明确要清除本地数据时才加 `-v`。

| 用户 | 角色权限 |
|---|---|
| analyst | 导入观测、提交计算、开车次、确认扫码、重排配码、确认装车、浏览并下载已发布产物 |
| reviewer | 审核门槛、记录最终结论、读取审计、下载已发布产物 |
| reader | 查看观测、运行摘要、车次配法和已发布产物 |

## 按班次交接

1. 分析员在 08:30 从 `POST /api/auth/login` 获得令牌。
2. 值班员通过 `GET /api/tote-labels` 定位 `tour-tote-Z17.csv`。自有批次通过 `POST /api/tote-labels` 以名称和 JSON 行导入。CSV 文件通过 `POST /api/tote-labels/csv?name=<文件名>` 上传，请求类型为 `text/csv`。
3. 通过 `POST /api/runs` 提交 `dataset_id` 及可选 `parameters`。重复请求复用 `Idempotency-Key`。
4. 运行从 `queued` 进入 `running`，最终保存 `succeeded` 或 `failed`。使用 `GET /api/runs/{id}` 获取结果。通过 `GET /api/runs/{id}/triage` 分页取得待复核项。
5. 审核员检查 自适应提升分类 指标 `holdout_f1`。门槛为 ≥ 0.65，低质量输出只能拒绝。
6. 审核员向 `PUT /api/runs/{id}/review` 写入 `approve` 或 `reject` 及说明。
7. 下游从 `GET /api/runs/{id}/release` 取带输入 SHA-256 的发布清单，并从同前缀的 `release.csv` 获取观测级或特征级交付。

登录请求样例

```bash
curl --fail http://127.0.0.1:18242/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"analyst","password":"Local-tote-2026!"}'
```

后续请求需提供 `Authorization: Bearer <access_token>`。读接口使用 `limit`、`offset` 分页。数据名称在同一工程内唯一，重复上传相同内容返回同一批次 ID。

## 装车配码

获批模型落地后，装车岗按以下顺序配码装车。同箱可扫出多个旧码，同一码也可能被多箱读到；每对箱码只保留最新实测，重印风险由最新获批模型算出。

1. `POST /api/trucks` 开车次，名称唯一，重复提交返回同一车次。
2. `POST /api/trucks/{id}/scans` 上报或更正扫码，`retract` 撤销误读。每次确认推进 `scan_version`。
3. `POST /api/trucks/{id}/plans` 用最新获批模型重排：同车一码只配一箱，已装车的箱照用原码；待装箱先尽量多留旧签，再把总风险压到最低，配不到码的重印。扫码版本与模型都未变时复用既有计划。
4. `POST /api/trucks/{id}/loads` 凭回执号确认装车。若更正先确认（计划版本过期）返回 `plan_stale`，须重排后再装。回执重试返回原回执，不重复占码。
5. `GET /api/trucks/{id}/boxes/{box}` 回读装车时的码与风险以及当前配法；`GET /api/trucks/{id}/plans/current` 查看整车当前配法（`stale` 表示需重排）。

## 观测与算法

每行均需提供批次内唯一的 `id`。范围、参数默认值和错误由 `/api/workflow` 与 API 共同约束。

| 字段 | 输入范围 |
|---|---|
| `contrast` | 0–100 |
| `wrinkle_pct` | 0–100 |
| `scan_ms` | 20–2500 |
| `print_age` | 0–700 |
| `relabel` | 0–1 |

调优字段为 `rounds`。可查阅 `backend/src/domain/algorithm.py` 中的拟合、指标和导出字段；获批运行的桩模型随报告保存，`backend/src/domain/loading.py` 用它给箱码对算重印风险并配码。`fixture.py` 固定模拟数据随机种子，作业保存输入哈希及算法参数。演示数据用于验证代码和交接流程，门槛为该模拟团队的验收设置。

## 源码

- `backend/src/domain/` 定义观测、算法、复核门槛、样本和装车配码。
- `backend/src/routes/`、`schemas/`、`services/`、`models/` 分别处理 HTTP、数据结构、业务和查询。
- `backend/src/worker.py` 执行后台任务。PostgreSQL 保存队列和领取租约，Redis 加速唤醒并执行请求配额。
- `backend/migrations/` 保存数据库约束。角色、作业状态及审核枚举同时见 `backend/src/enums.py`。

本地开发可在宿主机运行 Python 3.11。安装 `backend/requirements.txt` 并设置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET` 后，在 `backend/` 执行 `uvicorn src.app:app` 及 `python -m src.worker`。也可以直接通过 Compose 验证完整工作流。

License: MIT
