"""传承人名录领域服务：关联非遗项目，认定级别影响授徒名额。

传承谱系在资料充分时仍按原有方式登记；只有口述线索、尚无书面材料时，
登记人可通过「谱系材料状态」保留待核实信息，并授权代录者把确有来处的
口述线索交给技艺实录。待核说明不能直接等同于已确认谱系。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.business import (
    LEVEL_TRAINING_QUOTA,
    LINEAGE_MATERIAL_STATES,
    LINEAGE_PENDING_STATES,
    describe_lineage_evidence,
    get_heritage_item_names,
    lineage_original_status,
    validate_lineage_scope,
)

LINEAGE_FIELDS = [
    "谱系材料状态", "缺证原因", "代录编号", "代录者", "代录授权项目",
    "代录授权地点", "关联原件编号", "书面补证状态", "代录状态", "谱系复核结论",
]


class InheritorService(BaseModuleService):
    MODULE = "inheritor"
    ENTITY = "传承人"
    OPERATION_TERM = "认定传承人"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "姓名", "代表技艺", "传承谱系", "认定级别", "登记编号", "负责人", "生效版本",
        *LINEAGE_FIELDS, "备注说明",
    ]
    REQUIRED_FIELDS = ["姓名", "代表技艺", "传承谱系"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "认定传承人": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "谱系复核": "待确认",
        "授权代录": "待确认",
        "书面补证办结": "待确认",
        "按原件补办": "待确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ---- 登记 ----

    def _normalize_lineage(self, values: dict[str, Any]) -> None:
        """归档材料状态，让「尚无材料」「材料待核」「明确不存在师承」保持区分。"""
        state = str(values.get("谱系材料状态") or "").strip()
        if not state:
            # 没有明确状态时：写了谱系视作已确认，没写只能算尚无材料，绝不代填师承。
            state = "谱系已确认" if str(values.get("传承谱系") or "").strip() else "尚无材料"
            values["谱系材料状态"] = state
        elif state not in LINEAGE_MATERIAL_STATES:
            values["谱系材料状态"] = "材料待核"

        if values["谱系材料状态"] in LINEAGE_PENDING_STATES:
            values.setdefault("书面补证状态", "未提交")
            values.setdefault("代录状态", "开放")
        elif values["谱系材料状态"] == "明确不存在师承":
            values.setdefault("书面补证状态", "未提交")
            values.setdefault("代录状态", "开放")
        elif values["谱系材料状态"] == "书面补证已确认":
            values["书面补证状态"] = "已办结"
            values.setdefault("代录状态", "已关闭")

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 传承谱系仍是普通登记的必填项；只有登记人明确选择材料状态时，
        # 才允许谱系暂空并在谱系代录说明中保留待核信息。
        explicit_state = str(values.get("谱系材料状态") or "").strip()
        if not explicit_state and not str(values.get("传承谱系") or "").strip():
            return None, ["传承谱系"]

        # 跨模块校验：传承人的代表技艺须对应已确认的非遗项目
        craft = values.get("代表技艺", "")
        if craft:
            items = get_heritage_item_names()
            if craft not in items:
                # 非阻断，仅提示
                values["备注说明"] = (values.get("备注说明", "") +
                                       f"[提醒：「{craft}」未在已确认非遗项目中找到]").strip()

        # 认定级别校验
        level = values.get("认定级别", "县级")
        if level not in LEVEL_TRAINING_QUOTA:
            values["认定级别"] = "县级"

        self._normalize_lineage(values)
        no_lineage = values.get("谱系材料状态") == "明确不存在师承"

        # 待核谱系允许传承谱系暂缺，但必须说明缺证原因并指明获授权的代录者；
        # 尚无材料只是登记人尚无线索，不强求代录者，但仍是待核状态。
        if values.get("谱系材料状态") == "材料待核":
            if not str(values.get("缺证原因") or "").strip():
                return None, ["缺证原因"]
            if not str(values.get("代录者") or "").strip():
                return None, ["代录者"]
        elif values.get("谱系材料状态") == "尚无材料":
            if not str(values.get("缺证原因") or "").strip():
                values["缺证原因"] = "尚无谱系材料，等待进一步核实"
        elif no_lineage:
            if not str(values.get("缺证原因") or "").strip():
                values["缺证原因"] = "登记人明确说明该传承人不存在师承关系"

        entry, missing = super()._create_entry(values)
        if entry is None:
            return entry, missing

        # 代录编号一旦生成即固定，关闭后仍凭此回查原口述。
        note_ref = str(entry.get("代录编号") or "").strip()
        if not note_ref or self._note_ref_taken(note_ref, entry["id"]):
            note_ref = f"DL-{entry['id']:04d}"
            entry["代录编号"] = note_ref
        entry["代录编号"] = note_ref
        return entry, missing

    def _required_fields_for(self, values: dict[str, Any]) -> list[str]:
        # 登记人明确选择了材料状态（尚无材料/待核/明确不存在师承）时，
        # “传承谱系”可暂空；未选择状态时仍按原有必填规则校验。
        state = str(values.get("谱系材料状态") or "").strip()
        if state in (*LINEAGE_PENDING_STATES, "明确不存在师承"):
            return [field for field in self.REQUIRED_FIELDS if field != "传承谱系"]
        return self.REQUIRED_FIELDS

    def _note_ref_taken(self, note_ref: str, own_id: int) -> bool:
        return any(
            str(row.get("代录编号") or "").strip() == note_ref and row.get("id") != own_id
            for row in store.rows(self.MODULE)
        )

    # ---- 动作 ----

    def _resolve_original_id(self, entry: dict[str, Any]) -> str:
        """优先用传承人自己登记的原件编号；没有时按代录编号回查技艺实录。"""
        original = str(entry.get("关联原件编号") or "").strip()
        if original:
            return original
        note_ref = str(entry.get("代录编号") or "").strip()
        if not note_ref:
            return ""
        records = [
            r for r in store.rows("skill_record")
            if str(r.get("代录编号") or "").strip() == note_ref
            and r.get("status") != "已撤回"
        ]
        if not records:
            return ""
        # 优先取可播放影像，其次取任意未撤回登记。
        playable = [r for r in records if str(r.get("载体类型") or "") != "现场交接凭证"
                    and r.get("status") == "已确认" and str(r.get("存储位置") or "").strip()]
        chosen = (playable or records)[0]
        original = str(chosen.get("原件编号") or "").strip()
        entry["关联原件编号"] = original
        return original

    def _check_lineage_evidence(self, entry: dict[str, Any]) -> tuple[bool, str, str]:
        """返回（是否可用, 说明, 可用内容）。同时校验原件入档事实与原批准范围。"""
        # 书面补证已办结：认定与复核以书面材料为准，不以未经核实的口述取代。
        # 但关闭前已交到现场的原口述仍可查清，作为历史材料一并说明。
        if str(entry.get("书面补证状态") or "") == "已办结":
            original = self._resolve_original_id(entry)
            if not original:
                return True, "书面补证已办结，满足认定", "书面补证已办结，无需口述线索"
            status = lineage_original_status(original)
            scope = ""
            if status.get("record") is not None:
                problem = validate_lineage_scope(entry, status["record"])
                if problem:
                    scope = f"；另有原件「{original}」但{problem}"
            if status["playable"]:
                note = f"；关闭前已交到现场的原件「{original}」已入档可播放，可作历史材料回查{scope}"
            elif status["voucher_only"]:
                note = f"；关闭前已交到现场的原件「{original}」仅有交接凭证，尚不可播放{scope}"
            else:
                note = f"；原件「{original}」尚未形成可播放影像{scope}"
            return True, "书面补证已办结，满足认定", "书面补证已办结，满足认定" + note
        # 关闭继续代录后不再接受新的口述作为谱系依据。
        if str(entry.get("代录状态") or "") == "已关闭":
            return False, "代录已关闭，不再以新的口述线索作为谱系依据", ""

        original = self._resolve_original_id(entry)
        if not original:
            return False, "尚无材料：未找到已交给现场收件员的口述原件", ""
        usable, reason, record = describe_lineage_evidence(original)
        if not usable or record is None:
            return False, reason, ""

        # 原件必须明确关联本次代录说明，而非随意挂靠。
        note_ref = str(entry.get("代录编号") or "").strip()
        record_ref = str(record.get("代录编号") or "").strip()
        if record_ref and record_ref != note_ref:
            return False, "原件编目关联的是另一份代录说明，不能借用本次待核说明", ""

        scope_problem = validate_lineage_scope(entry, record)
        if scope_problem:
            return False, scope_problem, ""

        # 授权项目还须与传承人的代表技艺一致，防止把别项目的待核说明借来用。
        craft = str(entry.get("代表技艺") or "").strip()
        granted = str(entry.get("代录授权项目") or "").strip()
        if granted and craft and granted != craft:
            return False, (
                f"谱系代录说明授权项目「{granted}」与传承人代表技艺「{craft}」不一致，"
                "不能借用其他项目的待核说明"
            ), ""

        content = (
            f"原件「{original}」已入档且形成可播放影像；"
            f"代录者「{record.get('代录者', entry.get('代录者', ''))}」"
            f"在「{record.get('记录地点', entry.get('代录授权地点', ''))}」"
            f"为传承人「{entry.get('姓名', '')}」记录口述线索。"
        )
        return True, "谱系复核通过", content

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action == "认定传承人":
            state = entry.get("谱系材料状态") or ""
            written_done = str(entry.get("书面补证状态") or "") == "已办结"
            if state == "明确不存在师承":
                pass  # 明确不存在师承，不伪造师承也不阻断认定
            elif written_done or state in ("谱系已确认", "书面补证已确认"):
                # 书面补证已办结即可满足认定，不再拿未核实口述替代。
                pass
            elif state in LINEAGE_PENDING_STATES:
                usable, reason, content = self._check_lineage_evidence(entry)
                if not usable:
                    return None, (
                        f"谱系待核，不能直接认定为已确认谱系：{reason}；"
                        "可用原件补办或先办结书面补证"
                    )
                # 口述线索经复核可用，但谱系仍只记为“已复核”，不冒充已确认谱系。
                entry["谱系材料状态"] = "口述线索已复核"
                entry["谱系复核结论"] = f"可用：{content}"
            # 其余情况沿用原有认定流程。

        elif action == "谱系复核":
            usable, reason, content = self._check_lineage_evidence(entry)
            entry["谱系复核结论"] = f"可用：{content}" if usable else f"失败：{reason}"
            entry["pending"] = True
            entry["abnormal"] = not usable
            if usable and entry.get("谱系材料状态") in LINEAGE_PENDING_STATES:
                # 复核通过仍标为“口述线索已复核”，不冒充已确认谱系，也不补写师承。
                entry["谱系材料状态"] = "口述线索已复核"
            return entry, ("谱系复核通过：" + content) if usable else ("谱系复核未通过：" + reason)

        elif action == "书面补证办结":
            if str(entry.get("书面补证状态") or "") == "已办结":
                return None, "书面补证已经办结"
            entry["书面补证状态"] = "已办结"
            entry["谱系材料状态"] = "书面补证已确认"
            # 办结后关闭继续代录，但关闭前已交到现场的原口述仍凭代录编号回查。
            entry["代录状态"] = "已关闭"
            entry["pending"] = True
            entry["abnormal"] = False
            return entry, "书面补证已办结，已关闭继续代录；原口述仍可按代录编号回查"

        elif action == "按原件补办":
            if str(entry.get("书面补证状态") or "") == "已办结":
                return None, "书面补证已办结，认定的书面材料保持原样，不再开启口述代录"
            original = str(entry.get("关联原件编号") or "").strip()
            if not original:
                usable, reason, _ = self._check_lineage_evidence(entry)
                if not usable:
                    return None, f"无法按原件补办：{reason}"
            entry["代录状态"] = "开放"
            entry["谱系复核结论"] = ""
            entry["pending"] = True
            entry["abnormal"] = False
            return entry, (
                f"已按原件「{entry.get('关联原件编号', '')}」重新开放代录；"
                "书面补证材料保持原样"
            )

        elif action == "授权代录":
            recorder = str(entry.get("代录者") or "").strip()
            if not recorder:
                return None, "缺少代录者，无法授权代录"
            if str(entry.get("书面补证状态") or "") == "已办结" or entry.get("代录状态") == "已关闭":
                return None, "书面补证已办结并关闭继续代录，不能再授权新的口述代录"
            if entry.get("谱系材料状态") == "明确不存在师承":
                return None, "已明确不存在师承，不另设口述代录"

            original = str(entry.get("关联原件编号") or "").strip()
            if original:
                usable, reason, _ = describe_lineage_evidence(original)
                if usable:
                    return None, "原件已入档且可播放，无需再授权代录；请直接进入谱系复核"
                # 现场已有原件的登记（凭证或未完成编目）属正常待编目状态，允许继续授权。
                status = lineage_original_status(original)
                if status["exists"] and status["voucher_only"]:
                    entry["备注说明"] = (
                        str(entry.get("备注说明") or "") +
                        f"[提醒：原件「{original}」目前只有现场交接凭证，需编目形成可播放影像]"
                    ).strip()
            entry["代录状态"] = "开放"
            entry["pending"] = True
            entry["abnormal"] = False
            return entry, f"已授权代录者「{recorder}」按原批准范围提交口述原件"

        return super()._run_action(entry_id, action)
