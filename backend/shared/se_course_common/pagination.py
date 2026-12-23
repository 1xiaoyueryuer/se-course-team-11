"""分页契约：``page``／``page_size`` 解析与 ``items/page/page_size/total`` 响应。

默认每页 20 条、上限 100 条（需求规格 §5.1）。超限按参数校验失败处理（422 且带
``field_errors``），不静默截断；列表接口必须给出稳定排序，具体排序键由业务接口声明。
"""

from dataclasses import dataclass
from typing import Annotated, Any, Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

T = TypeVar("T")


@dataclass(frozen=True)
class PageParams:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


def page_params(
    page: Annotated[int, Query(ge=1, description="页码，从 1 开始")] = 1,
    page_size: Annotated[
        int,
        Query(
            ge=1,
            le=MAX_PAGE_SIZE,
            description=f"每页条数，默认 {DEFAULT_PAGE_SIZE}，上限 {MAX_PAGE_SIZE}",
        ),
    ] = DEFAULT_PAGE_SIZE,
) -> PageParams:
    return PageParams(page=page, page_size=page_size)


class Page(BaseModel, Generic[T]):
    items: list[T]
    page: int
    page_size: int
    total: int


def build_page(items: list[Any], params: PageParams, total: int) -> dict[str, Any]:
    return {
        "items": items,
        "page": params.page,
        "page_size": params.page_size,
        "total": total,
    }
