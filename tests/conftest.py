"""Cross-service integration fixtures: real uvicorn processes behind a real gateway.

The three services run against three separate PostgreSQL databases created for
this test session. Fictional fixture data only; the Git-ignored corpus under
data/private is never required here.
"""

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

REPO_ROOT = Path(__file__).resolve().parents[1]
SERVICES_DIR = REPO_ROOT / "services"
if str(SERVICES_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICES_DIR))

POSTGRES_ADMIN_URL = os.environ.get(
    "IT_POSTGRES_ADMIN_URL",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/postgres",
)
IDENTITY_DB = "se_course_identity_integration_test"
CONSULTATION_DB = "se_course_consultation_integration_test"
KNOWLEDGE_DB = "se_course_knowledge_integration_test"
JWT_SECRET = "integration-test-secret-longer-than-thirty-two-characters"
INTERNAL_TOKEN = "integration-test-internal-token"


def _database_url(name: str) -> str:
    return make_url(POSTGRES_ADMIN_URL).set(database=name).render_as_string(hide_password=False)


IDENTITY_URL = _database_url(IDENTITY_DB)
CONSULTATION_URL = _database_url(CONSULTATION_DB)
KNOWLEDGE_URL = _database_url(KNOWLEDGE_DB)


def _admin_engine():
    return create_engine(
        make_url(POSTGRES_ADMIN_URL).set(database="postgres"), isolation_level="AUTOCOMMIT"
    )


def _recreate_databases() -> None:
    admin = _admin_engine()
    try:
        with admin.connect() as connection:
            for name in (IDENTITY_DB, CONSULTATION_DB, KNOWLEDGE_DB):
                if not name.endswith("_test"):
                    raise RuntimeError("集成测试数据库名必须以 _test 结尾")
                connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
                connection.execute(text(f'CREATE DATABASE "{name}"'))
    finally:
        admin.dispose()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _base_env() -> dict[str, str]:
    env = dict(os.environ)
    env.update(
        {
            "JWT_SECRET": JWT_SECRET,
            "JWT_TTL_MINUTES": "720",
            "BCRYPT_ROUNDS": "4",
            "INTERNAL_TOKEN": INTERNAL_TOKEN,
            "PYTHONIOENCODING": "utf-8",
        }
    )
    return env


def _run(command: list[str], env: dict[str, str], log_path: Path) -> None:
    with log_path.open("w", encoding="utf-8") as log:
        completed = subprocess.run(
            command,
            cwd=SERVICES_DIR,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            timeout=120,
        )
    if completed.returncode != 0:
        raise RuntimeError(
            f"命令失败 {command}，日志：\n{log_path.read_text(encoding='utf-8', errors='replace')}"
        )


def _wait_ready(name: str, url: str, log_path: Path, timeout: float = 40.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/healthz", timeout=2) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            time.sleep(0.25)
    logs = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    raise RuntimeError(f"{name} 未在 {timeout} 秒内就绪：{url}\n{logs}")


class ServiceProcess:
    def __init__(self, name: str, url: str, port: int, process: subprocess.Popen, log_path: Path):
        self.name = name
        self.url = url
        self.port = port
        self.process = process
        self.log_path = log_path

    def stop(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=10)

    def logs(self) -> str:
        return self.log_path.read_text(encoding="utf-8", errors="replace")


def _start_service(
    name: str,
    module: str,
    env: dict[str, str],
    log_dir: Path,
    *,
    timeout: float = 40.0,
) -> ServiceProcess:
    port = _free_port()
    url = f"http://127.0.0.1:{port}"
    log_path = log_dir / f"{name}.log"
    log_file = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            module,
            "--app-dir",
            str(SERVICES_DIR),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=SERVICES_DIR,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    service = ServiceProcess(name, url, port, process, log_path)
    try:
        _wait_ready(name, url, log_path, timeout=timeout)
    except Exception:
        service.stop()
        raise
    return service


@pytest.fixture(scope="session")
def services(tmp_path_factory) -> Generator[dict, None, None]:
    """Create test databases, migrate, seed, and run the four services."""
    log_dir = tmp_path_factory.mktemp("service-logs")
    upload_root = tmp_path_factory.mktemp("uploads")

    _recreate_databases()

    for service, ini, env_key, url in (
        ("identity", SERVICES_DIR / "identity" / "alembic.ini", "IDENTITY_DATABASE_URL", IDENTITY_URL),
        (
            "consultation",
            SERVICES_DIR / "consultation" / "alembic.ini",
            "CONSULTATION_DATABASE_URL",
            CONSULTATION_URL,
        ),
        ("knowledge", SERVICES_DIR / "knowledge" / "alembic.ini", "KNOWLEDGE_DATABASE_URL", KNOWLEDGE_URL),
    ):
        env = _base_env()
        env[env_key] = url
        _run(
            [sys.executable, "-m", "alembic", "-c", str(ini), "upgrade", "head"],
            env,
            log_dir / f"{service}-migrate.log",
        )

    seed_env = _base_env()
    seed_env.update(
        {
            "IDENTITY_DATABASE_URL": IDENTITY_URL,
            "SEED_STAFF_PASSWORD": "StaffPass123",
        }
    )
    _run(
        [sys.executable, "-m", "identity_service.seed"],
        seed_env,
        log_dir / "identity-seed.log",
    )

    identity_env = _base_env()
    identity_env["IDENTITY_DATABASE_URL"] = IDENTITY_URL

    consultation_env = _base_env()
    consultation_env.update(
        {
            "CONSULTATION_DATABASE_URL": CONSULTATION_URL,
            "UPLOAD_DIR": str(upload_root),
        }
    )
    knowledge_env = _base_env()
    knowledge_env.update(
        {
            "KNOWLEDGE_DATABASE_URL": KNOWLEDGE_URL,
            "UPLOAD_DIR": str(upload_root / "knowledge"),
        }
    )

    started: list[ServiceProcess] = []
    try:
        identity = _start_service("identity", "identity_service.main:app", identity_env, log_dir)
        started.append(identity)
        consultation_env["IDENTITY_BASE_URL"] = identity.url
        knowledge_env["IDENTITY_BASE_URL"] = identity.url

        consultation = _start_service(
            "consultation", "consultation_service.main:app", consultation_env, log_dir
        )
        started.append(consultation)
        knowledge = _start_service("knowledge", "knowledge_service.main:app", knowledge_env, log_dir)
        started.append(knowledge)

        gateway_env = _base_env()
        gateway_env.update(
            {
                "IDENTITY_BASE_URL": identity.url,
                "CONSULTATION_BASE_URL": consultation.url,
                "KNOWLEDGE_BASE_URL": knowledge.url,
                "UPSTREAM_TIMEOUT_SECONDS": "10",
                "MAX_REQUEST_MB": "5",
                "CORS_ORIGINS": "http://localhost:5173,http://127.0.0.1:5173",
            }
        )
        gateway = _start_service("gateway", "gateway_service.main:app", gateway_env, log_dir)
        started.append(gateway)

        yield {
            "identity": identity,
            "consultation": consultation,
            "knowledge": knowledge,
            "gateway": gateway,
            "upload_root": upload_root,
            "log_dir": log_dir,
            "env": {
                "consultation": consultation_env,
                "knowledge": knowledge_env,
            },
        }
    finally:
        for service in reversed(started):
            service.stop()


@pytest.fixture(scope="session")
def gateway_url(services) -> str:
    return services["gateway"].url


def _all_tables(url: str) -> list[str]:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return [
                name
                for name in connection.execute(
                    text(
                        "SELECT tablename FROM pg_tables "
                        "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                    )
                ).scalars()
            ]
    finally:
        engine.dispose()


@pytest.fixture(autouse=True)
def _clean_databases(services) -> Generator[None, None, None]:
    """Every integration test starts from empty service tables (identity units/users are re-seeded)."""
    yield
    for url in (IDENTITY_URL, CONSULTATION_URL, KNOWLEDGE_URL):
        tables = _all_tables(url)
        if not tables:
            continue
        engine = create_engine(url)
        try:
            with engine.begin() as connection:
                quoted = ", ".join(f'"{name}"' for name in tables)
                connection.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
        finally:
            engine.dispose()
    env = _base_env()
    env.update({"IDENTITY_DATABASE_URL": IDENTITY_URL, "SEED_STAFF_PASSWORD": "StaffPass123"})
    _run(
        [sys.executable, "-m", "identity_service.seed"],
        env,
        services["log_dir"] / "identity-reseed.log",
    )


class Api:
    """Small HTTP helper using only the standard library (no extra test dependency)."""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def request(
        self,
        method: str,
        path: str,
        *,
        json: dict | None = None,
        headers: dict | None = None,
        data: bytes | None = None,
    ):
        import json as json_module

        request_headers = dict(headers or {})
        body = data
        if json is not None:
            body = json_module.dumps(json, ensure_ascii=False).encode("utf-8")
            request_headers.setdefault("Content-Type", "application/json")
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=body,
            headers=request_headers,
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = response.read()
                return response.status, _decode(raw, response.headers.get("content-type")), response.headers
        except urllib.error.HTTPError as error:
            raw = error.read()
            return error.code, _decode(raw, error.headers.get("content-type")), error.headers

    def get(self, path: str, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path: str, **kwargs):
        return self.request("POST", path, **kwargs)

    def post_multipart(self, path: str, fields: dict, files: list[tuple[str, tuple[str, bytes, str]]], headers: dict | None = None):
        boundary = "----dsh-integration-boundary"
        chunks: list[bytes] = []
        for name, value in fields.items():
            chunks.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n".encode()
                + str(value).encode("utf-8")
                + b"\r\n"
            )
        for field, (filename, content, content_type) in files:
            chunks.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\nContent-Type: {content_type}\r\n\r\n".encode()
                + content
                + b"\r\n"
            )
        chunks.append(f"--{boundary}--\r\n".encode())
        request_headers = dict(headers or {})
        request_headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        return self.request(
            "POST", path, data=b"".join(chunks), headers=request_headers
        )


def _decode(raw: bytes, content_type: str | None):
    if content_type and content_type.startswith("application/json"):
        import json as json_module

        return json_module.loads(raw.decode("utf-8"))
    return raw


@pytest.fixture
def api(gateway_url) -> Api:
    return Api(gateway_url)


@pytest.fixture
def direct(services) -> dict[str, Api]:
    return {
        "identity": Api(services["identity"].url),
        "consultation": Api(services["consultation"].url),
        "knowledge": Api(services["knowledge"].url),
    }


@pytest.fixture
def internal_token() -> str:
    return INTERNAL_TOKEN


@pytest.fixture
def database_urls() -> dict[str, str]:
    return {
        "identity": IDENTITY_URL,
        "consultation": CONSULTATION_URL,
        "knowledge": KNOWLEDGE_URL,
    }


@pytest.fixture
def database_tables():
    def tables(url: str) -> set[str]:
        return set(_all_tables(url))

    return tables


@pytest.fixture
def consultation_with_dead_identity(services) -> Generator[Api, None, None]:
    """A second consultation instance whose identity service is unreachable.

    Used to prove that the failure crosses service boundaries as a 503 envelope
    instead of a fake/empty success or a 500.
    """
    dead_port = _free_port()
    env = dict(services["env"]["consultation"])
    env["IDENTITY_BASE_URL"] = f"http://127.0.0.1:{dead_port}"
    service = _start_service(
        "consultation-dead-identity",
        "consultation_service.main:app",
        env,
        services["log_dir"],
    )
    try:
        yield Api(service.url)
    finally:
        service.stop()


def _register(
    api: Api,
    student_no: str = "20210001",
    phone: str = "13700000001",
    password: str = "Password123",
    display_name: str = "集成测试学生",
) -> dict:
    status, body, _ = api.post(
        "/api/v1/auth/register",
        json={
            "student_no": student_no,
            "phone": phone,
            "password": password,
            "display_name": display_name,
        },
    )
    assert status == 201, body
    return {
        "token": body["access_token"],
        "user": body["user"],
        "headers": {"Authorization": f"Bearer {body['access_token']}"},
    }


def _login(api: Api, username: str, password: str) -> dict:
    status, body, _ = api.post(
        "/api/v1/auth/login", json={"username": username, "password": password}
    )
    assert status == 200, body
    return {"Authorization": f"Bearer {body['access_token']}"}


@pytest.fixture
def register_student(api: Api):
    def create(**kwargs) -> dict:
        return _register(api, **kwargs)

    return create


@pytest.fixture
def login(api: Api):
    def create(username: str, password: str) -> dict:
        return _login(api, username, password)

    return create


@pytest.fixture
def staff_headers(api: Api) -> dict:
    """Staff session for 后勤管理服务中心 (hqglzx), seeded by identity_service.seed."""
    return _login(api, "hqglzx", "StaffPass123")


@pytest.fixture
def other_staff_headers(api: Api) -> dict:
    """Staff session for 体育学院 (tyxy)."""
    return _login(api, "tyxy", "StaffPass123")


PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
    b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05"
    b"\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture
def png_bytes() -> bytes:
    return PNG_BYTES


@pytest.fixture
def submit_ticket(api: Api):
    def create(
        headers: dict,
        unit_id: int,
        *,
        content: str = "这是一条通过网关提交的完整咨询问题正文。",
        contact_phone: str | None = None,
        images: list[tuple[str, tuple[str, bytes, str]]] | None = None,
        **extra: object,
    ):
        fields: dict[str, object] = {"unit_id": unit_id, "content": content}
        if contact_phone is not None:
            fields["contact_phone"] = contact_phone
        fields.update(extra)
        return api.post_multipart("/api/v1/tickets", fields, images or [], headers=headers)

    return create

