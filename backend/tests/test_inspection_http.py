"""HTTP 层冒烟：验证批量确认、复检包收件、签名与保养核验的真实路由。"""
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_full_http_workflow():
    # 1. 登记同船电力、冷却两条检验
    electric = client.post("/api/inspection", json={
        "values": {"船舶编号": "V-HTTP", "检验类型": "电力系统复检", "检验机构": "船级社HTTP"}}).json()
    cooling = client.post("/api/inspection", json={
        "values": {"船舶编号": "V-HTTP", "检验类型": "冷却系统复检", "检验机构": "船级社HTTP"}}).json()
    assert electric["ok"] and cooling["ok"]

    # 2. 按证据批量确认
    batch = client.post("/api/inspection/batch-confirm", json={
        "inspection_ids": [electric["entry"]["id"], cooling["entry"]["id"]]}).json()
    assert batch["ok"], batch["message"]
    package_id = batch["entry"]["id"]

    # 3. 列表能查到复检包
    listing = client.get("/api/inspection_package").json()
    assert any(row["id"] == package_id for row in listing["items"])

    # 4. 电力收原件、冷却等新件
    ok = client.post(f"/api/inspection_package/{package_id}/items/1/actions",
                     json={"action": "接收原件", "evidence_name": "电力原件.pdf"}).json()
    assert ok["ok"], ok["message"]
    waiting = client.post(f"/api/inspection_package/{package_id}/items/2/actions",
                          json={"action": "标记等新件", "remark": "冷却证明迟到"}).json()
    assert waiting["ok"], waiting["message"]

    # 5. 签名被阻止
    sign = client.post(f"/api/inspection_package/{package_id}/sign").json()
    assert not sign["ok"]

    # 6. 保养单申请验收：冷却被驳回，电力通过并核验
    maint = client.post("/api/maintenance", json={
        "values": {"船舶编号": "V-HTTP", "保养项目": "电力系统复检", "保养周期": "季度"}}).json()
    maint_id = maint["entry"]["id"]
    rejected = client.post(f"/api/maintenance/{maint_id}/actions", json={
        "action": "申请验收",
        "values": {"evidence_package_id": package_id, "evidence_item_id": 2}}).json()
    assert not rejected["ok"]
    applied = client.post(f"/api/maintenance/{maint_id}/actions", json={
        "action": "申请验收",
        "values": {"evidence_package_id": package_id, "evidence_item_id": 1}}).json()
    assert applied["ok"], applied["message"]
    verified = client.post(f"/api/maintenance/{maint_id}/actions", json={"action": "核验保养"}).json()
    assert verified["ok"], verified["message"]
    assert verified["entry"]["status"] == "已核验"

    # 7. 新冷却证明补报、签新件、正式签名
    new_proof = client.post(f"/api/inspection_package/{package_id}/items/2/actions",
                            json={"action": "签收新件", "evidence_name": "冷却新证明.pdf"}).json()
    assert new_proof["ok"], new_proof["message"]
    signed = client.post(f"/api/inspection_package/{package_id}/sign").json()
    assert signed["ok"], signed["message"]
    assert signed["entry"]["status"] == "已签名"

    # 8. 通用资源路由仍可读取复检包详情
    detail = client.get(f"/api/inspection_package/{package_id}").json()
    assert len(detail["items"]) == 2
    assert detail["items"][1]["收件状态"] == "新件已收件"

    # 9. 历史保养核对原件
    history = client.post("/api/maintenance/3/actions", json={"action": "核对原件"}).json()
    assert history["ok"]
