# CampusFlow 校园活动系统 · 开发原型 V0.1

依据已有《校园活动系统项目规划书》开展的首轮开发，供软件工程课程汇报和后续迭代。实现了真实数据库读写的本地业务原型；演示账号、活动和报名全部为合成数据。

> 2026-12-25 交付验证：SQLite 下 44 项测试中 40 项通过、4 项跳过；在 PostgreSQL 16.16 上 44 项全部通过（含 4 项并发用例），原始输出见 `docs/PostgreSQL验证记录.md`。本次没有新增业务功能，交付文档版本为 V1.0。

## 启动

Windows：双击项目根目录的 `启动演示.cmd`，或在本目录运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

打开 [本地系统](http://127.0.0.1:8000/)。保持启动窗口运行，`Ctrl+C` 停止。首次安装需 Python 3.12+ 和网络；当前机器已安装依赖。脚本自动迁移数据库、补齐演示数据，不删除已有报名，不重置已有密码。SQLite 演示服务器使用单线程，适合本机逐步操作。

| 身份 | 账号 | 密码 |
| --- | --- | --- |
| 组织者 | `organizer` | `CampusDemo2026!` |
| 核验员 | `checker` | `CampusDemo2026!` |
| 学生 | `student01` 至 `student08` | `CampusDemo2026!` |

演示数据的时间在首次初始化时生成。候补、报名活动按未来数日安排，开放麦核验窗口为初始化时刻前一小时至后八小时。过期后可通过组织者发布新活动；`seed_demo` 保留既有时间和状态，不会自动重置。没有注册、改密或真实学校登录页面。

## 可演示内容

- 活动搜索与类别/状态筛选；组织者发布免费限额活动、授权核验员和取消活动。
- 学生报名、重复提交幂等处理、满额顺序候补、候补位置和取消后自动递补。
- 随机 UUID 入场凭证及本地生成的二维码；仅本人可查看，取消后失效。
- 获授权核验员预览资格、POST 确认入场、重复凭证拒绝、核验时段校验。
- 自有活动名单、状态统计、UTF-8 BOM CSV 导出与公式前缀处理。
- 同事务审计，申请序号快照，历史状态保留；响应式中文页面。

默认 SQLite 只证明顺序功能可运行。目标数据库仍是 PostgreSQL；SQLite 不实现所依赖的活动行锁，不能用本地演示声称已经通过规划中的并发验收。

## 手动安装与检查

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.lock
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py seed_demo
.\.venv\Scripts\python manage.py test -v 2
.\.venv\Scripts\python manage.py check
.\.venv\Scripts\python manage.py runserver 127.0.0.1:8000 --noreload --nothreading
```

`requirements.lock` 是本次实测版本，`requirements.txt` 声明版本范围。测试创建独立测试数据库，不改动演示库。

## 切换 PostgreSQL

本次未安装数据库系统服务。如机器已安装 Docker，可选用 `docker compose up -d db`；否则连接已有 PostgreSQL。Docker 不是本地 SQLite 演示的依赖。

```powershell
$env:PGDATABASE = 'campusflow'
$env:PGUSER = 'campusflow'
$env:PGPASSWORD = 'local-demo-change-me'
$env:PGHOST = '127.0.0.1'
$env:PGPORT = '5432'
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py seed_demo
.\.venv\Scripts\python manage.py test -v 2
```

测试账号需有创建测试数据库权限，或由数据库管理员预建并授予相应权限。四项并发测试只有在真实 PostgreSQL 环境才执行；覆盖 50 账号争抢 20 名额重复 5 轮、10 次重复报名、取消与新申请竞态，以及同一凭证 20 次并发核验。2026-12-25 已在本机 PostgreSQL 16.16（免安装版，临时数据目录，端口 55432）上执行并通过这 4 项测试；测试环境、命令、原始输出和结果说明见 `docs/PostgreSQL验证记录.md` 及交付包 `05_测试与演示证据/PostgreSQL验证/`。这些结果只说明当前 4 个并发场景的规则正确性，不是吞吐量或生产性能验收。

切回 SQLite：在新终端启动且不设置上述变量，或 `Remove-Item Env:PGDATABASE` 后启动。两种数据库各自保存数据，不自动迁移 SQLite 数据。

## 工程结构

```text
config/                  Django 设置和入口
events/models.py         活动、授权、报名、核验和审计模型
events/services.py       事务、活动行锁、状态规则
events/forms.py          发布与凭证输入校验
events/views.py           页面、权限、CSV 和凭证入口
events/management/       幂等演示数据命令
events/migrations/       数据库迁移
events/tests/            业务、页面、演示数据与并发测试
templates/ static/       本地模板、CSS、SVG
docs/                    技术说明、开发与测试记录、PostgreSQL验证记录
```

## 当前边界

这是课程开发原型，使用 Django 开发服务器和本地演示配置；已完成 PostgreSQL 16.16 下的 4 项并发规则验证，但尚未开展真实用户试用、手机设备扫码、生产部署或性能验收。二维码内是当前访问主机的鉴权预览链接；默认 `127.0.0.1` 地址仅适用于本机，手机扫码联调尚未验证。人工输入 UUID 是可操作的备用入口，页面没有摄像头实时扫码功能。

密码、用户角色和初始账号由演示命令准备；暂未提供成员管理、自助注册、通知推送或活动编辑功能。完整凭证不会写入审计模型或导出名单；预览 GET URL 含凭证，当前开发服务器访问日志可能包含该 URL，因此只用合成数据。本地密钥和演示密码只用于该原型。

原规划采用 Django 事务与 PostgreSQL 行锁，其语义参考 [Django 事务文档](https://docs.djangoproject.com/en/5.2/topics/db/transactions/) 和 [select_for_update 文档](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update)。
