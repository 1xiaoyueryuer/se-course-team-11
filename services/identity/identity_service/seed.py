import csv
import os
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from identity_service.config import get_settings
from identity_service.db import SessionLocal
from identity_service.models import Unit, User
from se_course_common.security import hash_password

UNITS_CSV = Path(__file__).with_name("units.csv")


def load_unit_rows(path: Path = UNITS_CSV) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = []
        for row in csv.DictReader(handle):
            rows.append(
                {
                    "code": row["code"].strip(),
                    "name": row["name"].strip(),
                    "unit_type": row["unit_type"].strip(),
                    "description": row["description"].strip() or None,
                    "sort_order": int(row["sort_order"]),
                }
            )
    return rows


def seed_units(db: Session) -> list[Unit]:
    units: list[Unit] = []
    for row in load_unit_rows():
        unit = db.scalar(select(Unit).where(Unit.code == row["code"]))
        if unit is None:
            unit = Unit(**row)
            db.add(unit)
        else:
            unit.name = row["name"]
            unit.unit_type = row["unit_type"]
            unit.description = row["description"]
            unit.sort_order = row["sort_order"]
            unit.is_active = True
        db.flush()
        units.append(unit)
    return units


def seed_staff(db: Session, password: str) -> int:
    rounds = get_settings().bcrypt_rounds
    created = 0
    for unit in seed_units(db):
        staff = db.scalar(select(User).where(User.username == unit.code))
        if staff is not None:
            if staff.role != "staff" or staff.unit_id != unit.id:
                raise RuntimeError(f"用户名 {unit.code} 已被非本单位账号占用")
            continue
        db.add(
            User(
                role="staff",
                username=unit.code,
                phone=None,
                display_name=None,
                password_hash=hash_password(password, rounds),
                unit_id=unit.id,
            )
        )
        db.flush()
        created += 1
    return created


def main() -> int:
    password = os.environ.get("SEED_STAFF_PASSWORD")
    if not password:
        print("错误：未设置 SEED_STAFF_PASSWORD，拒绝使用默认单位初始密码。", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        created = seed_staff(db, password)
        db.commit()
    print(f"种子数据完成：单位 {len(load_unit_rows())} 个，新建单位账号 {created} 个。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

__all__ = ["load_unit_rows", "main", "seed_staff", "seed_units"]
