"""技艺实录领域服务：记录非遗技艺影像资料，关联传承人和非遗项目。

现场收件环节交来的口述原件先以「现场交接凭证」登记，证明确有来处；
凭证不能冒充可播放影像。原件经编目形成可播放影像后才算入档。
同一件原件重复提交编目时只更新已有登记，不重复入档。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.business import (
    LINEAGE_MEDIA_TYPES,
    find_lineage_note,
    get_heritage_item_names,
    lineage_original_status,
    validate_lineage_scope,
)

MEDIA_FIELDS = ["原件编号", "代录编号", "载体类型", "传承人姓名", "代录者"]


class SkillRecordService(BaseModuleService):
    MODULE = "skill_record"
    ENTITY = "记录影像"
    OPERATION_TERM = "上传记录"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "关联项目", "记录日期", "记录形式", "存储位置", "记录地点",
        *MEDIA_FIELDS, "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["关联项目", "记录日期", "记录形式"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"上传记录": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---- 登记 ----

    def _existing_original(self, original_id: str) -> dict[str, Any] | None:
        """同一件原件的未撤回登记（含现场交接凭证）。"""
        records = [
            r for r in store.rows(self.MODULE)
            if str(r.get("原件编号") or "").strip() == original_id
            and r.get("status") != "已撤回"
        ]
        return records[0] if records else None

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        project_name = values.get("关联项目", "")
        if project_name and project_name not in get_heritage_item_names():
            values["备注说明"] = (values.get("备注说明", "") +
                                   f"[提醒：「{project_name}」未在已确认非遗项目中找到]").strip()

        media_type = str(values.get("载体类型") or "").strip()
        storage = str(values.get("存储位置") or "").strip()
        if media_type and media_type not in LINEAGE_MEDIA_TYPES:
            media_type = "可播放影像" if storage else "现场交接凭证"
        elif not media_type:
            # 未明示载体时按有没有存储位置判断：有存储位置才算可播放影像，否则只是交接凭证。
            media_type = "可播放影像" if storage else "现场交接凭证"
        values["载体类型"] = media_type

        original_id = str(values.get("原件编号") or "").strip()
        if original_id:
            existing = self._existing_original(original_id)
            if existing is not None:
                # 同一件原件再提交编目：不新增入档，只把凭证升级为可播放影像。
                return self._enrich_existing(existing, values)
            # 首次登记的现场原件：必须能说明来处（代录说明须存在且仍在授权范围）。
            note_ref = str(values.get("代录编号") or "").strip()
            note = find_lineage_note(note_ref)
            if note is None:
                return None, ["代录编号"]
            if str(note.get("代录状态") or "") == "已关闭" or str(note.get("书面补证状态") or "") == "已办结":
                return None, ["原件来处"]
            scope_problem = validate_lineage_scope(note, values)
            if scope_problem:
                return None, ["原件来处"]

        return super()._create_entry(values)

    def _enrich_existing(
        self, existing: dict[str, Any], values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str]]:
        """重复提交不重复入档：补全凭证缺失的影像信息，返回既有登记。

        同一件原件的后续编目仍须由原代录说明认可的代录者、在原批准范围内提交，
        否则会有他人借既有凭证补编目入档的漏洞。
        """
        existing_ref = str(existing.get("代录编号") or "").strip()
        incoming_ref = str(values.get("代录编号") or "").strip()
        if existing_ref and incoming_ref and existing_ref != incoming_ref:
            return None, ["原件来处"]

        note = find_lineage_note(existing_ref or incoming_ref)
        if note is None:
            return None, ["代录编号"]
        # 关闭继续代录只挡新的口述；关闭前已交到现场的原件仍可完成编目并回查。
        merged = {**existing, **{k: v for k, v in values.items() if str(v or "").strip()}}
        problem = validate_lineage_scope(note, merged)
        if problem:
            return None, ["原件来处"]

        upgraded = False
        for field in ("存储位置", "记录形式", "载体类型", "代录者", "记录地点", "关联项目"):
            incoming = str(values.get(field) or "").strip()
            if incoming and not str(existing.get(field) or "").strip():
                existing[field] = incoming
                upgraded = True
        storage = str(values.get("存储位置") or "").strip()
        if storage and existing.get("载体类型") != "可播放影像":
            existing["载体类型"] = "可播放影像"
            existing["记录形式"] = values.get("记录形式") or existing.get("记录形式") or "影像编目"
            upgraded = True
        if upgraded:
            existing["备注说明"] = (str(existing.get("备注说明") or "") +
                                     f"[同一件原件已登记，补全编目信息：{existing.get('原件编号')}]").strip()
            existing["pending"] = True
        return existing, []

    # ---- 动作 ----

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action == "上传记录":
            media_type = str(entry.get("载体类型") or "").strip()
            storage = str(entry.get("存储位置") or "").strip()
            if media_type == "现场交接凭证" or (media_type == "" and not storage):
                return None, (
                    "现场交接凭证只能证明原件确有来处，不能冒充已经可播放的影像；"
                    "请先完成编目并填写存储位置"
                )
            if not storage:
                return None, "缺少存储位置，无法确认影像可播放"

            original_id = str(entry.get("原件编号") or "").strip()
            if original_id:
                duplicate = [
                    r for r in store.rows(self.MODULE)
                    if r.get("id") != entry_id
                    and str(r.get("原件编号") or "").strip() == original_id
                    and r.get("status") == "已确认"
                    and str(r.get("载体类型") or "") != "现场交接凭证"
                ]
                if duplicate:
                    # 同一原件已入档：只保留最早一份为入档记录，避免重复入档。
                    entry["status"] = "已撤回"
                    entry["pending"] = False
                    entry["备注说明"] = (str(entry.get("备注说明") or "") +
                                         f"[重复编目：原件「{original_id}」已入档，本次不重复入档]").strip()
                    return entry, f"原件「{original_id}」已入档，本次提交未重复入档"

            note = find_lineage_note(entry.get("代录编号"))
            if note is not None:
                problem = validate_lineage_scope(note, entry)
                if problem:
                    return None, problem

        return super()._run_action(entry_id, action)

    # ---- 工作台查询 ----

    def original_status(self, original_id: str) -> dict[str, Any]:
        """给技艺实录工作台：如实报告原件是否已入档、凭证能否播放。"""
        return lineage_original_status(original_id)


def skill_record_original_status(original_id: str) -> dict[str, Any]:
    return SkillRecordService().original_status(original_id)
