"""船舶保养领域服务。

保养核验必须关联检验证据批次（复检包），并校验分项实际结果：
- 「申请验收」把保养单送入待核验，并登记关联的复检包与分项；
- 「核验保养」要求关联分项已取得收件事实（已收件/新件已收件），
  且同一复检包分项的签名只给一次保养核验资格；
- 分项仍处于「待新件」（新证明尚未核查）时不具备核验资格，
  保养单保留待办；
- 「核对原件」支持以旧证办理的历史保养（无批次关联）继续核对原件。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.inspection_package import InspectionPackageService


class MaintenanceService(BaseModuleService):
    MODULE = "maintenance"
    ENTITY = "保养记录"
    OPERATION_TERM = "核验保养"
    LIST_FIELDS = ["船舶编号", "保养项目", "保养周期", "上次保养", "下次保养", "负责人员", "保养状态", "备注说明"]
    REQUIRED_FIELDS = ["船舶编号", "保养项目", "保养周期"]
    STATUS_ORDER = ["草稿", "待核验", "已核验", "已逾期"]
    ACTION_RULES = {
        "核验保养": "已核验",
        "调整周期": "待核验",
        "标记逾期": "已逾期",
        "申请验收": "待核验",
    }
    NEGATIVE_ACTIONS = []

    def __init__(self) -> None:
        self.package_service = InspectionPackageService()

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        from app.store import store

        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        values = values or {}

        if action == "申请验收":
            if entry.get("status") != "草稿":
                return None, f"保养单当前为「{entry.get('status')}」，只有草稿状态才能申请验收"
            package_id = values.get("evidence_package_id")
            item_id = values.get("evidence_item_id")
            try:
                package_id = int(package_id)
                item_id = int(item_id)
            except (TypeError, ValueError):
                return None, "申请验收必须选择检验证据批次及对应复检分项"
            # 申请阶段只校验并绑定资格；尚未取得收件事实的分项不能进入待核验
            ok, message, item = self._binding_qualification(entry, package_id, item_id)
            if not ok:
                # 关联不上时保留草稿待办，不写入无效关联
                return None, f"验收申请被驳回：{message}"
            entry["evidence_package_id"] = package_id
            entry["evidence_item_id"] = item_id
            entry["关联批次"] = self._package_label(package_id)
            entry["关联分项"] = str(item.get("检验类型", ""))
            entry["status"] = "待核验"
            entry["pending"] = True
            entry["核验说明"] = (
                f"已从复检包 {self._package_label(package_id)} 申请验收「{item.get('检验类型', '')}」分项，"
                "等待保养核验"
            )
            return entry, f"{self.ENTITY}已申请验收，关联复检包分项「{item.get('检验类型', '')}」"

        if action == "核验保养":
            if entry.get("status") == "已核验":
                return None, "保养单已核验，不能重复核验；如需追溯请使用核对原件"
            package_id = entry.get("evidence_package_id")
            item_id = entry.get("evidence_item_id")
            if not package_id:
                # 没有批次关联的待核验记录不能直接核验；历史已核验记录走核对原件
                return None, (
                    "保养核验必须关联检验证据批次：请先执行申请验收并选择复检包分项；"
                    "以旧证办理的历史保养请使用核对原件"
                )
            ok, message, item = self.package_service.maintenance_qualification(
                entry, int(package_id), int(item_id))
            if not ok:
                entry["status"] = "待核验"
                entry["pending"] = True
                entry["核验说明"] = f"暂不能完成核验，保留待办：{message}"
                return None, f"保养核验未通过：{message}"
            # 同一复检包分项签名只给一次保养核验资格：取用后即锁定
            self.package_service.mark_consumed(int(package_id), int(item_id), entry_id)
            entry["status"] = "已核验"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["核验凭据"] = (
                f"复检包{self._package_label(int(package_id))}/分项{item.get('检验类型', '')}"
                f"/证据{item.get('证据名称', '')}"
            )
            entry["核验说明"] = (
                f"「{item.get('检验类型', '')}」分项已取得核验凭据；"
                "如同一复检包仍有其他分项待新件核查，本保养单待办按本分项结果保留"
            )
            return entry, f"{self.ENTITY}已凭检验证据批次核验通过"

        if action == "核对原件":
            ok, message, item = InspectionPackageService.verify_original(entry)
            if not ok:
                return None, f"原件核对失败：{message}"
            return entry, message

        return super().run_action(entry_id, action)

    @staticmethod
    def _package_label(package_id: int) -> str:
        from app.store import store

        package = store.find("inspection_package", package_id)
        return str(package.get("批次编号", package_id)) if package else str(package_id)

    def _binding_qualification(
        self,
        entry: dict[str, Any],
        package_id: int,
        item_id: int,
    ) -> tuple[bool, str, dict[str, Any] | None]:
        """申请验收阶段的资格校验：同船且分项已取得收件事实即可绑定。

        与核验阶段的区别：此时不检查 consumed_by，签名在真正核验通过时
        才被消费，允许先申请、待当日核验请求返回后再核验。
        """
        from app.store import store

        package = store.find("inspection_package", package_id)
        if package is None:
            return False, f"检验证据批次 {package_id} 不存在，保养核验必须关联检验证据批次", None
        item = next((row for row in package.get("items", []) if int(row["item_id"]) == int(item_id)), None)
        if item is None:
            return False, f"复检包 {package_id} 内没有分项 {item_id}", None
        from app.services.inspection_package import RECEIVED_STATUSES

        if str(package.get("船舶编号", "")).strip() != str(entry.get("船舶编号", "")).strip():
            return False, "复检包与保养单不属于同一船舶，不能用于本次保养核验", None
        if item["收件状态"] not in RECEIVED_STATUSES:
            return False, (
                f"分项「{item['检验类型']}」当前为「{item['收件状态']}」，"
                "尚未取得收件事实（新证明未核查），不具备保养核验资格"
            ), None
        return True, "", item
