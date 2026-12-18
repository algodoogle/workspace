"""Generic list/get/create/patch/delete routes for a versioned entity."""
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Versioned
from ..services.common import apply_fields, check_version, get_live, soft_delete
from ..services.trash import restore
from ..services.views import dump

Creator = Callable[[Session, dict[str, Any]], Versioned]
Updater = Callable[[Session, Any, dict[str, Any]], Versioned]


def crud_router(
    prefix: str,
    model: type[Versioned],
    create_schema: type[BaseModel],
    update_schema: type[BaseModel],
    *,
    filters: tuple[str, ...] = (),
    order_by: tuple = (),
    creator: Creator | None = None,
    updater: Updater | None = None,
) -> APIRouter:
    router = APIRouter(prefix=prefix)

    @router.get("")
    def list_items(request: Request, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
        q = select(model).where(model.deleted_at.is_(None))
        for key in filters:
            raw = request.query_params.get(key)
            if raw is None:
                continue
            col = getattr(model, key)
            if raw in ("null", "none", ""):
                q = q.where(col.is_(None))
            elif raw.lstrip("-").isdigit():
                q = q.where(col == int(raw))
            elif raw in ("true", "false"):
                q = q.where(col.is_(raw == "true"))
            else:
                q = q.where(col == raw)
        q = q.order_by(*order_by, model.id) if order_by else q.order_by(model.id)
        return [dump(o) for o in db.scalars(q)]

    @router.get("/{item_id}")
    def get_item(item_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
        return dump(get_live(db, model, item_id))

    @router.post("", status_code=201)
    def create_item(body: create_schema, db: Session = Depends(get_db)) -> dict[str, Any]:  # type: ignore[valid-type]
        data = body.model_dump()
        if creator:
            obj = creator(db, data)
        else:
            obj = model(**data)
            db.add(obj)
            db.flush()
        db.commit()
        return dump(obj)

    @router.patch("/{item_id}")
    def update_item(item_id: int, body: update_schema, db: Session = Depends(get_db)) -> dict[str, Any]:  # type: ignore[valid-type]
        obj = get_live(db, model, item_id)
        data = body.model_dump(exclude_unset=True)
        check_version(obj, data.pop("version", None))
        if updater:
            updater(db, obj, data)
        else:
            apply_fields(obj, data)
        db.commit()
        return dump(obj)

    @router.delete("/{item_id}")
    def delete_item(item_id: int, version: int | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
        obj = get_live(db, model, item_id)
        check_version(obj, version)
        soft_delete(obj)
        db.commit()
        return dump(obj)

    @router.post("/{item_id}/restore")
    def restore_item(item_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
        obj = restore(db, model, item_id)
        db.commit()
        return dump(obj)

    return router
