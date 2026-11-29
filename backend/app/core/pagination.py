from typing import Annotated

from fastapi import Query, Response
from sqlalchemy.orm import Query as OrmQuery

PageLimit = Annotated[int, Query(ge=1, le=200)]
PageCursor = Annotated[int | None, Query(ge=1)]


def bounded_rows(query: OrmQuery, response: Response, limit: int, cursor_id) -> list:
    rows = query.limit(limit + 1).all()
    if len(rows) > limit:
        rows.pop()
        response.headers["X-Next-Cursor"] = str(cursor_id(rows[-1]))
    return rows


def page_by_id(
    query: OrmQuery, response: Response, column, limit: int, cursor: int | None, *, descending: bool = False
) -> list:
    if cursor is not None:
        query = query.filter(column < cursor if descending else column > cursor)
    query = query.order_by(column.desc() if descending else column.asc())
    return bounded_rows(query, response, limit, lambda row: row.id)
