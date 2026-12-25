# PostgreSQL 并发验证记录

日期：2026-12-25
环境：Windows 11 专业版、Python 3.13.15、Django 5.2.18、psycopg 3.3.6、PostgreSQL 16.16 免安装版（Visual C++ build 1944, 64-bit）
目的：在真实 PostgreSQL 上执行 4 项并发测试，验证活动行锁、事务和唯一约束；SQLite 结果不作为并发证据。

## 环境准备

本机没有 Docker 和 PostgreSQL 服务。下载 EDB 官方免安装包 `postgresql-16.16-1-windows-x64-binaries.zip`，解压到临时目录后用 `initdb` 初始化独立数据目录（UTF-8、`trust` 本地认证），在 `127.0.0.1:55432` 启动，并创建带 `CREATEDB` 权限的角色和数据库。

```powershell
& "tmp\pg\pgsql\bin\initdb.exe" -D "tmp\pg\data" -U postgres -A trust -E UTF8 --locale=C
& "tmp\pg\pgsql\bin\pg_ctl.exe" -D "tmp\pg\data" -l "tmp\pg\postgres.log" -o "-p 55432 -c listen_addresses=127.0.0.1" -w start
& "tmp\pg\pgsql\bin\psql.exe" -h 127.0.0.1 -p 55432 -U postgres -d postgres -c "CREATE USER campusflow WITH PASSWORD 'local-demo-change-me' CREATEDB;"
& "tmp\pg\pgsql\bin\psql.exe" -h 127.0.0.1 -p 55432 -U postgres -d postgres -c "CREATE DATABASE campusflow OWNER campusflow;"
```

这里为了方便本地验证使用了演示密码；该数据目录只在临时区，不随交付包提交，密码不用于生产。

## 执行命令

```powershell
$env:PGDATABASE = 'campusflow'
$env:PGUSER = 'campusflow'
$env:PGPASSWORD = 'local-demo-change-me'
$env:PGHOST = '127.0.0.1'
$env:PGPORT = '55432'
cd campusflow
.\.venv\Scripts\python.exe manage.py migrate --noinput
.\.venv\Scripts\python.exe manage.py seed_demo
.\.venv\Scripts\python.exe manage.py test -v 2
```

## 结果

- 退出码：0
- 输出：`Found 44 test(s).` / `Ran 44 tests in 20.999s` / `OK`
- SQLite 下跳过的 4 项并发用例在 PostgreSQL 下全部执行通过：
  - `test_fifty_accounts_twenty_seats_five_rounds` ... ok（50 账号、20 名额、重复 5 轮；每轮占用 20，已确认 20，候补 30）
  - `test_ten_duplicate_requests_only_consume_one_seat` ... ok（同账号 10 次并发报名：占用 1、下一序号 2、仅 1 条报名）
  - `test_cancel_and_new_registration_cannot_overtake_queue` ... ok（容量 1，取消与新报名并发：队首候补晋级、新报名候补、占用 1）
  - `test_twenty_checkins_only_one_success` ... ok（同一凭证 20 次并发核验：仅 1 次成功、CheckIn 1 条）
- `migrate` 与 `seed_demo` 在 PostgreSQL 上也运行成功，演示数据新增 6 场活动。
- 原始完整输出、服务日志、环境版本和命令记录在交付包 `05_测试与演示证据/PostgreSQL验证/`（`postgres_test_output.txt`、`postgres_server.log`、`环境与命令.md`、`migrate.txt`）。
- 验证完成后已用 `pg_ctl stop -m fast` 停止临时数据库服务；数据目录仅用于本轮验证。

## 结论与边界

在 PostgreSQL 16.16 上，当前实现通过了 4 个并发场景的规则测试（以及其余 40 项测试）。这验证的是数量、顺序和唯一性，不是吞吐量、响应时间或生产高并发能力；没有做多活动并发、故障恢复、网络分区等测试。SQLite 下仍为 44 项中 40 通过、4 项按设计跳过。
