"""预置模拟账号（无自助注册）。

用法（仓库根目录，需先迁移并已运行目录种子）：:

    SEED_ADMIN_PASSWORD=<至少 8 位> SEED_DEMO_PASSWORD=<至少 8 位> \
        DIRECTORY_DATABASE_URL=<目录服务数据库连接串> \
        uv run --project backend python -m identity_service.seed

已存在的账号不会被改写（只报告“已存在”），重复执行是安全的。口令只从环境变量读取，
脚本从不打印口令；所有账号都带一条审计记录（操作者为空、原因为“初始化模拟账号”）。
三个预置经办人员按单位编码绑定到目录种子已经建好的单位（见 ``SEED_STAFF_UNITS``），
其余账号不预分配单位；管理员仍可在账号管理页修改经办人员的单位归属。
"""

import argparse
import os
import sys

from sqlalchemy import create_engine, text

from identity_service import service
from identity_service.db import get_database

SEED_REASON = "初始化模拟账号（种子脚本）"
PASSWORD_MIN_LENGTH = 8

# 预置经办人员的单位归属：按目录服务的单位编码读取稳定 ID，不在账号里写死单位 ID。
# 单位由 directory_service.seed 创建，因此种子服务必须先跑目录、再跑身份。
SEED_STAFF_UNITS: dict[str, str] = {
    "staff01": "jwc",  # 教务处
    "staff02": "xsc",  # 学生处
    "staff03": "hqglzx",  # 后勤管理服务中心
}

# 模拟账号清单（不含真实校园身份）：1 个学校管理员＋4 个学生＋3 个单位经办人员。
SEED_USERS: tuple[dict, ...] = (
    {
        "username": "admin",
        "display_name": "学校管理员",
        "role": "admin",
        "identity_category": "学校管理员",
        "password_env": "SEED_ADMIN_PASSWORD",
    },
    {
        "username": "student01",
        "display_name": "学生一号",
        "role": "student",
        "student_no": "20260001",
        "identity_category": "本科生",
        "phone": "13900000001",
    },
    {
        "username": "student02",
        "display_name": "学生二号",
        "role": "student",
        "student_no": "20260002",
        "identity_category": "本科生",
        "phone": "13900000002",
    },
    {
        "username": "student03",
        "display_name": "学生三号",
        "role": "student",
        "student_no": "20260003",
        "identity_category": "硕士研究生",
    },
    {
        "username": "student04",
        "display_name": "学生四号",
        "role": "student",
        "student_no": "20260004",
        "identity_category": "博士研究生",
    },
    {
        "username": "staff01",
        "display_name": "经办人员一号",
        "role": "staff",
        "student_no": "GH20260001",
        "identity_category": "工作人员",
    },
    {
        "username": "staff02",
        "display_name": "经办人员二号",
        "role": "staff",
        "student_no": "GH20260002",
        "identity_category": "工作人员",
        "phone": "13900000003",
    },
    {
        "username": "staff03",
        "display_name": "经办人员三号",
        "role": "staff",
        "student_no": "GH20260003",
        "identity_category": "工作人员",
    },
)


def required_password(env_name: str) -> str:
    value = os.environ.get(env_name, "")
    if len(value) < PASSWORD_MIN_LENGTH:
        raise SystemExit(
            f"环境变量 {env_name} 未设置或短于 {PASSWORD_MIN_LENGTH} 位；"
            "种子脚本不使用默认口令，请在本地环境变量中提供。"
        )
    return value


def seed_units() -> dict[str, tuple[int, str]]:
    """从目录库读取预置经办人员所属单位；只读取目录种子已建好的单位。"""

    url = os.environ.get("DIRECTORY_DATABASE_URL", "").strip()
    if not url:
        raise SystemExit(
            "环境变量 DIRECTORY_DATABASE_URL 未设置：预置经办人员需要按编码读取目录种子创建的单位"
        )
    codes = sorted(set(SEED_STAFF_UNITS.values()))
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(
                text("SELECT id, code, name FROM directory.units WHERE code = ANY(:codes)"),
                {"codes": codes},
            ).mappings().all()
    finally:
        engine.dispose()
    units = {row["code"]: (row["id"], row["name"]) for row in rows}
    missing = [code for code in codes if code not in units]
    if missing:
        raise SystemExit(f"目录单位未种子化或不存在：{missing}；请先运行 directory_service.seed")
    return units


def seed(*, admin_password: str, demo_password: str) -> list[tuple[str, str]]:
    """写入缺失的模拟账号，返回 ``(用户名, 结果)`` 清单。"""

    results: list[tuple[str, str]] = []
    database = get_database()
    units = seed_units()
    with database.session_scope() as session:
        for spec in SEED_USERS:
            env_name = spec.get("password_env")
            password = admin_password if env_name == "SEED_ADMIN_PASSWORD" else demo_password
            existing = service.find_by_username(session, spec["username"])
            if existing is not None:
                results.append((spec["username"], f"已存在（角色 {existing.role}）"))
                continue
            unit = units.get(SEED_STAFF_UNITS.get(spec["username"], ""))
            user = service.insert_user(
                session,
                username=spec["username"],
                password=password,
                display_name=spec["display_name"],
                role=spec["role"],
                reason=SEED_REASON,
                student_no=spec.get("student_no"),
                identity_category=spec.get("identity_category"),
                phone=spec.get("phone"),
                unit_id=unit[0] if unit else None,
                unit_code=SEED_STAFF_UNITS[spec["username"]] if unit else None,
                unit_name=unit[1] if unit else None,
            )
            results.append((user.username, f"已创建（角色 {user.role}）"))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="预置模拟账号")
    parser.add_argument(
        "--print-users",
        action="store_true",
        help="只打印将写入的用户名与角色，不连接数据库",
    )
    args = parser.parse_args(argv)
    if args.print_users:
        for spec in SEED_USERS:
            print(f"{spec['username']}\t{spec['role']}")
        return 0
    admin_password = required_password("SEED_ADMIN_PASSWORD")
    demo_password = required_password("SEED_DEMO_PASSWORD")
    for username, result in seed(admin_password=admin_password, demo_password=demo_password):
        print(f"{username}\t{result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
