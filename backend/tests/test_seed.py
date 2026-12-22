from collections import Counter

from sqlalchemy import func, select

from app.core.security import verify_password
from app.db.session import SessionLocal
from app.models import Unit, User
from app.seed import load_unit_rows, main, seed_units


def test_seed_csv_contains_58_unique_units():
    rows = load_unit_rows()
    assert len(rows) == 58
    assert len({row["code"] for row in rows}) == 58
    assert Counter(row["unit_type"] for row in rows) == {
        "department": 32,
        "college": 26,
    }
    assert [row["sort_order"] for row in rows] == list(range(1, 59))
    assert all(row["name"] for row in rows)


def test_seed_units_is_idempotent(db_session):
    first = seed_units(db_session)
    db_session.commit()
    second = seed_units(db_session)
    db_session.commit()
    assert len(first) == len(second) == 58
    assert db_session.scalar(select(func.count(Unit.id))) == 58


def test_seed_requires_staff_password(monkeypatch):
    monkeypatch.delenv("SEED_STAFF_PASSWORD", raising=False)
    assert main() == 1


def test_seed_creates_staff_accounts_once(monkeypatch):
    monkeypatch.setenv("SEED_STAFF_PASSWORD", "StaffSeed123")
    assert main() == 0
    with SessionLocal() as db:
        staff = db.scalars(select(User).where(User.role == "staff")).all()
        unit_codes = set(db.scalars(select(Unit.code)).all())
        assert len(staff) == 58
        assert len({user.unit_id for user in staff}) == 58
        assert {user.username for user in staff} == unit_codes
        assert all(user.phone is None for user in staff)
        assert all(verify_password("StaffSeed123", user.password_hash) for user in staff)
        old_hashes = {user.username: user.password_hash for user in staff}

    monkeypatch.setenv("SEED_STAFF_PASSWORD", "AnotherSeed456")
    assert main() == 0
    with SessionLocal() as db:
        staff = db.scalars(select(User).where(User.role == "staff")).all()
        assert len(staff) == 58
        assert {user.username: user.password_hash for user in staff} == old_hashes
