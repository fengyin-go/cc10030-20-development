"""检验证据批次（复检包）专用路由。

通用资源路由负责列表/登记/动作，这里承接复检包特有的批量受理与收件流转，
路由层不做业务判断，全部规则落在 InspectionPackageService。
"""
from __future__ import annotations

from fastapi import APIRouter

from app.schemas import ActionResult, BatchConfirmPayload, PackageItemPayload
from app.services.inspection_package import InspectionPackageService

router = APIRouter(prefix="/api", tags=["检验证据批次"])
service = InspectionPackageService()


@router.post("/inspection/batch-confirm", response_model=ActionResult)
def batch_confirm_inspections(payload: BatchConfirmPayload) -> ActionResult:
    """按证据批量确认船舶检验：多选结果保存为一个复检包。"""
    entry, message = service.create_from_inspections(payload.inspection_ids, payload.remark)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/inspection_package/{package_id}", response_model=dict)
def get_package(package_id: int) -> dict:
    package = service.get_entry(package_id)
    if package is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail=f"复检包 {package_id} 不存在或已归档")
    return package


@router.post("/inspection_package/{package_id}/items/{item_id}/actions", response_model=ActionResult)
def package_item_action(package_id: int, item_id: int, payload: PackageItemPayload) -> ActionResult:
    """复检包内逐条收件：接收原件、标记等新件、签收新件。"""
    entry, message = service.item_action(
        package_id, item_id, payload.action.strip(), payload.evidence_name, payload.remark)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/inspection_package/{package_id}/sign", response_model=ActionResult)
def sign_package(package_id: int) -> ActionResult:
    """全部分项取得收件事实后，复检包出具正式签名。"""
    entry, message = service.sign_package(package_id)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
