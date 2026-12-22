import logging
from dataclasses import dataclass
from typing import Iterable

import httpx

from se_course_common.errors import AppError, ErrorCode

logger = logging.getLogger(__name__)

MAX_IDS_PER_CALL = 200


@dataclass(frozen=True)
class UserRef:
    id: int
    username: str
    display_name: str | None
    role: str
    unit_id: int | None
    is_active: bool
    # Returned only to calling services: the consultation service needs the
    # ticket owner's own phone as the S1 default contact phone (开工要求 §2.3),
    # and never exposes it to other students.
    phone: str | None = None


@dataclass(frozen=True)
class UnitRef:
    id: int
    code: str
    name: str
    unit_type: str
    description: str | None
    is_active: bool


class IdentityClient:
    """Synchronous HTTP client for the identity service internal API.

    Failures are surfaced as ``SERVICE_UNAVAILABLE`` so callers never silently
    fall back to fake or empty data; there is no automatic retry (writes must not
    be duplicated, reads are cheap to retry at the caller's level).
    """

    def __init__(self, *, base_url: str, internal_token: str, timeout_seconds: float) -> None:
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            timeout=timeout_seconds,
            headers={"X-Internal-Token": internal_token},
        )

    def close(self) -> None:
        self._client.close()

    def get_users(self, ids: Iterable[int]) -> dict[int, UserRef]:
        rows = self._batch("/internal/users:batch", ids)
        return {row["id"]: UserRef(**row) for row in rows}

    def get_units(self, ids: Iterable[int]) -> dict[int, UnitRef]:
        rows = self._batch("/internal/units:batch", ids)
        return {row["id"]: UnitRef(**row) for row in rows}

    def get_user(self, user_id: int) -> UserRef | None:
        return self.get_users([user_id]).get(user_id)

    def get_unit(self, unit_id: int) -> UnitRef | None:
        return self.get_units([unit_id]).get(unit_id)

    def _batch(self, path: str, ids: Iterable[int]) -> list[dict]:
        requested = sorted({int(item) for item in ids})
        if not requested:
            return []
        collected: list[dict] = []
        for start in range(0, len(requested), MAX_IDS_PER_CALL):
            chunk = requested[start : start + MAX_IDS_PER_CALL]
            collected.extend(self._post(path, chunk))
        return collected

    def _post(self, path: str, chunk: list[int]) -> list[dict]:
        try:
            response = self._client.post(path, json={"ids": chunk})
        except httpx.HTTPError as exc:
            logger.warning("identity service call %s failed: %s", path, exc.__class__.__name__)
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "账号服务暂不可用，请稍后重试") from exc

        if response.status_code == 200:
            return response.json().get("items", [])
        if response.status_code >= 500:
            logger.warning("identity service call %s returned %s", path, response.status_code)
            raise AppError(ErrorCode.SERVICE_UNAVAILABLE, "账号服务暂不可用，请稍后重试")
        logger.error("identity service call %s rejected with %s", path, response.status_code)
        raise AppError(ErrorCode.INTERNAL_ERROR, "服务内部调用配置错误")


class IdentityDirectory:
    """Request-scoped cache so one HTTP round trip serves a whole page of rows."""

    def __init__(self, client: IdentityClient) -> None:
        self._client = client
        self._users: dict[int, UserRef | None] = {}
        self._units: dict[int, UnitRef | None] = {}

    def user(self, user_id: int | None) -> UserRef | None:
        if user_id is None:
            return None
        return self.users([user_id]).get(user_id)

    def unit(self, unit_id: int | None) -> UnitRef | None:
        if unit_id is None:
            return None
        return self.units([unit_id]).get(unit_id)

    def users(self, ids: Iterable[int]) -> dict[int, UserRef]:
        missing = sorted({int(item) for item in ids if int(item) not in self._users})
        if missing:
            found = self._client.get_users(missing)
            for user_id in missing:
                self._users[user_id] = found.get(user_id)
        return {item: ref for item in ids if (ref := self._users.get(int(item))) is not None}

    def units(self, ids: Iterable[int]) -> dict[int, UnitRef]:
        missing = sorted({int(item) for item in ids if int(item) not in self._units})
        if missing:
            found = self._client.get_units(missing)
            for unit_id in missing:
                self._units[unit_id] = found.get(unit_id)
        return {item: ref for item in ids if (ref := self._units.get(int(item))) is not None}
