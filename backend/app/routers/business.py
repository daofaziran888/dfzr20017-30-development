"""跨模块业务接口：提供模块间关联查询和工作流数据。"""
from __future__ import annotations

from fastapi import APIRouter

from app.business import (
    aggregate_annual_data,
    calculate_funding_priority,
    count_master_trainings,
    get_endangerment_level,
    get_inheritor_names,
    get_heritage_item_names,
    get_restoration_recommendations,
    get_training_quota,
    get_workshop_names,
    get_document_titles,
)
from app.services.skill_record import skill_record_original_status

router = APIRouter(prefix="/api/business", tags=["跨模块业务"])


@router.get("/heritage-items")
def list_heritage_items() -> list[str]:
    """已确认的非遗项目名称列表，供传承人、技艺实录等模块引用。"""
    return get_heritage_item_names()


@router.get("/inheritors")
def list_inheritors() -> list[str]:
    """已确认的传承人姓名列表，供授徒、展演等模块引用。"""
    return get_inheritor_names()


@router.get("/workshops")
def list_workshops() -> list[str]:
    """已确认传习所名称列表。"""
    return get_workshop_names()


@router.get("/document-titles")
def list_document_titles() -> list[str]:
    """已确认文献档案标题列表。"""
    return get_document_titles()


@router.get("/funding-priority")
def funding_priority(project: str) -> dict:
    """根据项目名称查询拨款优先级和建议金额。"""
    return calculate_funding_priority(project)


@router.get("/endanger-level")
def endanger_level(project: str) -> dict:
    """查询项目的濒危等级。"""
    level = get_endangerment_level(project)
    return {"project": project, "endanger_level": level or "未评估"}


@router.get("/training-quota")
def training_quota(master: str) -> dict:
    """查询传承人的授徒名额上限和已用名额。"""
    quota = get_training_quota(master)
    used = count_master_trainings(master)
    return {"master": master, "quota": quota, "used": used, "remaining": max(0, quota - used)}


@router.get("/restoration-recommendations")
def restoration_recommendations() -> list[dict]:
    """从田野调查中提取的修复建议列表。"""
    return get_restoration_recommendations()


@router.get("/aggregate/{year}")
def aggregate_report(year: str) -> dict:
    """聚合所有模块数据，用于生成年度报告。"""
    return aggregate_annual_data(year)


@router.get("/skill-record/original-status")
def skill_record_original_status_route(original: str) -> dict:
    """技艺实录工作台：如实查原件是否已入档、是否真能播放。"""
    status = skill_record_original_status(original)
    return {
        "original": status["original"],
        "exists": status["exists"],
        "archived": status["archived"],
        "playable": status["playable"],
        "voucher_only": status["voucher_only"],
        "message": (
            "原件已入档且形成可播放影像" if status["playable"]
            else "现场交接凭证不能冒充已经可播放的影像" if status["voucher_only"]
            else "尚未形成可播放影像" if status["exists"]
            else "尚无材料：未找到该原件"
        ),
    }