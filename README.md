# 会员小程序「转人工服务」接口

本仓库交付会员端转人工的最小闭环：会员提交求助请求（未关闭最多 3 个）、查看自己的请求与消息、追加补充；员工在工作台回复，本单提供领域函数 `add_staff_reply()` 并通过事件总线发出 `support.replied`。全部数据为虚构测试数据，交付物不含客户名称与真实个人信息。

## 技术栈

- Python 3.11+（本次验证 3.13.14）
- FastAPI 0.115.14、SQLAlchemy 2.0.51、Alembic 1.18.5、psycopg 3.2.13
- PostgreSQL 16
- pytest 8.4.2、httpx 0.27.2

## 目录

```
app/
  main.py                      应用装配、启动即校验工作时间配置
  config.py                    仅从环境变量读取配置
  db.py                        Engine 与请求级 Session
  clock.py                     统一时间源（测试冻结时间）
  models.py                    support_handoffs / support_handoff_messages / alert_logs
  errors.py                    统一错误体
  mini/support/
    api.py                     4 个会员端路由
    service.py                 创建、列表、详情、追加、add_staff_reply
    work_hours.py              SUPPORT_WORK_HOURS 解析与工作时间内判断
    scrub.py                   联系方式整段替换
    events.py                  事件总线协议与进程内桩
    schemas.py                 请求模型
migrations/versions/0001_support.py
tests/                         验收与边界测试
```

## 快速开始

```bash
createdb clawhunt_support

python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

export DATABASE_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5432/clawhunt_support"
export SUPPORT_WORK_HOURS="Mon-Fri 09:00-18:00"
export SUPPORT_TIMEZONE="Asia/Shanghai"

alembic upgrade head
uvicorn app.main:app --host 127.0.0.1 --port 8015

# 跑测试（conftest 会按 TEST_DATABASE_URL 自动建库并迁移）
export TEST_DATABASE_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:5432/clawhunt_support_test"
pytest -q tests/
```

### 环境变量

| 变量 | 必填 | 说明 |
|---|---|---|
| `DATABASE_URL` | 是 | PostgreSQL 连接串 |
| `SUPPORT_WORK_HOURS` | 否 | 默认 `Mon-Fri 09:00-18:00`；支持多段，逗号分隔 |
| `SUPPORT_TIMEZONE` | 否 | 默认 `Asia/Shanghai` |
| `SUPPORT_MAX_OPEN_HANDOFFS` | 否 | 默认 3 |
| `DEFAULT_ORG_ID` / `DEFAULT_SITE_ID` | 否 | 业务表统一字段的默认值 |

`SUPPORT_WORK_HOURS` 语法：`Mon-Fri 09:00-18:00`、`Mon-Fri 09:00-12:00,Mon-Fri 13:30-18:00`、`Sat 10:00-12:00`。**结束时间不含**：18:00 整点已属非工作时间。配置非法（星期拼写、时间格式、结束早于开始）时服务启动即报错，不静默降级。

## 接口

会员身份通过请求头 `X-Member-Id`（UUID）传入；缺失返回 401 `MEMBER_REQUIRED`。

### 1. `POST /api/mini/support/handoffs`

```json
{
  "source": "faq",                 // faq | butler | manual
  "source_ref": "faq:uuid",        // 可选，来源对象
  "category": "报名",              // 可选
  "content": "报名页面打不开",      // 1–500 字
  "image_keys": ["k1", "k2"]        // 可选，≤3 个
}
```

返回 201：

```json
{
  "id": "...",
  "status": "queued",
  "in_work_hours": true,
  "estimate_text": "预计 30 分钟内回复",
  "created_at": "..."
}
```

同一会员未关闭（`status != closed` 且未软删）的请求最多 3 个，第 4 个返回 409 `TOO_MANY_OPEN_HANDOFFS`。创建成功后发出 `support.handoff_created`。

### 2. `GET /api/mini/support/handoffs?status=`

本人请求列表，按创建时间倒序；`status` 可选 `queued / in_progress / replied / closed`，非法枚举返回 422 `INVALID_STATUS`。

### 3. `GET /api/mini/support/handoffs/{id}`

详情与消息记录（时间正序）。非本人一律 404 `HANDOFF_NOT_FOUND`（不用 403，避免暴露存在性）；软删记录对本人同样 404。员工消息只返回「管家团队」或员工昵称，不返回员工手机号、邮箱、微信号。

### 4. `POST /api/mini/support/handoffs/{id}/messages`

会员追加消息，`content` 1–500 字。`closed` 状态下返回 409 `HANDOFF_CLOSED`；追加后若原状态为 `replied`，状态回到 `in_progress`，`first_reply_at` 保留不清空。

## 领域函数：`add_staff_reply()`

工作台侧调用（不在会员端路由暴露）：

```python
from app.mini.support.service import add_staff_reply

add_staff_reply(
    session,
    event_bus,
    handoff_id=handoff_id,
    staff_id=staff_id,
    content="请联系 13800000000",   # 写入前清洗
    staff_display_name="小林",       # 可选，缺省「管家团队」
)
```

行为：清洗联系方式 → 写 `staff` 消息 → 首次回复写 `first_reply_at` → 状态置 `replied` → 发 `support.replied`。`closed` 请求返回 409。

## 事件契约

| 事件 | 触发 | payload |
|---|---|---|
| `support.handoff_created` | 会员创建请求 | `handoff_id`、`member_id`、`source`、`category` |
| `support.replied` | 员工首次/再次回复 | `handoff_id`、`member_id`、`staff_id` |

当前实现为进程内总线（`InProcessEventBus`），便于测试断言与联调。接入工作台消息总线时替换 `app.state.event_bus` 即可，服务层只依赖 `publish(name, payload)` 协议。

## 数据模型

两张业务表均含统一字段 `id(UUID)`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`。

**support_handoffs**：`member_id`、`source(faq/butler/manual)`、`source_ref`、`category`、`content(≤500)`、`image_keys(JSONB，≤3)`、`status(queued/in_progress/replied/closed)`、`assigned_to`、`first_reply_at`、`closed_at`。

**support_handoff_messages**：`handoff_id`、`sender_type(member/staff)`、`content(≤500)`、`sender_display_name`。最后一个字段是对工单字段清单的补充：工单要求「员工只显示管家团队或员工昵称」，昵称必须有落库位置，否则每次回复都要回查员工档案；该字段可空，不影响两张表的主体结构。

**alert_logs** 为运维审计表（非业务表）：只记录事件类型与命中类型（phone/email/wechat），不记录号码或原文。

### 数量上限与并发

「最多 3 个未关闭请求」在事务内判断。会员主数据属于 IAM 模块、不在本单范围内，因此没有对会员行 `SELECT ... FOR UPDATE`，而是用 `pg_advisory_xact_lock(hashtext('support:<member_id>'))` 按会员串行化：并发提交第 3、4 个时只有一个成功，另一个稳定得到 409。README 与测试均覆盖该口径；若后续 IAM 提供会员表并允许加锁，可替换为行锁，接口行为不变。

## 联系方式清洗规则

1. 匹配 11 位手机号（含 `+86` 前缀、空格/横线/点分隔与全角数字）、邮箱、`微信号?/wx/wxid/wechat` 前缀。
2. 命中的联系方式**片段整体**替换为 `[联系方式已隐藏]`，不做部分掩码（不会出现 `138****0000`），其余文字保留。
3. 替换后再扫描一次：若仍有联系方式匹配或 11 位以上连续数字，遮蔽残留片段；若仍不收敛则整段替换，确保不泄露。
4. 写入前清洗（库中不留原文），读取时再清洗一次（防御历史脏数据）；员工昵称 `sender_display_name` 同样清洗；命中写 `alert_logs`。

## 验证记录（2026-12-04，本机 PostgreSQL 16.14）

| 命令 | 结果 |
|---|---|
| `alembic upgrade head && pytest -q tests/` | `24 passed`，退出码 0 |
| `pytest -q tests/test_handoff_limit.py -s` | `1 passed`；`created=1 rejected=1 code=TOO_MANY_OPEN_HANDOFFS` |
| `pytest -q tests/test_work_hours.py -s` | `2 passed`；`wed_1000=True sat_1000=False` |
| `pytest -q tests/test_access.py -s` | `1 passed`；closed 追加 409 `HANDOFF_CLOSED`、他人读取 404 |
| `pytest -q tests/test_scrub.py -s` | `1 passed`；`digits_leaked=0 masked=True alert_rows=1` |
| `pytest -q tests/test_boundaries.py -k concurrent` | `1 passed`；并发两个创建请求只有一个成功 |
| `alembic check` | `No new upgrade operations detected.` |

测试使用真实 PostgreSQL 与真实 Alembic 迁移；时间冻结通过替换 `app.clock.now_utc` 实现，覆盖工作时间内/外与 18:00 边界。

## 范围边界

不包含：工作台接单界面、订阅消息实际发送、客服排班、附件上传通道（`image_keys` 只存键，不实现上传）。配置与密钥只从环境变量读取，未引入向境外发送数据的第三方 SDK。
