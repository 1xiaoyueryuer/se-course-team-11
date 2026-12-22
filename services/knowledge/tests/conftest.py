import os
import sys
import tempfile
from collections.abc import Generator
from itertools import count
from pathlib import Path
from types import SimpleNamespace

import pytest

SERVICES_DIR = Path(__file__).resolve().parents[2]
TESTS_DIR = Path(__file__).resolve().parent
for _path in (SERVICES_DIR, TESTS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

UPLOAD_ROOT = Path(tempfile.mkdtemp(prefix="knowledge-test-uploads-"))
TEST_DATABASE_URL = os.environ.setdefault(
    "KNOWLEDGE_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/se_course_knowledge_test",
)
os.environ["UPLOAD_DIR"] = str(UPLOAD_ROOT)
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-longer-than-thirty-two-characters")
os.environ.setdefault("INTERNAL_TOKEN", "test-internal-token-long-enough")
os.environ.setdefault("IDENTITY_BASE_URL", "http://127.0.0.1:9")
os.environ.setdefault("IDENTITY_TIMEOUT_SECONDS", "1")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from knowledge_service.api.deps import get_directory  # noqa: E402
from knowledge_service.config import get_settings  # noqa: E402
from knowledge_service.db import engine  # noqa: E402
from knowledge_service.main import app  # noqa: E402
from qa_dataset import (  # noqa: E402,F401  Re-exported for test modules.
    PNG_BYTES,
    make_record,
    sha256,
    write_dataset,
    write_png,
)
from se_course_common.errors import AppError, ErrorCode  # noqa: E402
from se_course_common.identity_client import UnitRef, UserRef  # noqa: E402
from se_course_common.security import create_access_token  # noqa: E402

ALEMBIC_INI = SERVICES_DIR / "knowledge" / "alembic.ini"


class FakeDirectory:
    def __init__(self) -> None:
        self._users: dict[int, UserRef] = {}
        self._ids = count(1)
        self.fail = False

    def _check(self) -> None:
        if self.fail:
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "账号服务暂不可用，请稍后重试")

    def user(self, user_id: int) -> UserRef | None:
        self._check()
        return self._users.get(user_id)

    def users(self, user_ids) -> dict[int, UserRef]:
        self._check()
        return {user_id: self._users[user_id] for user_id in user_ids if user_id in self._users}

    def unit(self, unit_id: int) -> UnitRef | None:
        self._check()
        return None

    def units(self, unit_ids) -> dict[int, UnitRef]:
        self._check()
        return {}

    def add_user(self, role: str = "student", is_active: bool = True) -> UserRef:
        user_id = next(self._ids)
        user = UserRef(
            id=user_id,
            username=f"2025000{user_id}",
            display_name="测试账号",
            role=role,
            unit_id=1 if role == "staff" else None,
            is_active=is_active,
            phone="13800000000",
        )
        self._users[user.id] = user
        return user


def auth_headers(user: UserRef) -> dict:
    token = create_access_token(
        user_id=user.id,
        role=user.role,
        unit_id=user.unit_id,
        secret=get_settings().jwt_secret,
        ttl_minutes=60,
    )
    return {"Authorization": f"Bearer {token}"}


def ensure_test_database(url_string: str) -> None:
    url = make_url(url_string)
    if not (url.database or "").endswith("_test"):
        raise RuntimeError("测试数据库名必须以 _test 结尾，避免误操作开发库")
    admin_engine = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin_engine.connect() as connection:
            exists = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": url.database},
            ).scalar()
            if not exists:
                connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        admin_engine.dispose()


@pytest.fixture(scope="session", autouse=True)
def _prepare_database() -> Generator[None, None, None]:
    ensure_test_database(TEST_DATABASE_URL)
    command.upgrade(Config(str(ALEMBIC_INI)), "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_state() -> None:
    with engine.begin() as connection:
        tables = (
            connection.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                )
            )
            .scalars()
            .all()
        )
        if tables:
            quoted = ", ".join(f'"{name}"' for name in tables)
            connection.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
    for path in UPLOAD_ROOT.rglob("*"):
        if path.is_file():
            path.unlink()


@pytest.fixture
def fake_directory() -> FakeDirectory:
    return FakeDirectory()


@pytest.fixture(autouse=True)
def _override_identity(fake_directory: FakeDirectory) -> Generator[None, None, None]:
    app.dependency_overrides[get_directory] = lambda: fake_directory
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers_factory():
    """Build an Authorization header for an in-memory fake account."""
    return auth_headers


@pytest.fixture
def student(fake_directory: FakeDirectory):
    user = fake_directory.add_user(role="student")
    return SimpleNamespace(user=user, headers=auth_headers(user))


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client


