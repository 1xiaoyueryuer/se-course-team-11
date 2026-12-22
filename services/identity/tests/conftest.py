import os
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

SERVICES_DIR = Path(__file__).resolve().parents[2]
if str(SERVICES_DIR) not in sys.path:
    sys.path.insert(0, str(SERVICES_DIR))

TEST_DATABASE_URL = os.environ.setdefault(
    "IDENTITY_DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/se_course_identity_test",
)
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-longer-than-thirty-two-characters")
os.environ.setdefault("INTERNAL_TOKEN", "test-internal-token-long-enough")
os.environ.setdefault("JWT_TTL_MINUTES", "720")
os.environ["BCRYPT_ROUNDS"] = "4"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from identity_service.db import SessionLocal, engine  # noqa: E402
from identity_service.main import app  # noqa: E402
from identity_service.models import Unit, User  # noqa: E402
from identity_service.seed import seed_units  # noqa: E402
from se_course_common.security import hash_password  # noqa: E402

ALEMBIC_INI = SERVICES_DIR / "identity" / "alembic.ini"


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
    config = Config(str(ALEMBIC_INI))
    command.upgrade(config, "head")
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
def db_session() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


@pytest.fixture(autouse=True)
def seeded_units(db_session: Session, _clean_database) -> dict[str, Unit]:
    units = seed_units(db_session)
    db_session.commit()
    return {unit.code: unit for unit in units}


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def staff_factory(db_session: Session, seeded_units: dict[str, Unit]):
    def create(
        unit_code: str = "hqglzx",
        password: str = "StaffPass123",
        display_name: str = "联系人",
    ):
        unit = seeded_units[unit_code]
        user = User(
            role="staff",
            username=unit.code,
            phone=None,
            display_name=display_name,
            password_hash=hash_password(password, 4),
            unit_id=unit.id,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return create


@pytest.fixture
def register_student(client):
    def create(
        student_no: str = "20210001",
        phone: str = "13800000000",
        password: str = "Password123",
        display_name: str | None = "张三",
    ):
        response = client.post(
            "/api/v1/auth/register",
            json={
                "student_no": student_no,
                "phone": phone,
                "password": password,
                "display_name": display_name,
            },
        )
        assert response.status_code == 201, response.text
        body = response.json()
        return {
            "token": body["access_token"],
            "user": body["user"],
            "headers": {"Authorization": f"Bearer {body['access_token']}"},
        }

    return create


@pytest.fixture
def login(client):
    def create(username: str, password: str):
        response = client.post(
            "/api/v1/auth/login", json={"username": username, "password": password}
        )
        assert response.status_code == 200, response.text
        return {"Authorization": f"Bearer {response.json()['access_token']}"}

    return create
