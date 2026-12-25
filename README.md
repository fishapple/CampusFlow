# CampusFlow 校园活动报名、候补与现场核验系统

[![Tests](https://github.com/fishapple/CampusFlow/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/fishapple/CampusFlow/actions/workflows/tests.yml)

软件工程课程项目实践。项目聚焦校园活动的限额报名、顺序候补、取消递补、随机凭证与现场核验，使用 Django 单体实现。演示账号、活动和报名都是合成数据。

GitHub 仓库：<https://github.com/fishapple/CampusFlow>

> 2026-12-25 验证：SQLite 下 44 项测试中 40 项通过、4 项 PostgreSQL 专用并发测试跳过；在 PostgreSQL 16.16 上 44 项全部通过（含 4 项并发用例）。原始输出见 `docs/PostgreSQL验证记录.md` 和交付包中的 `05_测试与演示证据/PostgreSQL验证/`。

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

演示数据的时间在首次初始化时生成。候补、报名活动按未来数日安排，开放麦核验窗口为初始化时刻前一小时至后八小时。过期后可通过组织者发布新活动；`seed_demo` 保留既有时间和状态，不会自动重置。

## 可演示内容

- 活动搜索与类别/状态筛选；组织者发布免费限额活动、授权核验员和取消活动。
- 学生报名、重复提交幂等处理、满额顺序候补、候补位置和取消后自动递补。
- 随机 UUID 入场凭证及本地生成的二维码；仅本人可查看，取消后失效。
- 获授权核验员预览资格、POST 确认入场、重复凭证拒绝、核验时段校验。
- 自有活动名单、状态统计、UTF-8 BOM CSV 导出与公式前缀处理。
- 同事务审计，申请序号快照，历史状态保留；响应式中文页面。

默认 SQLite 用于顺序功能演示；PostgreSQL 用于验证活动行锁和并发规则。并发测试验证的是数量、顺序和唯一性，吞吐量和延迟可作为后续性能验证的扩展项。

## GitHub 与版本管理

- 仓库地址：<https://github.com/fishapple/CampusFlow>，主分支为 `main`。
- 功能或文档改动在分支上完成，通过 Pull Request 合并到 `main`；GitHub Actions 在推送和 Pull Request 上运行 SQLite 与 PostgreSQL 两套测试。
- 提交信息使用 `feat:`、`fix:`、`docs:`、`ci:` 等前缀，便于按类型查看变更；重要交付节点通过 GitHub Release 标记。
- `.gitignore` 排除 `.venv/`、SQLite 数据库、缓存、日志和生成的静态文件；依赖版本固定在 `requirements.lock`，数据库迁移保存在 `events/migrations/`。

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

项目使用 PostgreSQL 验证活动行锁和四项并发场景。可以使用已有 PostgreSQL，或运行 `docker compose up -d db`：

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

测试账号需有创建测试数据库权限，或由数据库管理员预建并授予相应权限。四项并发测试只有在真实 PostgreSQL 环境才执行；覆盖 50 账号争抢 20 名额重复 5 轮、10 次重复报名、取消与新申请竞态，以及同一凭证 20 次并发核验。2026-12-25 已在本机 PostgreSQL 16.16（免安装版，临时数据目录，端口 55432）上执行并通过这 4 项测试；测试环境、命令、原始输出和结果说明见 `docs/PostgreSQL验证记录.md` 及交付包 `05_测试与演示证据/PostgreSQL验证/`。

切回 SQLite：在新终端启动且不设置上述变量，或 `Remove-Item Env:PGDATABASE` 后启动。两种数据库各自保存数据，不自动迁移 SQLite 数据。

## 工程结构

```text
config/                  Django 设置和入口
events/models.py         活动、授权、报名、核验和审计模型
events/services.py       事务、活动行锁、状态规则
events/forms.py          发布与凭证输入校验
events/views.py          页面、权限、CSV 和凭证入口
events/management/       幂等演示数据命令
events/migrations/       数据库迁移
events/tests/            业务、页面、演示数据与并发测试
templates/ static/       本地模板、CSS、SVG
docs/                    技术说明、开发与测试记录、PostgreSQL验证记录
```

## 后续扩展

本仓库聚焦课程原型的业务规则和并发验证。后续可继续补充真实用户访谈与试用、手机扫码和局域网联调、生产部署配置、性能测试，以及浏览器兼容性等质量检查。二维码使用当前访问主机的地址；本机演示为 `127.0.0.1`，手机访问时需改用局域网地址并验证登录回跳。

演示账号由 `seed_demo` 准备；成员管理、自助注册和通知推送可以在后续版本中扩展。完整凭证不会写入审计模型或导出名单；预览 GET URL 含凭证，开发服务器访问日志可能包含该 URL，因此演示数据库使用合成数据。

原规划采用 Django 事务与 PostgreSQL 行锁，其语义参考 [Django 事务文档](https://docs.djangoproject.com/en/5.2/topics/db/transactions/) 和 [select_for_update 文档](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update)。
