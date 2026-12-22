from typing import Literal

from pydantic import BaseModel, ConfigDict


UnitType = Literal["department", "college"]


class UnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    unit_type: UnitType
    description: str | None = None


class UnitListOut(BaseModel):
    items: list[UnitOut]
