"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None
    # 动作附带的业务参数（如保养验收关联的检验证据批次与分项）。
    values: dict[str, Any] = Field(default_factory=dict)


class BatchConfirmPayload(BaseModel):
    """按证据批量确认船舶检验：一次多选的复检分项保存为一个检验证据批次。"""
    inspection_ids: list[int] = Field(default_factory=list)
    remark: str | None = None


class PackageItemPayload(BaseModel):
    """复检包内对单个分项执行收件动作。"""
    action: str
    remark: str | None = None
    evidence_name: str | None = None
