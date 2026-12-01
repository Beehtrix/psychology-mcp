"""Shared serialization for optional entity fields."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer


class OmitNoneModel(BaseModel):
    """Serialize entity models without absent optional fields."""

    @model_serializer(mode="wrap")
    def _omit_none(self, handler: SerializerFunctionWrapHandler) -> Any:
        payload = handler(self)
        if isinstance(payload, dict):
            return {key: value for key, value in payload.items() if value is not None}
        return payload
