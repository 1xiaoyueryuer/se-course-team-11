"""集成测试夹具：真实 PostgreSQL 与七个真实 uvicorn 进程。

测试不复用任何固定端口或既有数据库：
- 在 ``se_course_it_test``（以 ``_test`` 结尾）中建六个 schema 与六个测试账号，
  账号名带 ``se_it_`` 前缀，避免影响本地开发库与生产账号；
- 每个服务用自己的账号执行自己的 Alembic 迁移；
- 六个业务服务与网关各占一个动态空闲端口，网关的上游地址指向这些端口。

若本机没有可达的 PostgreSQL，测试整体跳过并在原因中说明，不伪造通过。
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import sqlalchemy as sa

REPO_ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = REPO_ROOT / "work" / "it-logs"

ADMIN_URL = os.environ.get(
    "IT_POSTGRES_ADMIN_URL", "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/postgres"
)
TEST_DB_NAME = "se_course_it_test"
ROLE_PREFIX = "se_it_"
ROLE_PASSWORD = "it_dev_password"
JWT_SECRET = "integration-test-jwt-secret-at-least-32-chars"
INTERNAL_TOKEN = "integration-test-internal-token"
# 集成测试用的模拟账号口令：只在测试进程内使用，不写入仓库配置样例之外的地方。
SEED_ADMIN_USERNAME = "admin"
SEED_ADMIN_PASSWORD = "it-admin-password-123"
SEED_DEMO_PASSWORD = "it-demo-password-123"

# (域名, 包名, 数据库环境变量, 迁移配置)
SERVICES: tuple[tuple[str, str, str, str], ...] = (
    (
        "identity",
        "identity_service",
        "IDENTITY_DATABASE_URL",
        "backend/services/identity-service/alembic.ini",
    ),
    (
        "directory",
        "directory_service",
        "DIRECTORY_DATABASE_URL",
        "backend/services/directory-service/alembic.ini",
    ),
    (
        "consultation",
        "consultation_service",
        "CONSULTATION_DATABASE_URL",
        "backend/services/consultation-service/alembic.ini",
    ),
    (
        "notification",
        "notification_service",
        "NOTIFICATION_DATABASE_URL",
        "backend/services/notification-service/alembic.ini",
    ),
    (
        "analytics",
        "analytics_service",
        "ANALYTICS_DATABASE_URL",
        "backend/services/analytics-service/alembic.ini",
    ),
    ("ai", "ai_service", "AI_DATABASE_URL", "backend/services/ai-service/alembic.ini"),
)

DOMAINS = tuple(name for name, _, _, _ in SERVICES)


def ensure_topic_unit(
    platform: "Platform", admin_token: str, *, topic_id: int, unit_id: int
) -> None:
    """测试夹具：确保主题与单位存在启用中的受理关联（幂等，已启用时接受 409）。"""

    import httpx

    response = httpx.put(
        f"{platform.gateway_url}/api/v1/topic-units",
        headers={
            "Authorization": f"Bearer {admin_token}",
            "Content-Type": "application/json",
        },
        json={
            "topic_id": topic_id,
            "unit_id": unit_id,
            "is_active": True,
            "reason": "集成测试启用主题—单位受理关联",
        },
        timeout=15,
    )
    assert response.status_code in (200, 409), response.text


@dataclass
class Platform:
    """测试期间可用的平台入口与凭据。"""

    service_urls: dict[str, str]
    gateway_url: str
    dead_gateway_url: str
    role_urls: dict[str, str] = field(default_factory=dict)
    processes: list[subprocess.Popen] = field(default_factory=list)
    logs: dict[str, Path] = field(default_factory=dict)
    seed_admin: str = SEED_ADMIN_USERNAME
    seed_admin_password: str = SEED_ADMIN_PASSWORD
    seed_demo_password: str = SEED_DEMO_PASSWORD

    def url(self, domain: str) -> str:
        return self.service_urls[domain]

    def role_url(self, domain: str) -> str:
        return self.role_urls[domain]

    def log_tail(self, label: str, lines: int = 25) -> str:
        path = self.logs.get(label)
        if path is None or not path.exists():
            return f"（没有 {label} 的日志）"
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(content[-lines:])


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


ADMIN_BASE = sa.engine.make_url(ADMIN_URL)


def database_url(database: str, *, domain: str | None = None) -> str:
    """按管理连接的主机与端口拼出目标库连接串；给出域名时换成该服务的测试账号。

    注意 ``str(URL)`` 会把口令渲染成 ``***``，必须用 ``render_as_string(hide_password=False)``。
    """

    if domain is None:
        url = ADMIN_BASE.set(database=database)
    else:
        url = ADMIN_BASE.set(
            database=database, username=f"{ROLE_PREFIX}{domain}", password=ROLE_PASSWORD
        )
    return url.render_as_string(hide_password=False)


def _admin_engine(database: str) -> sa.Engine:
    return sa.create_engine(database_url(database), isolation_level="AUTOCOMMIT")


def _prepare_database() -> None:
    admin = _admin_engine("postgres")
    with admin.connect() as connection:
        connection.execute(sa.text(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}" WITH (FORCE)'))
        connection.execute(sa.text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    admin.dispose()

    engine = _admin_engine(TEST_DB_NAME)
    with engine.connect() as connection:
        connection.execute(sa.text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
        for domain in DOMAINS:
            role = f"{ROLE_PREFIX}{domain}"
            exists = connection.execute(
                sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}
            ).scalar()
            if not exists:
                connection.execute(sa.text(f'CREATE ROLE "{role}" LOGIN'))
            connection.execute(sa.text(f'ALTER ROLE "{role}" WITH PASSWORD \'{ROLE_PASSWORD}\''))
            connection.execute(sa.text(f'CREATE SCHEMA IF NOT EXISTS "{domain}" AUTHORIZATION "{role}"'))
            connection.execute(sa.text(f'ALTER SCHEMA "{domain}" OWNER TO "{role}"'))
            connection.execute(sa.text(f'REVOKE ALL ON SCHEMA "{domain}" FROM PUBLIC'))
            connection.execute(sa.text(f'GRANT ALL ON SCHEMA "{domain}" TO "{role}"'))
            connection.execute(
                sa.text(f'ALTER ROLE "{role}" IN DATABASE "{TEST_DB_NAME}" SET search_path = {domain}')
            )
            connection.execute(sa.text(f'REVOKE ALL ON SCHEMA public FROM "{role}"'))
    engine.dispose()


def _run_migrations(env: dict[str, str]) -> None:
    for domain, _, db_env, ini in SERVICES:
        command = [sys.executable, "-m", "alembic", "-c", ini, "upgrade", "head"]
        result = subprocess.run(
            command,
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise AssertionError(
                f"{domain} 迁移失败（退出码 {result.returncode}）：\n"
                f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
            )
        if db_env not in env:
            raise AssertionError(f"缺少 {db_env} 环境变量")


def _run_seed(env: dict[str, str], module: str) -> str:
    """用真实种子脚本预置模拟数据（没有管理员或目录数据，整轮测试就无从验证）。"""

    result = subprocess.run(
        [sys.executable, "-m", module],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise AssertionError(
            f"{module} 种子失败（退出码 {result.returncode}）：\n"
            f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
        )
    return result.stdout


def _seed_all(env: dict[str, str]) -> None:
    # 身份种子要把预置经办人员绑定到目录单位，所以先种子化目录。
    _run_seed(env, "directory_service.seed")
    _run_seed(
        {
            **env,
            "SEED_ADMIN_PASSWORD": SEED_ADMIN_PASSWORD,
            "SEED_DEMO_PASSWORD": SEED_DEMO_PASSWORD,
        },
        "identity_service.seed",
    )


def _start_process(command: list[str], env: dict[str, str], log_path: Path) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(command, cwd=REPO_ROOT, env=env, stdout=handle, stderr=subprocess.STDOUT)
    process._dsh_log_handle = handle  # type: ignore[attr-defined]
    return process


def _wait_http(url: str, *, timeout: float, process: subprocess.Popen, label: str, logs: dict) -> None:
    deadline = time.time() + timeout
    last_error = ""
    while time.time() < deadline:
        if process.poll() is not None:
            raise AssertionError(f"{label} 进程提前退出（退出码 {process.returncode}）")
        try:
            # 网关 /healthz 会逐个探测六个上游；Windows 上首次建连较慢，2 秒会导致测试误报。
            with urllib.request.urlopen(url, timeout=6) as response:
                if response.status == 200:
                    return
                last_error = f"HTTP {response.status}"
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}"
        except Exception as exc:  # noqa: BLE001 - 启动等待期间任何异常都表示尚未就绪
            last_error = type(exc).__name__
        time.sleep(0.3)
    path = logs.get(label)
    tail = path.read_text(encoding="utf-8", errors="replace")[-2000:] if path and path.exists() else ""
    raise AssertionError(f"{label} 未在 {timeout} 秒内就绪（最后错误：{last_error}）\n日志尾部：\n{tail}")


@pytest.fixture(scope="session")
def platform() -> Platform:
    try:
        probe = _admin_engine("postgres")
        with probe.connect() as connection:
            connection.execute(sa.text("SELECT 1"))
        probe.dispose()
    except Exception as exc:  # noqa: BLE001 - 环境缺失时跳过，并在原因中写清
        pytest.skip(f"本机 PostgreSQL 不可达（{ADMIN_URL}）：{exc.__class__.__name__} {exc}")

    _prepare_database()

    role_urls = {domain: database_url(TEST_DB_NAME, domain=domain) for domain in DOMAINS}
    base_env = {
        **os.environ,
        "JWT_SECRET": JWT_SECRET,
        "INTERNAL_TOKEN": INTERNAL_TOKEN,
        "LOG_LEVEL": "WARNING",
        "PYTHONUNBUFFERED": "1",
        # 集成测试冻结信号：由 POST /internal/workers/run 显式驱动 worker，避免后台线程竞态。
        "NOTIFICATION_WORKER_ENABLED": "false",
        # 让重试用例在两个周期内到达上限，生产默认值仍为 5 次／30 秒起。
        "NOTIFICATION_WORKER_MAX_ATTEMPTS": "2",
        "NOTIFICATION_WORKER_BASE_BACKOFF_SECONDS": "5",
        # 集成测试会从同一回环地址发出大量请求与登录；治理阈值另有单测与容器实时验证。
        "GATEWAY_RATE_LIMIT_PER_MINUTE": "100000",
        "GATEWAY_LOGIN_RATE_LIMIT_PER_MINUTE": "100000",
        "MONITOR_INTERVAL_SECONDS": "0",
        # 登录锁定集成用例使用较短锁定时间；生产默认仍为 15 分钟。
        "IDENTITY_LOGIN_LOCK_SECONDS": "2",
    }
    migration_env = {**base_env, **{db_env: role_urls[domain] for domain, _, db_env, _ in SERVICES}}
    _run_migrations(migration_env)
    _seed_all(migration_env)

    service_ports = {domain: free_port() for domain in DOMAINS}
    gateway_port = free_port()
    dead_gateway_port = free_port()
    logs: dict[str, Path] = {}
    processes: list[subprocess.Popen] = []

    for domain, package, db_env, _ in SERVICES:
        port = service_ports[domain]
        log_path = LOG_DIR / f"{domain}.log"
        logs[domain] = log_path
        env = {
            **base_env,
            db_env: role_urls[domain],
        }
        if domain in ("directory", "consultation", "analytics"):
            # 管理员操作复核账号启用状态。
            env["IDENTITY_BASE_URL"] = f"http://127.0.0.1:{service_ports['identity']}"
        if domain == "analytics":
            env["CONSULTATION_BASE_URL"] = f"http://127.0.0.1:{service_ports['consultation']}"
        if domain == "consultation":
            # 咨询校验主题／单位事实、学生电话快照与工作日历，都走目标服务的内部接口。
            env["DIRECTORY_BASE_URL"] = f"http://127.0.0.1:{service_ports['directory']}"
            env["CONSULTATION_UPLOAD_DIR"] = str(LOG_DIR / "consultation-uploads")
        if domain == "ai":
            # 简易问答通过内部接口读取咨询服务的已办结公开投影。
            env["CONSULTATION_BASE_URL"] = f"http://127.0.0.1:{service_ports['consultation']}"
        if domain == "notification":
            # worker 通过内部接口读取 due／outbox 并取管理员收件人，不能回落到固定端口。
            env["IDENTITY_BASE_URL"] = f"http://127.0.0.1:{service_ports['identity']}"
            env["CONSULTATION_BASE_URL"] = f"http://127.0.0.1:{service_ports['consultation']}"
            # 公开版本变更事件经 worker 同步到 ai-service 检索索引（QN-04）。
            env["AI_BASE_URL"] = f"http://127.0.0.1:{service_ports['ai']}"
        process = _start_process(
            [
                sys.executable,
                "-m",
                "uvicorn",
                f"{package}.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            env,
            log_path,
        )
        processes.append(process)

    service_urls = {domain: f"http://127.0.0.1:{service_ports[domain]}" for domain in DOMAINS}
    for domain, _, _, _ in SERVICES:
        _wait_http(
            f"{service_urls[domain]}/healthz",
            timeout=40,
            process=processes[DOMAINS.index(domain)],
            label=domain,
            logs=logs,
        )

    gateway_env = {
        **base_env,
        **{f"{domain.upper()}_BASE_URL": service_urls[domain] for domain in DOMAINS},
        "HEALTH_TIMEOUT_SECONDS": "2",
    }
    logs["gateway"] = LOG_DIR / "gateway.log"
    gateway_process = _start_process(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "gateway.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(gateway_port),
            "--log-level",
            "warning",
        ],
        gateway_env,
        logs["gateway"],
    )
    processes.append(gateway_process)
    gateway_url = f"http://127.0.0.1:{gateway_port}"
    _wait_http(f"{gateway_url}/healthz", timeout=40, process=gateway_process, label="gateway", logs=logs)

    # 上游故意不可达的第二个网关：用于验证“不谎报健康、不用空数据冒充成功”。
    dead_env = {**gateway_env, "AI_BASE_URL": f"http://127.0.0.1:{free_port()}"}
    logs["dead-gateway"] = LOG_DIR / "dead-gateway.log"
    dead_process = _start_process(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "gateway.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(dead_gateway_port),
            "--log-level",
            "warning",
        ],
        dead_env,
        logs["dead-gateway"],
    )
    processes.append(dead_process)
    dead_gateway_url = f"http://127.0.0.1:{dead_gateway_port}"
    # 该网关 /healthz 预期为 503，因此只等待端口可连接。
    deadline = time.time() + 40
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"{dead_gateway_url}/healthz", timeout=2)
            break
        except urllib.error.HTTPError:
            break
        except Exception:  # noqa: BLE001
            time.sleep(0.3)

    platform = Platform(
        service_urls=service_urls,
        gateway_url=gateway_url,
        dead_gateway_url=dead_gateway_url,
        role_urls=role_urls,
        processes=processes,
        logs=logs,
    )
    try:
        yield platform
    finally:
        for process in processes:
            if process.poll() is None:
                process.terminate()
        for process in processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
            handle = getattr(process, "_dsh_log_handle", None)
            if handle is not None:
                handle.close()
