"""Reject blank required fields before processing JSON form submissions."""

from types import UnionType
from typing import Annotated, Any, Union, get_args, get_origin

from fastapi import HTTPException, Request
from pydantic import BaseModel


def check_fields(model: Any, data: Any, path: str = "") -> None:
    if get_origin(model) is Annotated:
        check_fields(get_args(model)[0], data, path)
        return
    if get_origin(model) in (Union, UnionType):
        alternatives = [item for item in get_args(model) if item is not type(None)]
        if len(alternatives) == 1:
            check_fields(alternatives[0], data, path)
        return  # Pydantic resolves ambiguous unions.
    if isinstance(data, list) and get_origin(model) is list:
        for index, item in enumerate(data):
            check_fields(get_args(model)[0], item, f"{path}[{index + 1}].")
        return
    if not isinstance(data, dict) or not isinstance(model, type) or not issubclass(model, BaseModel):
        return
    for name, field in model.model_fields.items():
        key = field.alias or name
        if key not in data:
            continue  # Pydantic handles missing fields and defaults.
        value = data[key]
        required = field.is_required() or any(
            getattr(rule, "min_length", 0) for rule in field.metadata
        )
        if required and isinstance(value, str) and not value.strip():
            label = (path + key).replace("_", " ").capitalize()
            raise HTTPException(status_code=422, detail=f"{label} is required")
        if isinstance(value, (list, dict)):
            check_fields(field.annotation, value, f"{path}{key}.")


async def validate_form(request: Request) -> None:
    if request.method not in {"POST", "PUT", "PATCH"}:
        return
    body = getattr(request.scope.get("route"), "body_field", None)
    if body is None or "application/json" not in request.headers.get("content-type", "").lower():
        return
    if await request.body():
        # FastAPI's Pydantic v2 ModelField wrapper differs across releases.
        # FieldInfo.annotation is the public Pydantic v2 schema metadata.
        annotation = getattr(getattr(body, "field_info", None), "annotation", None)
        if annotation is None:
            annotation = getattr(body, "type_", None)
        if annotation is not None:
            check_fields(annotation, await request.json())
