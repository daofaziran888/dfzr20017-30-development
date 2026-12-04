"""谱系代录说明与原件入档的业务流程测试。"""
from __future__ import annotations

import pytest


def _make_pending_inheritor(**overrides):
    from app.services.inheritor import InheritorService

    svc = InheritorService()
    values = {
        "姓名": "李秀兰",
        "代表技艺": "苏绣",
        "认定级别": "省级",
        "谱系材料状态": "材料待核",
        "缺证原因": "仅有老艺人口述线索，书面谱系尚未找到",
        "代录者": "王记录",
        "代录授权项目": "苏绣",
        "代录授权地点": "苏州镇湖",
    }
    values.update(overrides)
    entry, missing = svc.create_entry(values)
    assert entry is not None, missing
    return svc, entry


def _handoff_original(original="ORIG-001", note_ref="DL-0001", **overrides):
    from app.services.skill_record import SkillRecordService

    svc = SkillRecordService()
    values = {
        "关联项目": "苏绣",
        "记录日期": "2026-03-01",
        "记录形式": "口述代录",
        "记录地点": "苏州镇湖",
        "原件编号": original,
        "代录编号": note_ref,
        "载体类型": "现场交接凭证",
        "传承人姓名": "李秀兰",
        "代录者": "王记录",
    }
    values.update(overrides)
    entry, missing = svc.create_entry(values)
    assert entry is not None, missing
    return svc, entry


def _catalog_original(svc, entry, **overrides):
    values = {
        "关联项目": "苏绣",
        "记录日期": "2026-03-01",
        "记录形式": "影像编目",
        "存储位置": "/media/oral/ORIG-001.mp4",
        "记录地点": "苏州镇湖",
        "原件编号": entry["原件编号"],
        "代录编号": entry["代录编号"],
        "载体类型": "可播放影像",
        "传承人姓名": "李秀兰",
        "代录者": "王记录",
    }
    values.update(overrides)
    return svc.create_entry(values)


# ---- 登记与状态区分 ----

def test_pending_lineage_kept_without_fabricating_lineage():
    svc, entry = _make_pending_inheritor()
    assert entry["谱系材料状态"] == "材料待核"
    assert entry.get("传承谱系") in (None, "")  # 不伪造师承
    assert entry["代录编号"]
    assert entry["书面补证状态"] == "未提交"
    assert entry["代录状态"] == "开放"


def test_pending_lineage_requires_reason_and_proxy():
    from app.services.inheritor import InheritorService

    svc = InheritorService()
    entry, missing = svc.create_entry({
        "姓名": "张三", "代表技艺": "剪纸", "认定级别": "县级",
        "谱系材料状态": "材料待核",
    })
    assert entry is None
    assert "缺证原因" in missing


def test_no_material_and_pending_and_no_lineage_are_distinct():
    from app.services.inheritor import InheritorService

    svc = InheritorService()
    # 普通登记未选择材料状态、也没有谱系时，仍按原规则要求传承谱系。
    blocked, missing = svc.create_entry({"姓名": "甲", "代表技艺": "剪纸"})
    assert blocked is None
    assert missing == ["传承谱系"]

    no_material, _ = svc.create_entry({
        "姓名": "甲", "代表技艺": "剪纸", "谱系材料状态": "尚无材料",
    })
    assert no_material["谱系材料状态"] == "尚无材料"
    assert no_material.get("传承谱系") in (None, "")

    no_lineage, _ = svc.create_entry({
        "姓名": "乙", "代表技艺": "剪纸", "谱系材料状态": "明确不存在师承",
    })
    assert no_lineage["谱系材料状态"] == "明确不存在师承"
    assert no_lineage.get("传承谱系") in (None, "")

    pending_svc, pending = _make_pending_inheritor(姓名="丙", 代录者="记录员")
    assert pending["谱系材料状态"] == "材料待核"
    assert ("甲", "乙", "丙") == ("甲", "乙", "丙")
    assert no_material["谱系材料状态"] != pending["谱系材料状态"]


# ---- 待核不能直接变成已确认 ----

def test_pending_without_evidence_cannot_be_confirmed():
    svc, entry = _make_pending_inheritor()
    result, message = svc.run_action(entry["id"], "认定传承人")
    assert result is None
    assert "尚无材料" in message


def test_no_lineage_declaration_can_be_confirmed_without_fake_lineage():
    from app.services.inheritor import InheritorService

    svc = InheritorService()
    entry, _ = svc.create_entry({
        "姓名": "赵六", "代表技艺": "剪纸", "谱系材料状态": "明确不存在师承",
    })
    result, _ = svc.run_action(entry["id"], "认定传承人")
    assert result is not None
    assert result["status"] == "已确认"
    assert result.get("传承谱系") in (None, "")


# ---- 现场交接凭证与入档 ----

def test_handoff_then_voucher_cannot_pass_as_playable():
    _, inheritor = _make_pending_inheritor(姓名="李秀兰", 代录授权地点="苏州镇湖")
    sk, record = _handoff_original(note_ref=inheritor["代录编号"])
    assert record["载体类型"] == "现场交接凭证"

    result, message = sk.run_action(record["id"], "上传记录")
    assert result is None
    assert "现场交接凭证" in message

    from app.services.inheritor import InheritorService
    svc = InheritorService()
    inheritor["关联原件编号"] = record["原件编号"]
    result, message = svc.run_action(inheritor["id"], "谱系复核")
    assert result is not None
    assert "失败" in result["谱系复核结论"]
    assert "不能冒充" in result["谱系复核结论"]


def test_original_cataloging_completes_evidence():
    from app.services.inheritor import InheritorService

    _, inheritor = _make_pending_inheritor()
    sk, record = _handoff_original(note_ref=inheritor["代录编号"])

    dup_holder, _ = _catalog_original(sk, record)
    assert dup_holder["id"] == record["id"]  # 不重复入档，复用既有登记
    assert dup_holder["存储位置"] == "/media/oral/ORIG-001.mp4"
    assert dup_holder["载体类型"] == "可播放影像"

    result, message = sk.run_action(record["id"], "上传记录")
    assert result is not None
    assert result["status"] == "已确认"

    svc = InheritorService()
    inheritor["关联原件编号"] = record["原件编号"]
    result, message = svc.run_action(inheritor["id"], "谱系复核")
    assert result is not None
    assert "可用" in result["谱系复核结论"]
    assert result["谱系材料状态"] == "口述线索已复核"


def test_catalog_submission_twice_does_not_duplicate_archive():
    from app.services.inheritor import InheritorService
    from app.services.skill_record import SkillRecordService

    isvc = InheritorService()
    inheritor, _ = isvc.create_entry({
        "姓名": "李秀兰", "代表技艺": "苏绣", "谱系材料状态": "材料待核",
        "缺证原因": "仅有口述线索", "代录者": "王记录",
        "代录授权项目": "苏绣", "代录授权地点": "苏州镇湖",
    })
    sk, record = _handoff_original(note_ref=inheritor["代录编号"])
    _catalog_original(sk, record)
    rows_before = len(sk.list_entries()[0])

    again, _ = _catalog_original(sk, record)
    rows_after = len(sk.list_entries()[0])
    assert rows_after == rows_before
    assert again["id"] == record["id"]


def test_scope_blocks_other_person_project_or_location():
    from app.services.inheritor import InheritorService
    from app.services.skill_record import SkillRecordService

    _, inheritor = _make_pending_inheritor()
    for field, value in [
        ("传承人姓名", "另一人"),
        ("关联项目", "另一项目"),
        ("记录地点", "另一地点"),
        ("代录者", "另一代录者"),
    ]:
        svc = SkillRecordService()
        overrides = {field: value}
        # 用不同原件编号，避免撞上已有原件复用逻辑
        entry, missing = svc.create_entry({
            "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "口述代录",
            "记录地点": "苏州镇湖", "原件编号": f"ORIG-X-{field}",
            "代录编号": inheritor["代录编号"], "载体类型": "现场交接凭证",
            "传承人姓名": "李秀兰", "代录者": "王记录", **overrides,
        })
        assert entry is None, field
        assert missing == ["原件来处"]


def test_scope_without_grant_cannot_be_borrowed():
    from app.services.inheritor import InheritorService
    from app.services.skill_record import SkillRecordService

    svc = InheritorService()
    entry, _ = svc.create_entry({
        "姓名": "钱七", "代表技艺": "剪纸", "谱系材料状态": "材料待核",
        "缺证原因": "口述待核", "代录者": "记录员",
        # 未登记授权项目/地点
    })
    sk = SkillRecordService()
    record, missing = sk.create_entry({
        "关联项目": "剪纸", "记录日期": "2026-03-02", "记录形式": "口述代录",
        "记录地点": "某地", "原件编号": "ORIG-Y", "代录编号": entry["代录编号"],
        "载体类型": "现场交接凭证", "传承人姓名": "钱七", "代录者": "记录员",
    })
    assert record is None
    assert missing == ["原件来处"]


# ---- 书面补证 ----

def test_written_supplement_closes_proxy_but_original_still_lookupable():
    from app.services.inheritor import InheritorService

    svc, inheritor = _make_pending_inheritor()
    _, record = _handoff_original(note_ref=inheritor["代录编号"])
    sk = _record_service()
    _catalog_original(sk, record)
    result, _ = sk.run_action(record["id"], "上传记录")
    assert result is not None

    result, message = svc.run_action(inheritor["id"], "书面补证办结")
    assert result is not None
    assert result["书面补证状态"] == "已办结"
    assert result["代录状态"] == "已关闭"

    # 关闭后仍能凭代录编号查到原口述，且认定可用书面材料完成。
    result2, _ = svc.run_action(inheritor["id"], "认定传承人")
    assert result2 is not None
    assert result2["status"] == "已确认"

    from app.business import find_lineage_note, lineage_original_status
    note = find_lineage_note(inheritor["代录编号"])
    assert note is not None
    assert lineage_original_status(record["原件编号"])["playable"] is True


def _record_service():
    from app.services.skill_record import SkillRecordService
    return SkillRecordService()


def test_written_supplement_cannot_be_replaced_by_unverified_oral():
    """书面补证已办结时，未编目的口述不能反过来替代书面材料。"""
    from app.services.inheritor import InheritorService

    svc, inheritor = _make_pending_inheritor()
    svc.run_action(inheritor["id"], "书面补证办结")

    result, message = svc.run_action(inheritor["id"], "按原件补办")
    assert result is None
    assert "保持原样" in message

    result, _ = svc.run_action(inheritor["id"], "认定传承人")
    assert result is not None
    assert result["status"] == "已确认"


def test_proxy_resubmission_closed_after_supplement():
    from app.services.skill_record import SkillRecordService

    _, inheritor = _make_pending_inheritor()
    from app.services.inheritor import InheritorService
    svc = InheritorService()
    svc.run_action(inheritor["id"], "书面补证办结")

    sk = SkillRecordService()
    record, missing = sk.create_entry({
        "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "口述代录",
        "记录地点": "苏州镇湖", "原件编号": "ORIG-Z",
        "代录编号": inheritor["代录编号"], "载体类型": "现场交接凭证",
        "传承人姓名": "李秀兰", "代录者": "王记录",
    })
    assert record is None
    assert missing == ["原件来处"]


def test_pre_closure_handoff_can_still_be_cataloged_after_closure():
    """书面补证办结后，仍能查清并完成关闭前已交到现场的原口述。"""
    from app.services.inheritor import InheritorService
    from app.services.skill_record import SkillRecordService

    isvc = InheritorService()
    inheritor, _ = isvc.create_entry({
        "姓名": "李秀兰", "代表技艺": "苏绣", "谱系材料状态": "材料待核",
        "缺证原因": "仅有口述线索", "代录者": "王记录",
        "代录授权项目": "苏绣", "代录授权地点": "苏州镇湖",
    })
    sk = SkillRecordService()
    handoff, _ = sk.create_entry({
        "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "口述代录",
        "记录地点": "苏州镇湖", "原件编号": "ORIG-CLOSED",
        "代录编号": inheritor["代录编号"], "载体类型": "现场交接凭证",
        "传承人姓名": "李秀兰", "代录者": "王记录",
    })
    assert handoff is not None

    isvc.run_action(inheritor["id"], "书面补证办结")

    # 关闭前已到现场的原件：补编目仍不重复入档，且可凭代录编号查到。
    cataloged, _ = sk.create_entry({
        "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "影像编目",
        "存储位置": "/media/orig-closed.mp4", "记录地点": "苏州镇湖",
        "原件编号": "ORIG-CLOSED", "代录编号": inheritor["代录编号"],
        "载体类型": "可播放影像", "传承人姓名": "李秀兰", "代录者": "王记录",
    })
    assert cataloged is not None
    assert cataloged["id"] == handoff["id"]

    from app.business import find_lineage_note, lineage_original_status
    assert find_lineage_note(inheritor["代录编号"]) is not None
    assert lineage_original_status("ORIG-CLOSED")["playable"] is False  # 尚未上传确认


def test_duplicate_submission_from_other_recorder_is_blocked():
    """同一原件后续补编目也须由原代录者、在原范围内提交。"""
    from app.services.inheritor import InheritorService
    from app.services.skill_record import SkillRecordService

    isvc = InheritorService()
    inheritor, _ = isvc.create_entry({
        "姓名": "李秀兰", "代表技艺": "苏绣", "谱系材料状态": "材料待核",
        "缺证原因": "口述", "代录者": "王记录",
        "代录授权项目": "苏绣", "代录授权地点": "苏州镇湖",
    })
    sk = SkillRecordService()
    _, _ = sk.create_entry({
        "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "口述代录",
        "记录地点": "苏州镇湖", "原件编号": "ORIG-HIJACK",
        "代录编号": inheritor["代录编号"], "载体类型": "现场交接凭证",
        "传承人姓名": "李秀兰", "代录者": "王记录",
    })
    entry, missing = sk.create_entry({
        "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "影像编目",
        "存储位置": "/media/hijack.mp4", "记录地点": "苏州镇湖",
        "原件编号": "ORIG-HIJACK", "代录编号": inheritor["代录编号"],
        "载体类型": "可播放影像", "传承人姓名": "李秀兰", "代录者": "另一代录者",
    })
    assert entry is None
    assert missing == ["原件来处"]


def test_review_after_supplement_reports_written_basis_and_history():
    """书面补证办结后，复核以书面材料通过，并仍能查到关闭前到现场的原口述。"""
    from app.services.inheritor import InheritorService
    from app.services.skill_record import SkillRecordService

    isvc = InheritorService()
    inheritor, _ = isvc.create_entry({
        "姓名": "李秀兰", "代表技艺": "苏绣", "谱系材料状态": "材料待核",
        "缺证原因": "仅有口述线索", "代录者": "王记录",
        "代录授权项目": "苏绣", "代录授权地点": "苏州镇湖",
    })
    sk = SkillRecordService()
    handoff, _ = sk.create_entry({
        "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "口述代录",
        "记录地点": "苏州镇湖", "原件编号": "ORIG-HIST",
        "代录编号": inheritor["代录编号"], "载体类型": "现场交接凭证",
        "传承人姓名": "李秀兰", "代录者": "王记录",
    })
    # 编目形成可播放影像（关闭前完成）
    cataloged, _ = sk.create_entry({
        "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "影像编目",
        "存储位置": "/media/orig-hist.mp4", "记录地点": "苏州镇湖",
        "原件编号": "ORIG-HIST", "代录编号": inheritor["代录编号"],
        "载体类型": "可播放影像", "传承人姓名": "李秀兰", "代录者": "王记录",
    })
    sk.run_action(cataloged["id"], "上传记录")

    isvc.run_action(inheritor["id"], "书面补证办结")
    inheritor["关联原件编号"] = "ORIG-HIST"

    result, message = isvc.run_action(inheritor["id"], "谱系复核")
    assert result is not None
    conclusion = result["谱系复核结论"]
    assert "书面补证已办结" in conclusion          # 以书面材料为准
    assert "历史材料回查" in conclusion              # 关闭前原口述仍可查到
    assert result["谱系材料状态"] == "书面补证已确认"

    # 认定也以书面材料通过，不被未核实口述取代。
    result, _ = isvc.run_action(inheritor["id"], "认定传承人")
    assert result is not None
    assert result["status"] == "已确认"


def test_verified_oral_can_support_confirmation_without_faking_lineage():
    """口述原件入档且范围相符时，可支撑认定，但谱系仍只记为已复核。"""
    from app.services.inheritor import InheritorService
    from app.services.skill_record import SkillRecordService

    isvc = InheritorService()
    inheritor, _ = isvc.create_entry({
        "姓名": "李秀兰", "代表技艺": "苏绣", "谱系材料状态": "材料待核",
        "缺证原因": "仅有口述线索", "代录者": "王记录",
        "代录授权项目": "苏绣", "代录授权地点": "苏州镇湖",
    })
    sk = SkillRecordService()
    record, _ = sk.create_entry({
        "关联项目": "苏绣", "记录日期": "2026-03-01", "记录形式": "影像编目",
        "存储位置": "/media/orig.mp4", "记录地点": "苏州镇湖",
        "原件编号": "ORIG-CONFIRM", "代录编号": inheritor["代录编号"],
        "载体类型": "可播放影像", "传承人姓名": "李秀兰", "代录者": "王记录",
    })
    sk.run_action(record["id"], "上传记录")
    inheritor["关联原件编号"] = "ORIG-CONFIRM"

    result, _ = isvc.run_action(inheritor["id"], "认定传承人")
    assert result is not None
    assert result["status"] == "已确认"
    assert result["谱系材料状态"] == "口述线索已复核"
    assert result.get("传承谱系") in (None, "")  # 不伪造师承


def test_recover_by_original_after_failed_review():
    svc, inheritor = _make_pending_inheritor()
    result, message = svc.run_action(inheritor["id"], "按原件补办")
    assert result is None  # 没有原件可查
    assert "无法按原件补办" in message


# ---- 服务端双重校验 ----

def test_review_validates_scope_even_when_archived():
    """代录说明授权项目与传承人代表技艺不一致时，复核仍应失败。"""
    from app.services.inheritor import InheritorService

    svc, inheritor = _make_pending_inheritor()
    _, record = _handoff_original(note_ref=inheritor["代录编号"])
    sk = _record_service()
    _catalog_original(sk, record)
    sk.run_action(record["id"], "上传记录")
    inheritor["关联原件编号"] = record["原件编号"]

    # 模拟登记后代表技艺被改成别的项目：原批准范围不再匹配（须在事务内改写）。
    from app.store import store
    with store.edit("inheritor"):
        row = store.find("inheritor", inheritor["id"])
        row["代表技艺"] = "另一项目"
        inheritor["代表技艺"] = "另一项目"
    result, message = svc.run_action(inheritor["id"], "谱系复核")
    assert result is not None
    assert "失败" in result["谱系复核结论"]
    assert "项目" in result["谱系复核结论"]
