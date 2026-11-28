"""检验证据批次（复检包）与保养核验联动测试。

覆盖业务主线：
1. 按证据批量确认船舶检验并保存多选结果（复检包）；
2. 复检包内逐条收件：电力先收原件、冷却标等新件、新件补报后签新件；
3. 收件事实全程保留，等待正式签名期间各分项状态独立；
4. 保养核验必须关联检验证据批次并校验分项实际结果；
5. 未看过的新冷却证明（待新件）不具备核验资格；
6. 同一复检包分项签名只给一次保养核验资格；
7. 以旧证办理的历史保养仍可核对原件。
"""
from __future__ import annotations

import pytest

from app.services import service_for
from app.services.inspection_package import (
    ITEM_STATUS_AWAITING,
    ITEM_STATUS_NEW_RECEIVED,
    ITEM_STATUS_RECEIVED,
    ITEM_STATUS_WAIT_NEW,
    PACKAGE_STATUS_PROCESSING,
    PACKAGE_STATUS_READY,
    PACKAGE_STATUS_SIGNED,
)
from app.store import store


@pytest.fixture()
def vessel_package():
    """造同一船舶的电力、冷却两条检验并批量确认成复检包。"""
    insp = service_for("inspection")
    pkg_svc = service_for("inspection_package")
    vessel = f"V-TEST-{len(store.rows('inspection_package')) + 1}"
    electric, _ = insp.create_entry(
        {"船舶编号": vessel, "检验类型": "电力系统复检", "检验机构": "船级社测试"})
    cooling, _ = insp.create_entry(
        {"船舶编号": vessel, "检验类型": "冷却系统复检", "检验机构": "船级社测试"})
    package, message = pkg_svc.create_from_inspections([electric["id"], cooling["id"]])
    assert package is not None, message
    return {
        "vessel": vessel,
        "electric_inspection": electric["id"],
        "cooling_inspection": cooling["id"],
        "package_id": package["id"],
        "electric_item": 1,
        "cooling_item": 2,
    }


def _create_maintenance(vessel: str, project: str):
    maint = service_for("maintenance")
    entry, missing = maint.create_entry(
        {"船舶编号": vessel, "保养项目": project, "保养周期": "季度"})
    assert entry is not None, missing
    return entry["id"]


class TestBatchConfirm:
    def test_batch_confirm_creates_package_and_saves_selection(self, vessel_package):
        package = store.find("inspection_package", vessel_package["package_id"])
        assert package["船舶编号"] == vessel_package["vessel"]
        assert len(package["items"]) == 2
        assert [item["检验类型"] for item in package["items"]] == ["电力系统复检", "冷却系统复检"]
        assert all(item["收件状态"] == ITEM_STATUS_AWAITING for item in package["items"])
        # 多选结果落库：所选检验逐条已确认并记住归属批次
        for inspection_id in (vessel_package["electric_inspection"],
                              vessel_package["cooling_inspection"]):
            inspection = store.find("inspection", inspection_id)
            assert inspection["status"] == "已确认"
            assert inspection["evidence_package_id"] == package["id"]

    def test_empty_selection_rejected(self):
        pkg, message = service_for("inspection_package").create_from_inspections([])
        assert pkg is None
        assert "至少勾选" in message

    def test_nonexistent_inspection_rejected(self):
        pkg, message = service_for("inspection_package").create_from_inspections([999999])
        assert pkg is None
        assert "不存在" in message

    def test_cross_vessel_selection_rejected(self, vessel_package):
        insp = service_for("inspection")
        same_vessel, _ = insp.create_entry(
            {"船舶编号": vessel_package["vessel"], "检验类型": "舵机复检", "检验机构": "X"})
        other, _ = insp.create_entry(
            {"船舶编号": "V-OTHER-SHIP", "检验类型": "其他复检", "检验机构": "X"})
        pkg, message = service_for("inspection_package").create_from_inspections(
            [same_vessel["id"], other["id"]])
        assert pkg is None
        assert "同一船舶" in message

    def test_inspection_cannot_join_two_packages(self, vessel_package):
        pkg, message = service_for("inspection_package").create_from_inspections(
            [vessel_package["electric_inspection"]])
        assert pkg is None
        assert "已归入复检包" in message

    def test_duplicate_ids_collapsed(self):
        insp = service_for("inspection")
        row, _ = insp.create_entry(
            {"船舶编号": "V-DUP", "检验类型": "单项复检", "检验机构": "X"})
        package, _ = service_for("inspection_package").create_from_inspections(
            [row["id"], row["id"]])
        assert package is not None
        assert len(package["items"]) == 1


class TestPackageItemIntake:
    def test_receive_electric_original_first(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        package, message = pkg_svc.item_action(
            vessel_package["package_id"], vessel_package["electric_item"],
            "接收原件", evidence_name="电力原件.pdf")
        assert package is not None, message
        item = package["items"][0]
        assert item["收件状态"] == ITEM_STATUS_RECEIVED
        assert item["证据名称"] == "电力原件.pdf"
        assert item["收件记录"][-1]["动作"] == "接收原件"
        # 部分收件时复检包处于处理中
        assert package["status"] == PACKAGE_STATUS_PROCESSING

    def test_mark_cooling_wait_new_keeps_receipt_fact(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件")
        package, message = pkg_svc.item_action(
            vessel_package["package_id"], vessel_package["cooling_item"],
            "标记等新件", remark="冷却证明迟到")
        assert package is not None, message
        cooling = package["items"][1]
        assert cooling["收件状态"] == ITEM_STATUS_WAIT_NEW
        # 标记等新件本身也是一条收件事实记录
        assert cooling["收件记录"][-1]["动作"] == "标记等新件"
        assert package["abnormal"] is True

    def test_wait_new_cannot_receive_old_proof(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["cooling_item"], "标记等新件")
        result, message = pkg_svc.item_action(
            vessel_package["package_id"], vessel_package["cooling_item"], "接收原件")
        assert result is None
        assert "等新件" in message

    def test_duplicate_receive_blocked(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件")
        result, message = pkg_svc.item_action(
            vessel_package["package_id"], vessel_package["electric_item"], "接收原件")
        assert result is None
        assert "重复接收" in message

    def test_sign_new_cooling_proof_after_resubmission(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["cooling_item"], "标记等新件")
        package, message = pkg_svc.item_action(
            vessel_package["package_id"], vessel_package["cooling_item"],
            "签收新件", evidence_name="冷却新证明.pdf")
        assert package is not None, message
        cooling = package["items"][1]
        assert cooling["收件状态"] == ITEM_STATUS_NEW_RECEIVED
        assert cooling["证据名称"] == "冷却新证明.pdf"
        # 旧证明的收件事实保留：等新件记录仍在
        actions = [record["动作"] for record in cooling["收件记录"]]
        assert actions == ["标记等新件", "签收新件"]
        # 全部分项取得收件事实 → 待签名
        assert package["status"] == PACKAGE_STATUS_READY

    def test_sign_new_requires_wait_new_state(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        result, message = pkg_svc.item_action(
            vessel_package["package_id"], vessel_package["electric_item"], "签收新件")
        assert result is None
        assert "等新件" in message

    def test_unknown_item_action_rejected(self, vessel_package):
        result, message = service_for("inspection_package").item_action(
            vessel_package["package_id"], vessel_package["electric_item"], "删除分项")
        assert result is None
        assert "不属于" in message


class TestPackageSigning:
    def test_sign_blocked_while_item_waiting_new(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["cooling_item"], "标记等新件")
        result, message = pkg_svc.sign_package(vessel_package["package_id"])
        assert result is None
        assert "不能出具正式签名" in message
        # 等待签名期间收件事实各自保留
        package = store.find("inspection_package", vessel_package["package_id"])
        assert package["items"][0]["收件状态"] == ITEM_STATUS_RECEIVED
        assert package["items"][1]["收件状态"] == ITEM_STATUS_WAIT_NEW

    def test_sign_succeeds_when_all_items_received(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["cooling_item"], "标记等新件")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["cooling_item"], "签收新件",
                            evidence_name="冷却新证明.pdf")
        package, message = pkg_svc.sign_package(vessel_package["package_id"])
        assert package is not None, message
        assert package["status"] == PACKAGE_STATUS_SIGNED
        assert package["签名时间"]

    def test_signed_package_freezes_items(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件")
        # 冷却直接接收原件后签名
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["cooling_item"], "接收原件")
        pkg_svc.sign_package(vessel_package["package_id"])
        result, message = pkg_svc.item_action(
            vessel_package["package_id"], vessel_package["electric_item"], "接收原件")
        assert result is None
        assert "正式签名" in message
        result, message = pkg_svc.sign_package(vessel_package["package_id"])
        assert result is None
        assert "重复签名" in message


class TestMaintenanceVerification:
    def _prepare_electric_only(self, vessel_package):
        """电力原件已收件、冷却等新件的中途状态。"""
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件",
                            evidence_name="电力原件.pdf")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["cooling_item"], "标记等新件")

    def test_cooling_item_not_qualified_while_waiting_new(self, vessel_package):
        self._prepare_electric_only(vessel_package)
        maint = service_for("maintenance")
        maintenance_id = _create_maintenance(vessel_package["vessel"], "冷却系统复检")
        result, message = maint.run_action(
            maintenance_id, "申请验收",
            {"evidence_package_id": vessel_package["package_id"],
             "evidence_item_id": vessel_package["cooling_item"]})
        assert result is None
        assert "不具备保养核验资格" in message
        # 申请被驳回，保养单保留草稿待办
        assert store.find("maintenance", maintenance_id)["status"] == "草稿"

    def test_electric_verification_proceeds_with_cooling_pending(self, vessel_package):
        """电力凭据齐备即可核验，不因同包冷却待新件而挂起；待办按分项保留。"""
        self._prepare_electric_only(vessel_package)
        maint = service_for("maintenance")
        maintenance_id = _create_maintenance(vessel_package["vessel"], "电力系统复检")
        entry, message = maint.run_action(
            maintenance_id, "申请验收",
            {"evidence_package_id": vessel_package["package_id"],
             "evidence_item_id": vessel_package["electric_item"]})
        assert entry is not None, message
        assert entry["status"] == "待核验"
        entry, message = maint.run_action(maintenance_id, "核验保养")
        assert entry is not None, message
        assert entry["status"] == "已核验"
        assert "核验凭据" in entry
        assert vessel_package["package_id"] and "电力系统复检" in entry["核验凭据"]

    def test_same_item_signature_grants_single_qualification(self, vessel_package):
        self._prepare_electric_only(vessel_package)
        maint = service_for("maintenance")
        first = _create_maintenance(vessel_package["vessel"], "电力系统复检")
        maint.run_action(first, "申请验收",
                         {"evidence_package_id": vessel_package["package_id"],
                          "evidence_item_id": vessel_package["electric_item"]})
        entry, message = maint.run_action(first, "核验保养")
        assert entry is not None, message

        second = _create_maintenance(vessel_package["vessel"], "电力系统复检")
        # 申请阶段允许先绑定（等待当日核验请求返回）
        entry, message = maint.run_action(
            second, "申请验收",
            {"evidence_package_id": vessel_package["package_id"],
             "evidence_item_id": vessel_package["electric_item"]})
        assert entry is not None, message
        # 真正核验时发现签名已被消费
        entry, message = maint.run_action(second, "核验保养")
        assert entry is None
        assert "一次保养核验资格" in message
        # 第二笔保留待办
        assert store.find("maintenance", second)["status"] == "待核验"
        # 复检包分项记录了取用事实
        package = store.find("inspection_package", vessel_package["package_id"])
        assert package["items"][0]["consumed_by"] == first

    def test_verification_without_package_rejected(self, vessel_package):
        maint = service_for("maintenance")
        maintenance_id = _create_maintenance(vessel_package["vessel"], "电力系统复检")
        entry, message = maint.run_action(maintenance_id, "核验保养")
        assert entry is None
        assert "关联检验证据批次" in message

    def test_apply_requires_valid_package_and_item(self, vessel_package):
        maint = service_for("maintenance")
        maintenance_id = _create_maintenance(vessel_package["vessel"], "电力系统复检")
        entry, message = maint.run_action(maintenance_id, "申请验收", {})
        assert entry is None
        assert "必须选择" in message
        entry, message = maint.run_action(
            maintenance_id, "申请验收",
            {"evidence_package_id": vessel_package["package_id"], "evidence_item_id": 99})
        assert entry is None
        assert "没有分项" in message

    def test_cross_vessel_package_rejected(self, vessel_package):
        maint = service_for("maintenance")
        maintenance_id = _create_maintenance("V-OTHER-VESSEL-X", "电力系统复检")
        entry, message = maint.run_action(
            maintenance_id, "申请验收",
            {"evidence_package_id": vessel_package["package_id"],
             "evidence_item_id": vessel_package["electric_item"]})
        assert entry is None
        assert "同一船舶" in message

    def test_cooling_verifiable_after_new_proof_signed(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["cooling_item"], "标记等新件")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["cooling_item"], "签收新件",
                            evidence_name="冷却新证明.pdf")
        maint = service_for("maintenance")
        maintenance_id = _create_maintenance(vessel_package["vessel"], "冷却系统复检")
        maint.run_action(maintenance_id, "申请验收",
                         {"evidence_package_id": vessel_package["package_id"],
                          "evidence_item_id": vessel_package["cooling_item"]})
        entry, message = maint.run_action(maintenance_id, "核验保养")
        assert entry is not None, message
        assert entry["status"] == "已核验"
        assert "冷却新证明.pdf" in entry["核验凭据"]


class TestHistoricalMaintenance:
    def test_historical_verified_record_can_check_original(self):
        # 种子数据 id=3 是以旧证办理的已核验历史保养，没有批次关联
        historical = store.find("maintenance", 3)
        assert historical["status"] == "已核验"
        assert not historical.get("evidence_package_id")
        entry, message = service_for("maintenance").run_action(historical["id"], "核对原件")
        assert entry is not None
        assert "历史保养" in message

    def test_pending_record_without_package_cannot_check_original(self, vessel_package):
        maintenance_id = _create_maintenance(vessel_package["vessel"], "电力系统复检")
        entry, message = service_for("maintenance").run_action(maintenance_id, "核对原件")
        assert entry is None
        assert "关联检验证据批次" in message

    def test_apply_blocked_after_verification(self, vessel_package):
        """已核验保养单不能再申请验收回退状态。"""
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件")
        maint = service_for("maintenance")
        maintenance_id = _create_maintenance(vessel_package["vessel"], "电力系统复检")
        maint.run_action(maintenance_id, "申请验收",
                         {"evidence_package_id": vessel_package["package_id"],
                          "evidence_item_id": vessel_package["electric_item"]})
        entry, message = maint.run_action(maintenance_id, "核验保养")
        assert entry is not None, message
        entry, message = maint.run_action(
            maintenance_id, "申请验收",
            {"evidence_package_id": vessel_package["package_id"],
             "evidence_item_id": vessel_package["electric_item"]})
        assert entry is None
        assert "只有草稿状态" in message

    def test_double_verification_blocked(self, vessel_package):
        pkg_svc = service_for("inspection_package")
        pkg_svc.item_action(vessel_package["package_id"],
                            vessel_package["electric_item"], "接收原件")
        maint = service_for("maintenance")
        maintenance_id = _create_maintenance(vessel_package["vessel"], "电力系统复检")
        maint.run_action(maintenance_id, "申请验收",
                         {"evidence_package_id": vessel_package["package_id"],
                          "evidence_item_id": vessel_package["electric_item"]})
        entry, _ = maint.run_action(maintenance_id, "核验保养")
        assert entry is not None
        entry, message = maint.run_action(maintenance_id, "核验保养")
        assert entry is None
        assert "不能重复核验" in message
