import os
import shutil
import tempfile
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

TEST_DATABASE_URL = os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/se_course_test",
)
os.environ.setdefault("JWT_SECRET", "test-secret-that-is-longer-than-thirty-two-characters")
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="se-course-test-uploads-")
os.environ.setdefault("JWT_TTL_MINUTES", "720")
os.environ["BCRYPT_ROUNDS"] = "4"

BACKEND_DIR = Path(__file__).resolve().parents[1]

from app.core.security import hash_password  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Unit, User  # noqa: E402
from app.seed import seed_units  # noqa: E402


def _ensure_test_database() -> None:
    url = make_url(TEST_DATABASE_URL)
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


def _upgrade_database() -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", TEST_DATABASE_URL)
    command.upgrade(config, "head")


@pytest.fixture(scope="session", autouse=True)
def _prepare_database() -> Generator[None, None, None]:
    _ensure_test_database()
    _upgrade_database()
    yield
    shutil.rmtree(os.environ["UPLOAD_DIR"], ignore_errors=True)


@pytest.fixture(autouse=True)
def _clean_database() -> None:
    with engine.begin() as connection:
        tables = connection.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        ).scalars().all()
        if tables:
            quoted = ", ".join(f'"{name}"' for name in tables)
            connection.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
    upload_root = Path(os.environ["UPLOAD_DIR"])
    if upload_root.exists():
        for child in upload_root.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()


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
    def create(unit_code: str = "hqglzx", password: str = "StaffPass123", display_name: str = "联系人"):
        unit = seeded_units[unit_code]
        user = User(
            role="staff",
            username=unit.code,
            phone=None,
            display_name=display_name,
            password_hash=hash_password(password),
            unit_id=unit.id,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return create


@pytest.fixture
def student_factory(db_session: Session):
    def create(
        username: str,
        phone: str,
        password: str = "StudentPass123",
        display_name: str = "测试学生",
    ):
        user = User(
            role="student",
            username=username,
            phone=phone,
            display_name=display_name,
            password_hash=hash_password(password),
            unit_id=None,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return create


@pytest.fixture
def register_student(client):
    counter = 0

    def create(
        student_no: str | None = None,
        phone: str | None = None,
        password: str = "StudentPass123",
        display_name: str = "测试学生",
    ):
        nonlocal counter
        counter += 1
        student_no = student_no or f"2021{counter:04d}"
        phone = phone or f"1380000{counter:04d}"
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


@pytest.fixture
def create_ticket(client):
    def create(
        headers: dict[str, str],
        unit_id: int,
        content: str = "这是一条用于测试的完整咨询问题正文。",
        contact_phone: str | None = None,
        images: list[tuple[str, tuple[str, bytes, str]]] | None = None,
        **extra_fields,
    ):
        data = {"unit_id": str(unit_id), "content": content}
        if contact_phone is not None:
            data["contact_phone"] = contact_phone
        data.update({key: str(value) for key, value in extra_fields.items()})
        files = images if images else None
        return client.post("/api/v1/tickets", headers=headers, data=data, files=files)

    return create
