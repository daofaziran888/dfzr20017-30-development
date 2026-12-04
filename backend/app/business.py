"""跨模块业务规则引擎：所有模块间的联动校验、工作流约束和聚合逻辑。"""
from __future__ import annotations

from typing import Any

from app.store import store

# ---- 濒危等级映射 ----
ENDANGER_LEVELS = ["安全", "关注", "濒危", "严重濒危", "已消失"]
ENDANGER_FUNDING_MULTIPLIER = {
    "安全": 1.0,
    "关注": 1.5,
    "濒危": 3.0,
    "严重濒危": 5.0,
    "已消失": 10.0,
}
BASE_FUNDING = 100000  # 基础拨款额度（元）

# ---- 谱系代录说明（待核口述线索的留存与复核） ----
# 谱系材料状态之间必须可区分：尚无材料 / 材料待核 仍属待核，不能直接当作已确认谱系；
# 明确不存在师承是登记人作出的明确声明，既不同于前两种，也不等于补造师承。
LINEAGE_MATERIAL_STATES = [
    "尚无材料",
    "材料待核",
    "明确不存在师承",
    "书面补证已确认",
    "口述线索已复核",
    "谱系已确认",
]
LINEAGE_PENDING_STATES = {"尚无材料", "材料待核"}
LINEAGE_MEDIA_TYPES = ["可播放影像", "现场交接凭证"]


def find_lineage_note(note_ref: str | None) -> dict[str, Any] | None:
    """按代录编号查谱系代录说明；编号关闭后仍可回查。"""
    ref = str(note_ref or "").strip()
    if not ref:
        return None
    return next(
        (r for r in store.rows("inheritor") if str(r.get("代录编号") or "").strip() == ref),
        None,
    )


def lineage_original_records(original_id: str | None) -> list[dict[str, Any]]:
    """按原件编号取技艺实录中未撤回的登记（同一原件可能先有交接凭证、后有可播放影像）。"""
    oid = str(original_id or "").strip()
    if not oid:
        return []
    return [
        r for r in store.rows("skill_record")
        if str(r.get("原件编号") or "").strip() == oid and r.get("status") != "已撤回"
    ]


def _is_voucher(record: dict[str, Any]) -> bool:
    return (
        str(record.get("载体类型") or "").strip() == "现场交接凭证"
        or str(record.get("记录形式") or "").strip() == "现场交接凭证"
    )


def _has_media_storage(record: dict[str, Any]) -> bool:
    return bool(str(record.get("存储位置") or "").strip())


def lineage_original_status(original_id: str | None) -> dict[str, Any]:
    """如实回答“原件是否已入档、是否真能播放”，不把交接凭证当成影像。"""
    records = lineage_original_records(original_id)
    archived = [r for r in records if r.get("status") == "已确认"]
    vouchers = [r for r in records if _is_voucher(r)]
    playable = [
        r for r in archived
        if not _is_voucher(r) and _has_media_storage(r)
    ]
    usable = playable[0] if playable else None
    return {
        "original": str(original_id or "").strip(),
        "exists": bool(records),
        "archived": bool(archived),
        "playable": bool(playable),
        "voucher_only": bool(vouchers) and not playable,
        "records": records,
        "record": usable or (archived[0] if archived else (records[0] if records else None)),
    }


def validate_lineage_scope(note: dict[str, Any], record: dict[str, Any]) -> str | None:
    """校验原件是否落在原批准范围内，阻止跨项目、地点或他人借用待核说明。"""
    checks = [
        ("姓名", "传承人姓名", "传承人"),
        ("代录者", "代录者", "代录者"),
        ("代录授权项目", "关联项目", "项目"),
        ("代录授权地点", "记录地点", "地点"),
    ]
    for note_field, record_field, label in checks:
        expected = str(note.get(note_field) or "").strip()
        actual = str(record.get(record_field) or "").strip()
        if not expected:
            if actual:
                return f"谱系代录说明未登记授权{label}，无法核实原件来处，不能借用"
            continue
        if actual != expected:
            return (
                f"口述原件与谱系代录说明的{label}不一致"
                f"（应为「{expected}」），待核说明不能跨{label}借用"
            )
    return None


def describe_lineage_evidence(original_id: str | None) -> tuple[bool, str, dict[str, Any] | None]:
    """返回（是否可用作复核依据, 失败或可用说明, 可播放原件登记）。"""
    status = lineage_original_status(original_id)
    if status["playable"]:
        return True, "原件已入档且形成可播放影像", status["record"]
    if status["voucher_only"]:
        return False, "现场交接凭证不能冒充已经可播放的影像，原件尚未编目入档", None
    if status["exists"]:
        return False, "原件已交给现场但尚未形成可播放影像，未完成编目入档", None
    return False, "尚无材料：未找到可核实的口述原件", None


# ---- 传承人级别 ----
INHERITOR_LEVELS = ["县级", "市级", "省级", "国家级", "世界级"]
LEVEL_TRAINING_QUOTA = {
    "县级": 2,
    "市级": 5,
    "省级": 10,
    "国家级": 15,
    "世界级": 20,
}


def get_heritage_item_names() -> list[str]:
    """获取所有已确认的非遗项目名称列表，供前端下拉框参考。"""
    rows = store.rows("heritage_item")
    return list({r.get("项目名称", "") for r in rows if r.get("status") == "已确认" and r.get("项目名称")})


def get_confirmed_inheritors() -> list[dict[str, Any]]:
    """获取所有已确认传承人。"""
    return [r for r in store.rows("inheritor") if r.get("status") == "已确认"]


def get_inheritor_names() -> list[str]:
    """获取已确认传承人姓名列表。"""
    return [r.get("姓名", "") for r in get_confirmed_inheritors() if r.get("姓名")]


def get_workshop_names() -> list[str]:
    """获取已确认传习所名称列表。"""
    return [r.get("场所名称", "") for r in store.rows("workshop")
            if r.get("status") == "已确认" and r.get("场所名称")]


def get_document_titles() -> list[str]:
    """获取已确认文献标题列表。"""
    return [r.get("文献标题", "") for r in store.rows("documentation")
            if r.get("status") == "已确认" and r.get("文献标题")]


# ---- 跨模块校验规则 ----

def validate_heritage_item_for_inheritor(project_name: str) -> str | None:
    """传承人认定时：必须关联到已确认的非遗项目。"""
    items = get_heritage_item_names()
    if project_name not in items:
        return f"「{project_name}」未在已确认的非遗项目中找到，请先在非遗项目模块录入并确认该项目"
    return None


def validate_inheritor_for_skill_record(inheritor_name: str) -> str | None:
    """技艺实录时：记录人必须是已确认的传承人。"""
    names = get_inheritor_names()
    if inheritor_name not in names:
        return f"「{inheritor_name}」未在传承人名录中找到，请先在传承人名录模块认定该传承人"
    return None


def validate_inheritor_for_training(master_name: str) -> str | None:
    """授徒登记时：师傅必须是已确认的传承人。"""
    inheritors = get_confirmed_inheritors()
    master = next((r for r in inheritors if r.get("姓名") == master_name), None)
    if not master:
        return f"「{master_name}」未在传承人名录中找到，请先在传承人名录模块认定该传承人"
    return None


def get_training_quota(master_name: str) -> int:
    """根据传承人级别获取授徒名额上限。"""
    inheritors = get_confirmed_inheritors()
    master = next((r for r in inheritors if r.get("姓名") == master_name), None)
    if not master:
        return 0
    level = master.get("认定级别", "县级")
    return LEVEL_TRAINING_QUOTA.get(level, 2)


def count_master_trainings(master_name: str) -> int:
    """统计某传承人当前的授徒记录数。"""
    return sum(1 for r in store.rows("training")
               if r.get("师傅姓名") == master_name and r.get("status") != "已撤回")


def validate_training_quota(master_name: str) -> str | None:
    """检查授徒名额是否已满。"""
    quota = get_training_quota(master_name)
    current = count_master_trainings(master_name)
    if current >= quota:
        return f"「{master_name}」当前授徒名额已满（上限{quota}人），无法继续登记"
    return None


def validate_workshop_for_training(workshop_name: str) -> str | None:
    """授徒登记时：可关联到传习所。"""
    names = get_workshop_names()
    if workshop_name and workshop_name not in names:
        return f"「{workshop_name}」未在已确认传习所中找到"
    return None


def validate_survey_for_endangerment(survey_object: str) -> str | None:
    """濒危评估时：评估对象应在田野调查中有记录。"""
    survey_objects = [r.get("调查对象", "") for r in store.rows("survey")
                      if r.get("status") == "已确认" and r.get("调查对象")]
    if survey_object not in survey_objects:
        return f"「{survey_object}」未在已确认的田野调查中找到，建议先进行田野调查"
    return None


def get_endangerment_level(project_name: str) -> str | None:
    """获取项目的濒危等级。"""
    assessments = [r for r in store.rows("endangerment")
                   if r.get("评估项目") == project_name and r.get("status") == "已确认"]
    if not assessments:
        return None
    levels = [a.get("濒危等级", "") for a in assessments]
    # 返回最高等级
    for level in reversed(ENDANGER_LEVELS):
        if level in levels:
            return level
    return levels[0] if levels else None


def calculate_funding_priority(project_name: str) -> dict[str, Any]:
    """根据濒危等级计算拨款优先级和推荐金额。"""
    level = get_endangerment_level(project_name)
    multiplier = ENDANGER_FUNDING_MULTIPLIER.get(level, 1.0) if level else 1.0
    recommended = BASE_FUNDING * multiplier
    return {
        "project": project_name,
        "endanger_level": level or "未评估",
        "priority": "高" if multiplier >= 3.0 else "中" if multiplier >= 1.5 else "低",
        "recommended_funding": recommended,
        "multiplier": multiplier,
    }


def validate_documentation_for_digital_archive(source_file: str) -> str | None:
    """数字档案提交时：源文件应对应已确认的文献档案。"""
    docs = get_document_titles()
    if source_file and source_file not in docs:
        return f"「{source_file}」未在已确认文献档案中找到，请先在文献档案模块编目入库"
    return None


def validate_documentation_for_restoration(restore_target: str) -> str | None:
    """修复保护时：修复对象应对应已确认的文献条目。"""
    docs = get_document_titles()
    if restore_target and restore_target not in docs:
        return f"「{restore_target}」未在已确认文献档案中找到"
    return None


def get_products_for_cooperation(product_name: str) -> list[dict[str, Any]]:
    """合作交流时：确认关联的文创产品。"""
    return [r for r in store.rows("product_dev")
            if r.get("产品名称") == product_name and r.get("status") == "已确认"]


def get_cooperations_for_rights(cooperation_partner: str) -> list[dict[str, Any]]:
    """知识产权登记时：确认关联的合作协议。"""
    return [r for r in store.rows("cooperation")
            if r.get("合作方") == cooperation_partner and r.get("status") == "已确认"]


# ---- 年度报告聚合 ----

def aggregate_annual_data(year: str) -> dict[str, Any]:
    """聚合所有模块数据生成年度报告概览。"""
    modules = [
        "heritage_item", "inheritor", "skill_record", "workshop",
        "training", "exhibition", "survey", "endangerment", "funding",
        "audit", "documentation", "restoration", "product_dev",
        "festival", "digital_archive", "cooperation", "rights",
    ]
    summary = {}
    total_confirmed = 0
    total_funding = 0.0
    endangered_count = 0

    for mod in modules:
        rows = store.rows(mod)
        confirmed = [r for r in rows if r.get("status") == "已确认"]
        total_confirmed += len(confirmed)
        summary[mod] = {
            "total": len(rows),
            "confirmed": len(confirmed),
            "pending": sum(1 for r in rows if r.get("pending")),
        }

    # 资金统计
    funding_rows = store.rows("funding")
    for r in funding_rows:
        if r.get("status") == "已确认":
            amt = r.get("拨付金额", 0)
            if isinstance(amt, (int, float)):
                total_funding += float(amt)

    # 濒危统计
    endanger_rows = store.rows("endangerment")
    for r in endanger_rows:
        if r.get("status") == "已确认" and r.get("濒危等级") in ("濒危", "严重濒危", "已消失"):
            endangered_count += 1

    return {
        "report_year": year,
        "total_modules": len(modules),
        "total_confirmed_records": total_confirmed,
        "total_funding": total_funding,
        "endangered_items": endangered_count,
        "module_summary": summary,
    }


# ---- 修复触发规则 ----

def check_survey_triggers_restoration(survey_findings: str) -> bool:
    """田野调查发现病害相关内容时，触发修复建议。"""
    triggers = ["病害", "破损", "虫蛀", "霉变", "风化", "褪色", "开裂", "脱落", "腐朽"]
    return any(t in survey_findings for t in triggers)


def get_restoration_recommendations() -> list[dict[str, Any]]:
    """从田野调查中提取需要修复的建议列表。"""
    surveys = [r for r in store.rows("survey")
               if r.get("status") == "已确认"]
    recommendations = []
    for s in surveys:
        findings = s.get("发现内容", "")
        if check_survey_triggers_restoration(findings):
            # 检查是否已有修复记录
            existing = any(
                r.get("修复对象") == s.get("调查对象") and r.get("status") == "已确认"
                for r in store.rows("restoration")
            )
            if not existing:
                recommendations.append({
                    "survey_id": s.get("id"),
                    "target": s.get("调查对象"),
                    "location": s.get("调查地点"),
                    "findings": findings,
                    "suggested_action": "建议启动修复保护",
                })
    return recommendations