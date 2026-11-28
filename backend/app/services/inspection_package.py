"""检验证据批次（复检包）领域服务。

业务背景：
    船舶检验过去只能逐条确认，本服务支持按检验证据批量确认多条检验记录，
    一次多选结果保存为一个「检验证据批次（复检包）」。码头经办人把同一只
    复检包里的分项物料逐条核对：先到的原件可以收件，迟到的旧证明只能标记
    「等新件」并保留已发生的收件事实，新件补报后再签新件。全部分项取得
    收件事实后，复检包才能出具正式签名。

    保养核验必须关联检验证据批次，并校验分项的实际收件结果：只有处于
    「已收件 / 新件已收件」的分项才给一次保养核验资格；尚未看过的新冷却
    证明（分项仍是「待新件」）不能获得核验资格；同包同分项的签名只能被
    一笔保养核验使用一次。以旧证办理的历史保养没有批次关联，仍可核对
    原件，不走本资格校验。
"""
from __future__ import annotations

from datetime import date
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

MODULE = "inspection_package"

# 分项收件状态：待收件 → 已收件；旧证明不齐时 → 待新件 → 新件已收件
ITEM_STATUS_AWAITING = "待收件"
ITEM_STATUS_RECEIVED = "已收件"
ITEM_STATUS_WAIT_NEW = "待新件"
ITEM_STATUS_NEW_RECEIVED = "新件已收件"
RECEIVED_STATUSES = (ITEM_STATUS_RECEIVED, ITEM_STATUS_NEW_RECEIVED)

# 复检包整体状态（由各分项收件事实派生）
PACKAGE_STATUS_AWAITING = "待收件"
PACKAGE_STATUS_PROCESSING = "处理中"
PACKAGE_STATUS_READY = "待签名"
PACKAGE_STATUS_SIGNED = "已签名"

# 分项动作 → 目标收件状态
ITEM_ACTION_TARGETS = {
    "接收原件": ITEM_STATUS_RECEIVED,
    "标记等新件": ITEM_STATUS_WAIT_NEW,
    "签收新件": ITEM_STATUS_NEW_RECEIVED,
}


class InspectionPackageService(BaseModuleService):
    MODULE = MODULE
    ENTITY = "检验证据批次"
    OPERATION_TERM = "批量确认检验"
    LIST_FIELDS = ["批次编号", "船舶编号", "批次状态", "经办人员", "建立日期", "备注说明"]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = [
        PACKAGE_STATUS_AWAITING,
        PACKAGE_STATUS_PROCESSING,
        PACKAGE_STATUS_READY,
        PACKAGE_STATUS_SIGNED,
    ]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    # ------------------------------------------------------------------
    # 通用入口限制：复检包只能由批量确认产生，不允许手工登记空包
    # ------------------------------------------------------------------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        return None, ["检验证据批次只能在船舶检验中按证据批量确认生成"]

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        return None, "检验证据批次不支持单条通用动作，请使用复检包收件或出具签名接口"

    # ------------------------------------------------------------------
    # 批量确认：把多选的检验记录保存为一个复检包
    # ------------------------------------------------------------------
    def create_from_inspections(
        self,
        inspection_ids: list[int],
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if not inspection_ids:
            return None, "请至少勾选一条检验记录再批量确认"
        # 去重并保持选择顺序
        unique_ids = list(dict.fromkeys(int(value) for value in inspection_ids))

        inspections: list[dict[str, Any]] = []
        for inspection_id in unique_ids:
            inspection = store.find("inspection", inspection_id)
            if inspection is None:
                return None, f"检验记录 {inspection_id} 不存在，不能批量确认"
            # 已进入复检包的检验不能重复多选受理
            if self._package_of_inspection(inspection_id) is not None:
                return None, (
                    f"检验记录 {inspection_id}（{inspection.get('检验类型', '')}）"
                    "已归入复检包，不能重复批量确认"
                )
            inspections.append(inspection)

        vessel_ids = {str(row.get("船舶编号", "")).strip() for row in inspections}
        if len(vessel_ids) > 1:
            return None, "同一复检包只能收纳同一船舶的检验分项，请按船舶分别批量确认"

        rows = store.rows(self.MODULE)
        package_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        today = date.today().isoformat()
        items = [
            {
                "item_id": index,
                "inspection_id": int(row["id"]),
                "检验类型": row.get("检验类型", ""),
                "检验机构": row.get("检验机构", ""),
                "收件状态": ITEM_STATUS_AWAITING,
                "证据名称": "",
                "收件记录": [],
                "consumed_by": None,
            }
            for index, row in enumerate(inspections, start=1)
        ]
        package = {
            "id": package_id,
            "批次编号": self._next_package_no(rows),
            "船舶编号": inspections[0].get("船舶编号", ""),
            "建立日期": today,
            "经办人员": "码头经办人",
            "备注说明": remark or "",
            "items": items,
            "签名时间": "",
            "status": PACKAGE_STATUS_AWAITING,
            "pending": True,
            "abnormal": False,
        }
        self._refresh_status(package)
        rows.append(package)

        # 批量确认即保存多选结果：所选检验逐条落为「已确认」，并记住归属批次
        inspection_service = self._inspection_service()
        for inspection_id in unique_ids:
            inspection = store.find("inspection", inspection_id)
            if inspection is not None:
                inspection["evidence_package_id"] = package_id
                if inspection.get("status") != "已确认":
                    inspection["status"] = "已确认"
                    inspection["pending"] = False
        if inspection_service is not None:
            # 让模块快照等派生数据保持一致
            inspection_service.domain_snapshot()
        return package, f"已按证据批量确认 {len(unique_ids)} 条检验，生成复检包 {package['批次编号']}"

    # ------------------------------------------------------------------
    # 复检包内逐条收件：接收原件 / 标记等新件 / 签收新件
    # ------------------------------------------------------------------
    def item_action(
        self,
        package_id: int,
        item_id: int,
        action: str,
        evidence_name: str | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        package = store.find(self.MODULE, package_id)
        if package is None:
            return None, f"复检包 {package_id} 不存在或已归档"
        if package.get("status") == PACKAGE_STATUS_SIGNED:
            return None, "复检包已出具正式签名，分项收件事实不再变更"

        item = self._find_item(package, item_id)
        if item is None:
            return None, f"复检包 {package_id} 内没有分项 {item_id}"

        target = ITEM_ACTION_TARGETS.get(action)
        if target is None:
            return None, f"动作「{action}」不属于复检包分项收件范围"

        current = item["收件状态"]
        if action == "接收原件":
            if current == ITEM_STATUS_RECEIVED:
                return None, "该分项原件已收件，收件事实已保留，不能重复接收"
            if current == ITEM_STATUS_NEW_RECEIVED:
                return None, "该分项已签收新件，无需再接收旧原件"
            if current == ITEM_STATUS_WAIT_NEW:
                return None, "该分项已标记等新件，旧证明不能再按原件接收，请在新件补报后签收新件"
        elif action == "标记等新件":
            if current == ITEM_STATUS_WAIT_NEW:
                return None, "该分项已在等待新件，无需重复标记"
            if current in RECEIVED_STATUSES:
                return None, "该分项已取得收件事实，不能再改标等新件"
        elif action == "签收新件":
            if current != ITEM_STATUS_WAIT_NEW:
                return None, "只有标记为等新件的分项才能签收补报的新件"

        item["收件状态"] = target
        item["证据名称"] = (evidence_name or "").strip() or item["证据名称"] or self._default_evidence_name(item, action)
        item["收件记录"].append({
            "动作": action,
            "证据名称": item["证据名称"],
            "时间": date.today().isoformat(),
            "备注": remark or "",
        })

        # 取得原件/新件收件事实即视为证据已核验；等新件期间不具备核验资格
        if target in RECEIVED_STATUSES:
            inspection = store.find("inspection", item["inspection_id"])
            if inspection is not None and inspection.get("status") != "已确认":
                inspection["status"] = "已确认"
                inspection["pending"] = False

        self._refresh_status(package)
        return package, f"复检包 {package['批次编号']} 分项「{item['检验类型']}」已{action}"

    # ------------------------------------------------------------------
    # 出具正式签名：必须全部分项都取得收件事实
    # ------------------------------------------------------------------
    def sign_package(self, package_id: int) -> tuple[dict[str, Any] | None, str]:
        package = store.find(self.MODULE, package_id)
        if package is None:
            return None, f"复检包 {package_id} 不存在或已归档"
        if package.get("status") == PACKAGE_STATUS_SIGNED:
            return None, "复检包已出具正式签名，不能重复签名"
        waiting = [item["检验类型"] for item in package["items"] if item["收件状态"] not in RECEIVED_STATUSES]
        if waiting:
            return None, f"仍有分项未取得收件事实（{'、'.join(waiting)}），复检包暂不能出具正式签名"
        package["status"] = PACKAGE_STATUS_SIGNED
        package["pending"] = False
        package["签名时间"] = date.today().isoformat()
        return package, f"复检包 {package['批次编号']} 已出具正式签名"

    # ------------------------------------------------------------------
    # 保养核验资格：关联检验证据批次 + 校验分项实际结果
    # ------------------------------------------------------------------
    def maintenance_qualification(
        self,
        maintenance_row: dict[str, Any],
        package_id: int,
        item_id: int,
    ) -> tuple[bool, str, dict[str, Any] | None]:
        package = store.find(self.MODULE, package_id)
        if package is None:
            return False, f"检验证据批次 {package_id} 不存在，保养核验必须关联检验证据批次", None
        item = self._find_item(package, item_id)
        if item is None:
            return False, f"复检包 {package_id} 内没有分项 {item_id}", None
        if str(package.get("船舶编号", "")).strip() != str(maintenance_row.get("船舶编号", "")).strip():
            return False, "复检包与保养单不属于同一船舶，不能用于本次保养核验", None
        if item["收件状态"] not in RECEIVED_STATUSES:
            return False, (
                f"分项「{item['检验类型']}」当前为「{item['收件状态']}」，"
                "尚未取得收件事实（新证明未核查），不具备保养核验资格"
            ), None
        if item.get("consumed_by") is not None:
            return False, (
                f"分项「{item['检验类型']}」的收件签名已用于保养记录 "
                f"{item['consumed_by']} 的核验，同一复检包签名只给一次保养核验资格"
            ), None
        return True, "", item

    def mark_consumed(self, package_id: int, item_id: int, maintenance_id: int) -> None:
        package = store.find(self.MODULE, package_id)
        if package is None:
            return
        item = self._find_item(package, item_id)
        if item is None:
            return
        item["consumed_by"] = maintenance_id
        item["收件记录"].append({
            "动作": "保养核验取用",
            "证据名称": item.get("证据名称", ""),
            "时间": date.today().isoformat(),
            "备注": f"保养记录 {maintenance_id} 取用本分项一次核验资格",
        })

    # ------------------------------------------------------------------
    # 历史保养：以旧证办理、没有批次关联时，仍可核对原件
    # ------------------------------------------------------------------
    @staticmethod
    def verify_original(maintenance_row: dict[str, Any]) -> tuple[bool, str, dict[str, Any] | None]:
        package_id = maintenance_row.get("evidence_package_id")
        item_id = maintenance_row.get("evidence_item_id")
        if not package_id:
            if maintenance_row.get("status") == "已核验":
                return True, "该保养为以旧证办理的历史保养，原件可核对，无需复检包资格", None
            return False, "待核验保养必须关联检验证据批次并通过分项校验后才能核验", None
        package = store.find(MODULE, int(package_id))
        if package is None:
            return False, f"关联的检验证据批次 {package_id} 不存在", None
        item = next((row for row in package["items"] if int(row["item_id"]) == int(item_id)), None)
        if item is None:
            return False, f"复检包 {package_id} 内没有分项 {item_id}", None
        return True, (
            f"已核对原件：复检包 {package['批次编号']} 分项「{item['检验类型']}」"
            f"收件状态为「{item['收件状态']}」，证据名称：{item.get('证据名称') or '未登记'}"
        ), item

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    def _package_of_inspection(self, inspection_id: int) -> dict[str, Any] | None:
        for package in store.rows(self.MODULE):
            if any(int(item["inspection_id"]) == int(inspection_id) for item in package.get("items", [])):
                return package
        return None

    @staticmethod
    def _find_item(package: dict[str, Any], item_id: int) -> dict[str, Any] | None:
        return next(
            (row for row in package.get("items", []) if int(row["item_id"]) == int(item_id)),
            None,
        )

    @staticmethod
    def _inspection_service():
        # 延迟导入避免模块加载期的循环依赖
        from app.services import service_for
        return service_for("inspection")

    @staticmethod
    def _default_evidence_name(item: dict[str, Any], action: str) -> str:
        label = "新件证明" if action == "签收新件" else "原件证明"
        return f"{item.get('检验类型', '检验')}-{label}"

    @staticmethod
    def _next_package_no(existing: list[dict[str, Any]]) -> str:
        today = date.today().isoformat().replace("-", "")
        prefix = f"FCB-{today}-"
        sequence = 1
        for row in existing:
            number = str(row.get("批次编号", ""))
            if number.startswith(prefix):
                try:
                    sequence = max(sequence, int(number.rsplit("-", 1)[-1]) + 1)
                except ValueError:
                    continue
        return f"{prefix}{sequence:02d}"

    @staticmethod
    def _refresh_status(package: dict[str, Any]) -> None:
        """按各分项收件事实派生复检包整体状态。"""
        statuses = [item["收件状态"] for item in package.get("items", [])]
        if not statuses:
            package["status"] = PACKAGE_STATUS_AWAITING
        elif all(status in RECEIVED_STATUSES for status in statuses):
            package["status"] = PACKAGE_STATUS_READY
        elif all(status == ITEM_STATUS_AWAITING for status in statuses):
            package["status"] = PACKAGE_STATUS_AWAITING
        else:
            package["status"] = PACKAGE_STATUS_PROCESSING
        # 已签名是终态，刷新不能覆盖签名时间与状态
        if package.get("签名时间"):
            package["status"] = PACKAGE_STATUS_SIGNED
        package["pending"] = package["status"] != PACKAGE_STATUS_SIGNED
        package["批次状态"] = package["status"]
        package["abnormal"] = any(status == ITEM_STATUS_WAIT_NEW for status in statuses)
