import csv
import os
import sys
import tempfile
from collections.abc import Generator
from dataclasses import replace
from itertools import count
from pathlib import Path
from types import SimpleNamespace

import pytest

SERVICES_DIR = Path(__file__).resolve().parents[2]
if str(SERVICES_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICES_DIR))

UPLOAD_ROOT = Path(tempfile.mkdtemp(prefix="consultation-test-uploads-"))
TEST_DATABASE_URL = os.environ.setdefault(
    "CONSULTATION_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/se_course_consultation_test",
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

from consultation_service.api.deps import get_directory  # noqa: E402
from consultation_service.config import get_settings  # noqa: E402
from consultation_service.db import engine  # noqa: E402
from consultation_service.main import app  # noqa: E402
from se_course_common.errors import AppError, ErrorCode  # noqa: E402
from se_course_common.identity_client import UnitRef, UserRef  # noqa: E402
from se_course_common.security import create_access_token  # noqa: E402

ALEMBIC_INI = SERVICES_DIR / "consultation" / "alembic.ini"
UNITS_CSV = SERVICES_DIR / "identity" / "identity_service" / "units.csv"


def load_unit_refs() -> dict[int, UnitRef]:
    """Mirror the identity service seed: ids follow sort_order, exactly as production."""
    rows: list[dict] = []
    with UNITS_CSV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            rows.append(row)
    rows.sort(key=lambda row: int(row["sort_order"]))
    return {
        index: UnitRef(
            id=index,
            code=row["code"],
            name=row["name"],
            unit_type=row["unit_type"],
            description=row.get("description") or None,
            is_active=True,
        )
        for index, row in enumerate(rows, start=1)
    }


class FakeDirectory:
    """In-process stand-in for IdentityDirectory (the consultation service's only identity source)."""

    def __init__(self) -> None:
        self._units = load_unit_refs()
        self._codes = {unit.code: unit.id for unit in self._units.values()}
        self._users: dict[int, UserRef] = {}
        self.passwords: dict[str, str] = {}
        self.fail = False
        self._next_user_id = count(1)

    def _check(self) -> None:
        if self.fail:
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "账号服务暂不可用，请稍后重试")

    def unit(self, unit_id: int) -> UnitRef | None:
        self._check()
        return self._units.get(unit_id)

    def units(self, unit_ids) -> dict[int, UnitRef]:
        self._check()
        return {unit_id: self._units[unit_id] for unit_id in unit_ids if unit_id in self._units}

    def user(self, user_id: int) -> UserRef | None:
        self._check()
        return self._users.get(user_id)

    def users(self, user_ids) -> dict[int, UserRef]:
        self._check()
        return {user_id: self._users[user_id] for user_id in user_ids if user_id in self._users}

    def unit_by_code(self, code: str) -> UnitRef:
        return self._units[self._codes[code]]

    def all_units_by_code(self) -> dict[str, UnitRef]:
        return {unit.code: unit for unit in self._units.values()}

    def add_user(
        self,
        *,
        username: str,
        role: str,
        unit_code: str | None = None,
        phone: str | None = None,
        display_name: str | None = None,
        is_active: bool = True,
        password: str | None = None,
    ) -> UserRef:
        user = UserRef(
            id=next(self._next_user_id),
            username=username,
            display_name=display_name,
            role=role,
            unit_id=self._codes[unit_code] if unit_code else None,
            is_active=is_active,
            phone=phone,
        )
        self._users[user.id] = user
        if password is not None:
            self.passwords[username] = password
        return user

    def remove_user(self, user_id: int) -> None:
        self._users.pop(user_id, None)

    def remove_unit(self, unit_id: int) -> None:
        self._units.pop(unit_id, None)

    def deactivate_unit(self, code: str) -> UnitRef:
        unit_id = self._codes[code]
        unit = replace(self._units[unit_id], is_active=False)
        self._units[unit_id] = unit
        return unit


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
def _clean_database() -> None:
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


@pytest.fixture
def fake_directory() -> FakeDirectory:
    return FakeDirectory()


@pytest.fixture(autouse=True)
def _override_identity(_clean_database, fake_directory: FakeDirectory) -> Generator[None, None, None]:
    for path in UPLOAD_ROOT.rglob("*"):
        if path.is_file():
            path.unlink()
    app.dependency_overrides[get_directory] = lambda: fake_directory
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def seeded_units(fake_directory: FakeDirectory) -> dict[str, UnitRef]:
    return fake_directory.all_units_by_code()


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client


def _auth_headers(
    user: UserRef,
    *,
    ttl_minutes: int = 60,
    secret: str | None = None,
    forged_role: str | None = None,
    forged_unit_id: int | None = None,
) -> dict:
    token = create_access_token(
        user_id=user.id,
        role=forged_role or user.role,
        unit_id=forged_unit_id if forged_unit_id is not None else user.unit_id,
        secret=secret or get_settings().jwt_secret,
        ttl_minutes=ttl_minutes,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers():
    """Build an Authorization header for an in-memory fake user."""
    return _auth_headers


@pytest.fixture
def register_student(fake_directory: FakeDirectory):
    def create(
        student_no: str = "20210001",
        phone: str = "13700000001",
        display_name: str | None = "测试学生",
        is_active: bool = True,
    ):
        user = fake_directory.add_user(
            username=student_no,
            role="student",
            phone=phone,
            display_name=display_name,
            is_active=is_active,
        )
        return SimpleNamespace(user=user, headers=_auth_headers(user))

    return create


@pytest.fixture
def staff_factory(fake_directory: FakeDirectory):
    def create(
        unit_code: str = "hqglzx",
        password: str = "StaffPass123",
        display_name: str | None = "联系人",
        is_active: bool = True,
    ):
        return fake_directory.add_user(
            username=unit_code,
            role="staff",
            unit_code=unit_code,
            display_name=display_name,
            is_active=is_active,
            password=password,
        )

    return create


@pytest.fixture
def login(fake_directory: FakeDirectory):
    def create(username: str, password: str) -> dict:
        assert fake_directory.passwords.get(username) == password, "测试账号密码不匹配"
        user = next(
            item for item in fake_directory._users.values() if item.username == username
        )
        return _auth_headers(user)

    return create


@pytest.fixture
def create_ticket(client: TestClient):
    def create(headers, unit_id, *, content, contact_phone=None, images=None, **extra):
        data = {"unit_id": str(unit_id), "content": content}
        if contact_phone is not None:
            data["contact_phone"] = contact_phone
        for key, value in extra.items():
            data[key] = str(value)
        return client.post("/api/v1/tickets", headers=headers, data=data, files=images)

    return create
