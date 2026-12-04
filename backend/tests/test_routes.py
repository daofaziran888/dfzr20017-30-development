"""API路由集成测试：验证所有HTTP接口正常工作。"""
from __future__ import annotations

import pytest


@pytest.fixture
def client(reset_store):
    """创建测试客户端（在store初始化之后）。"""
    from app.main import app as fastapi_app
    from fastapi.testclient import TestClient
    return TestClient(fastapi_app)


def test_health_check(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True


def test_overview(client):
    response = client.get("/api/overview")
    assert response.status_code == 200
    data = response.json()
    assert "cards" in data
    assert "modules" in data


def test_create_and_list(client):
    response = client.post("/api/heritage_item", json={
        "values": {"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"}
    })
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True

    response = client.get("/api/heritage_item")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] > 0


def test_create_missing_fields(client):
    response = client.post("/api/heritage_item", json={
        "values": {"项目名称": "测试"}
    })
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is False


def test_run_action(client):
    response = client.post("/api/heritage_item", json={
        "values": {"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"}
    })
    eid = response.json()["entry"]["id"]

    response = client.post(f"/api/heritage_item/{eid}/actions", json={"action": "提交确认"})
    assert response.status_code == 200
    assert response.json()["ok"] is True

    response = client.post(f"/api/heritage_item/{eid}/actions", json={"action": "录入项目"})
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_invalid_module(client):
    response = client.get("/api/nonexistent")
    assert response.status_code == 404


def test_export_csv(client):
    response = client.get("/api/heritage_item/export")
    assert response.status_code == 200
    assert "text/csv" in response.headers.get("content-type", "")


def test_get_entry(client):
    response = client.post("/api/heritage_item", json={
        "values": {"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"}
    })
    eid = response.json()["entry"]["id"]

    response = client.get(f"/api/heritage_item/{eid}")
    assert response.status_code == 200
    assert response.json()["项目名称"] == "苏绣"


# ---- 跨模块API测试 ----

def test_business_heritage_items(client):
    h_resp = client.post("/api/heritage_item", json={
        "values": {"项目名称": "剪纸", "所属类别": "传统美术", "申报地区": "河北省"}
    })
    eid = h_resp.json()["entry"]["id"]
    client.post(f"/api/heritage_item/{eid}/actions", json={"action": "录入项目"})

    response = client.get("/api/business/heritage-items")
    assert response.status_code == 200
    items = response.json()
    assert "剪纸" in items


def test_business_training_quota(client):
    h_resp = client.post("/api/heritage_item", json={
        "values": {"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"}
    })
    eid = h_resp.json()["entry"]["id"]
    client.post(f"/api/heritage_item/{eid}/actions", json={"action": "录入项目"})

    i_resp = client.post("/api/inheritor", json={
        "values": {"姓名": "李秀兰", "代表技艺": "苏绣", "传承谱系": "第四代", "认定级别": "县级"}
    })
    iid = i_resp.json()["entry"]["id"]
    client.post(f"/api/inheritor/{iid}/actions", json={"action": "认定传承人"})

    response = client.get("/api/business/training-quota?master=李秀兰")
    assert response.status_code == 200
    data = response.json()
    assert data["quota"] == 2


def test_business_funding_priority(client):
    h_resp = client.post("/api/heritage_item", json={
        "values": {"项目名称": "皮影戏", "所属类别": "传统戏剧", "申报地区": "陕西省"}
    })
    eid = h_resp.json()["entry"]["id"]
    client.post(f"/api/heritage_item/{eid}/actions", json={"action": "录入项目"})

    e_resp = client.post("/api/endangerment", json={
        "values": {"评估项目": "皮影戏", "濒危等级": "严重濒危", "评估依据": "仅存2人", "评估日期": "2026-01-01"}
    })
    eid2 = e_resp.json()["entry"]["id"]
    client.post(f"/api/endangerment/{eid2}/actions", json={"action": "评定等级"})

    response = client.get("/api/business/funding-priority?project=皮影戏")
    assert response.status_code == 200
    data = response.json()
    assert data["priority"] == "高"
    assert data["recommended_funding"] == 500000


def test_business_aggregate(client):
    response = client.get("/api/business/aggregate/2026")
    assert response.status_code == 200
    data = response.json()
    assert data["report_year"] == "2026"
    assert "module_summary" in data


def test_funding_with_endangerment_flow(client):
    """完整工作流：非遗项目 -> 濒危评估 -> 专项经费"""
    h_resp = client.post("/api/heritage_item", json={
        "values": {"项目名称": "皮影戏", "所属类别": "传统戏剧", "申报地区": "陕西省"}
    })
    eid = h_resp.json()["entry"]["id"]
    client.post(f"/api/heritage_item/{eid}/actions", json={"action": "录入项目"})

    e_resp = client.post("/api/endangerment", json={
        "values": {"评估项目": "皮影戏", "濒危等级": "严重濒危", "评估依据": "仅存2人", "评估日期": "2026-01-01"}
    })
    eeid = e_resp.json()["entry"]["id"]
    client.post(f"/api/endangerment/{eeid}/actions", json={"action": "评定等级"})

    resp = client.post("/api/funding", json={
        "values": {"拨款项目": "皮影戏", "拨付金额": 200000, "用途说明": "抢救性保护", "拨付日期": "2026-02-01"}
    })
    assert resp.json()["ok"] is True
    entry = resp.json()["entry"]
    assert "低于建议" in entry.get("备注说明", "")


def test_heritage_skill_training_flow(client):
    """完整工作流：非遗项目 -> 传承人 -> 技艺实录 -> 授徒"""
    h_resp = client.post("/api/heritage_item", json={
        "values": {"项目名称": "苏绣", "所属类别": "传统美术", "申报地区": "江苏省"}
    })
    hid = h_resp.json()["entry"]["id"]
    client.post(f"/api/heritage_item/{hid}/actions", json={"action": "录入项目"})

    i_resp = client.post("/api/inheritor", json={
        "values": {"姓名": "李秀兰", "代表技艺": "苏绣", "传承谱系": "第四代", "认定级别": "省级"}
    })
    iid = i_resp.json()["entry"]["id"]
    client.post(f"/api/inheritor/{iid}/actions", json={"action": "认定传承人"})

    s_resp = client.post("/api/skill_record", json={
        "values": {"关联项目": "苏绣", "记录日期": "2026-01-15", "记录形式": "视频录像", "存储位置": "/videos/suxiu.mp4"}
    })
    assert s_resp.json()["ok"] is True

    t_resp = client.post("/api/training", json={
        "values": {"师傅姓名": "李秀兰", "徒弟姓名": "学徒A", "传授技艺": "苏绣", "学习周期": "3年"}
    })
    assert t_resp.json()["ok"] is True


# ---- 谱系代录说明 API ----

def _pending_inheritor(client, **overrides):
    values = {
        "姓名": "李秀兰", "代表技艺": "苏绣", "谱系材料状态": "材料待核",
        "缺证原因": "仅有老艺人口述线索，书面谱系尚未找到",
        "代录者": "王记录", "代录授权项目": "苏绣", "代录授权地点": "苏州镇湖",
        "认定级别": "省级",
    }
    values.update(overrides)
    response = client.post("/api/inheritor", json={"values": values})
    assert response.json()["ok"] is True, response.json()
    return response.json()["entry"]


def test_lineage_pending_cannot_be_confirmed_via_api(client):
    entry = _pending_inheritor(client)
    response = client.post(f"/api/inheritor/{entry['id']}/actions", json={"action": "认定传承人"})
    assert response.json()["ok"] is False
    assert "尚无材料" in response.json()["message"]


def test_lineage_no_material_and_no_lineage_distinct_via_api(client):
    no_material = client.post("/api/inheritor", json={
        "values": {"姓名": "甲", "代表技艺": "剪纸", "谱系材料状态": "尚无材料"}
    }).json()["entry"]
    assert no_material["谱系材料状态"] == "尚无材料"

    no_lineage = client.post("/api/inheritor", json={
        "values": {"姓名": "乙", "代表技艺": "剪纸", "谱系材料状态": "明确不存在师承"}
    }).json()["entry"]
    assert no_lineage["谱系材料状态"] == "明确不存在师承"
    response = client.post(f"/api/inheritor/{no_lineage['id']}/actions", json={"action": "认定传承人"})
    assert response.json()["ok"] is True


def test_lineage_voucher_handoff_then_playable_catalog(client):
    inheritor = _pending_inheritor(client)
    ref = inheritor["代录编号"]
    handoff = client.post("/api/skill_record", json={
        "values": {
            "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "口述代录",
            "记录地点": "苏州镇湖", "原件编号": "ORIG-001", "代录编号": ref,
            "载体类型": "现场交接凭证", "传承人姓名": "李秀兰", "代录者": "王记录",
        }
    }).json()["entry"]

    status = client.get("/api/business/skill-record/original-status",
                        params={"original": "ORIG-001"}).json()
    assert status["voucher_only"] is True
    assert status["playable"] is False
    assert "现场交接凭证" in status["message"]

    # 凭证不能冒充可播放影像
    response = client.post(f"/api/skill_record/{handoff['id']}/actions", json={"action": "上传记录"})
    assert response.json()["ok"] is False

    # 同一原件再提交编目：复用既有登记，不重复入档
    cataloged = client.post("/api/skill_record", json={
        "values": {
            "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "影像编目",
            "存储位置": "/media/orig-001.mp4", "记录地点": "苏州镇湖",
            "原件编号": "ORIG-001", "代录编号": ref,
            "载体类型": "可播放影像", "传承人姓名": "李秀兰", "代录者": "王记录",
        }
    }).json()["entry"]
    assert cataloged["id"] == handoff["id"]

    response = client.post(f"/api/skill_record/{cataloged['id']}/actions", json={"action": "上传记录"})
    assert response.json()["ok"] is True

    status = client.get("/api/business/skill-record/original-status",
                        params={"original": "ORIG-001"}).json()
    assert status["archived"] is True
    assert status["playable"] is True

    # 传承人关联原件后复核：服务端校验入档事实与批准范围
    client.post(f"/api/inheritor/{inheritor['id']}/actions", json={"action": "授权代录"})
    response = client.post(f"/api/inheritor/{inheritor['id']}/actions", json={"action": "谱系复核"})
    assert response.json()["ok"] is True
    assert "可用" in response.json()["entry"]["谱系复核结论"]


def test_lineage_scope_borrow_blocked_via_api(client):
    author = _pending_inheritor(client, 姓名="李秀兰")
    other = _pending_inheritor(client, 姓名="另一人", 代录者="另一代录者")
    response = client.post("/api/skill_record", json={
        "values": {
            "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "口述代录",
            "记录地点": "苏州镇湖", "原件编号": "ORIG-002", "代录编号": author["代录编号"],
            "载体类型": "现场交接凭证", "传承人姓名": "另一人", "代录者": "另一代录者",
        }
    })
    assert response.json()["ok"] is False
    assert "原件来处" in response.json()["message"]


def test_lineage_written_supplement_via_api(client):
    inheritor = _pending_inheritor(client)
    response = client.post(f"/api/inheritor/{inheritor['id']}/actions", json={"action": "书面补证办结"})
    assert response.json()["ok"] is True
    assert response.json()["entry"]["代录状态"] == "已关闭"

    response = client.post(f"/api/inheritor/{inheritor['id']}/actions", json={"action": "认定传承人"})
    assert response.json()["ok"] is True
    assert response.json()["entry"]["status"] == "已确认"

    response = client.post(f"/api/inheritor/{inheritor['id']}/actions", json={"action": "按原件补办"})
    assert response.json()["ok"] is False
    assert "保持原样" in response.json()["message"]