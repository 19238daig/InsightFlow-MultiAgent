"""Durable handoff between Feishu IM and the normal DS task/worker path."""

import asyncio
from contextlib import nullcontext
from datetime import datetime
import logging
from pathlib import Path
import re
import time
import unicodedata

from starlette.datastructures import UploadFile
from src.database import DatabaseService
from src.platform_api import task_sources_visible
from src.report_catalog import list_report_versions
from src.reporting import ReportService
from src.schemas import MessageRequest, TaskSpec
from src.services import Services
from src.source_selection import verify_bound
from src.storage import FILE_TYPES, StoreError
from src.validation import validated_method
from .progress import active_stage, steps_text
from .followups import MENU, MENU_GROUPS, menu_sources, suggestions
from .protocol import card, card_text
from .state import Journal, key

RECENT_STATUS = {"succeeded": "已完成", "waiting_user": "待补充", "queued": "排队中",
                 "running": "运行中", "failed": "失败", "cancelled": "已取消"}


def report_attachment_name(title, suffix, number=None):
    text = "".join(" " if unicodedata.category(char) in {"Cc", "Cf", "Cs"} else char for char in title)
    text = re.sub(r'[<>:"/\\|?*]', " ", text)
    text = re.sub(r'\.(?:html|xlsx)$', '', text.strip(), flags=re.I)
    text = " ".join(text.split()).strip(" .") or "数据分析报告"
    if re.match(r'^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', text, re.I):
        text = "报告 " + text
    # Keep the full extension and version within a conservative byte budget.
    stamp = f" - V{number}" if number else ""
    stem = text.encode("utf-8")[:160].decode("utf-8", errors="ignore").rstrip(" .")
    return f"{stem}{stamp}{suffix}"


class DeliveryError(Exception):
    def __init__(self, code, *, temporary=False, retry_after=0):
        super().__init__(str(code))
        self.code = str(code)
        self.temporary = temporary
        self.retry_after = retry_after


class Engine:
    def __init__(self, store, config, transport):
        self.store = store
        self.book = Journal(store)
        self.services = Services(store)
        self.config = config
        self.transport = transport

    def allowed(self, e):
        return (
            e["app"] == self.config.app
            and e["tenant"] in self.config.tenants
            and (not e["group"] or e["chat"] in self.config.groups
                 or self.config.group_discovery)
        )

    def group_destination(self, e, purpose):
        """Return the outbox destination for a group card, or None to skip."""
        if not e["group"]:
            return "private"
        mode = self.config.group_reply_mode
        if mode == "private":
            return "private"
        if purpose.startswith("report") and not (self.config.group_reports or mode == "group_all"):
            return "private"
        if purpose.startswith("progress"):
            if self.config.group_progress == "off":
                return None
            if (self.config.group_progress == "long"
                    and time.time() - e.get("received", time.time())
                    < self.config.group_progress_delay_seconds):
                return None
            return "group"
        return "group"

    def group_active(self, chat):
        count = 0
        for task in self.store.list_tasks():
            spec = task.get("spec") or {}
            if ((spec.get("constraints") or {}).get("channel_group") == chat
                    and task.get("status") in {"queued", "running"}):
                count += 1
        return count

    def session(self, e):
        private = not e["group"] and not e["thread"]
        context = key(e["binding_id"], "private") if private else key(e["binding_id"], e["chat"], e["thread"])
        current = self.book.get("conversation", context, {})
        if private and not current and e["kind"] != "new":
            chat = e["chat"] or self.book.latest_private_chat(e)
            if chat:
                current = self.book.get("conversation", key(e["binding_id"], chat, ""), {})
        if e["kind"] == "new" or not current:
            current = {
                "session": self.store.new_session(private_channel="feishu")[
                    "session_id"
                ]
            }
        self.store.get_session(current["session"])
        if self.book.get("conversation", context) != current:
            self.book.put("conversation", context, current)
        return current["session"]

    def reference(self, e):
        if not e["parent"]:
            return {}
        ref = self.book.get("message", key(e["app"], e["tenant"], e["parent"]), {})
        if (
            not ref
            or ref.get("binding_id") != e["binding_id"]
            or (
                e["group"]
                and (ref["chat"] != e["chat"] or ref["thread"] != e["thread"])
            )
        ):
            raise StoreError(
                "请引用自己在当前对话收到的机器人回复。", 409, "invalid_reference"
            )
        self.store.get_session(ref["session"])
        return ref

    def remember(self, e, mid, artifact=None):
        if not mid or not e.get("session"):
            return
        self.book.put(
            "message",
            key(e["app"], e["tenant"], mid),
            dict(
                binding_id=e["binding_id"],
                chat=e["chat"],
                thread=e["thread"],
                session=e["session"],
                task=e.get("task"),
                artifact=artifact,
            ),
        )

    def task(self, tid):
        task = self.store.get_task(tid)
        if not task_sources_visible(task):
            raise StoreError("数据来源授权已变化。", 403)
        verify_bound(self.store, TaskSpec.model_validate(task["spec"]))
        return task

    def command(self, e, upload):
        ref = self.reference(e) if e["kind"] != "new" else {}
        e["session"] = ref.get("session") or self.session(e)
        sid = e["session"]
        if e["kind"] == "menu":
            self.open_menu(e, e["menu"])
        elif e["kind"] == "file":
            if upload is None:
                raise StoreError("请从工作台上传此文件。", 422, "unsupported_file")
            asyncio.run(
                self.services.upload(sid, [UploadFile(upload, filename=e["filename"])])
            )
            self.book.stage(e, "notice", text="文件已加入本次飞书会话，可以继续提问。")
        elif e["kind"] == "new":
            self.book.stage(e, "notice", text="已开启新的飞书对话。")
        else:
            task_id = ref.get("task")
            question = e.get("text", "")
            params = {}
            if question in {"领取报告", "下载报告"}:
                self.claim_from_reference(e, ref)
                return
            if e["kind"] == "action":
                action = self.book.get("action", e["action"], {})
                if (
                    action.get("binding_id") != e["binding_id"]
                    or action.get("task") != task_id
                    or action.get("expires", 0) < time.time()
                ):
                    raise StoreError(
                        "操作已过期，请重新打开对应任务。", 409, "invalid_reference"
                    )
                if action.get("delivery"):
                    origin = self.book.get("out", action["delivery"], {})
                    if action.get("session") != sid or origin.get("message_id") != e["parent"]:
                        raise StoreError("请在原卡片上执行此操作。", 409, "invalid_reference")
                if action.get("kind"):
                    self.interact(e, task_id, action)
                    return
                question = action["question"]
                params["source_choice_id"] = action["choice"]
            pending = self.book.get("waiting", sid, {}).get("tasks", [])
            if not task_id and e["kind"] == "question" and pending:
                if len(pending) > 1:
                    raise StoreError(
                        "有多项待澄清的任务，请引用对应的澄清卡片。",
                        409,
                        "invalid_reference",
                    )
                task_id = pending[0]
            if question in {"取消任务", "重新运行"}:
                if not task_id:
                    raise StoreError(
                        "请引用需要取消或重新运行的任务回复。", 409, "invalid_reference"
                    )
                self.task(task_id)
                if question == "取消任务":
                    self.services.cancel(task_id)
                    self.book.stage(e, "notice", text="已提交取消请求。")
                    return
                task = self.services.retry(task_id, "feishu-" + e["id"], channel="feishu")
                e["task"] = task["task_id"]
                self.remember(e, e["message"])
                return
            previous_task = self.task(task_id) if task_id else {}
            if previous_task.get("status") == "waiting_user":
                params["reply_to_task_id"] = task_id
                self.book.put(
                    "waiting",
                    sid,
                    {"tasks": [tid for tid in pending if tid != task_id]},
                )
            elif ref.get("artifact"):
                params["base_report_id"] = ref["artifact"]
            elif e["kind"] == "action":
                raise StoreError(
                    "该澄清已结束，请引用最新的任务卡片。", 409, "invalid_reference"
                )
            else:
                from src.source_report import refers_to_latest_report

                if not ref and refers_to_latest_report(question):
                    versions = list_report_versions(
                        self.store, sid, self.store.list_tasks(session_id=sid)
                    )
                    originals = [v for v in versions if not v.get("revision_of")]
                    if len(originals) > 1:
                        labels = "、".join(
                            "V" + str(v["number"]) for v in originals[:4]
                        )
                        raise StoreError(
                            "本会话有多份报告（"
                            + labels
                            + "），请引用要修改的报告卡片或附件。",
                            409,
                            "invalid_reference",
                        )
            if (e["group"] and self.group_active(e["chat"])
                    >= self.config.group_max_active):
                raise StoreError(
                    "群内当前排队任务较多，请稍后再试。", 429, "group_busy"
                )
            task = self.services.submit(
                sid,
                MessageRequest(content=question, source_mode="auto", **params),
                channel="feishu", _channel_group=e["chat"] if e["group"] else None,
                key="feishu-" + (
                    key(e["app"], e["tenant"], e["sender"], "action", e["action"])
                    if e["kind"] == "action" else e["id"]
                ),
            )
            e["task"] = task["task_id"]
            if e["group"]:
                receipt = ("已受理，结果将在此群回复。"
                           if self.config.group_reply_mode in {"group", "group_all"}
                           else "已受理，请在机器人单聊查看结果。")
                self.book.stage(e, "receipt", destination="group", text=receipt)
        if e["kind"] != "action":
            self.remember(e, e["message"])

    @validated_method
    def interact(self, e, task_id, action):
        kind = action["kind"]
        sid = e["session"]
        if task_id:
            task = self.task(task_id)
            if task["session_id"] != sid or task["status"] != "succeeded":
                raise StoreError("任务结果已不可用。", 409, "invalid_reference")
            verify_bound(self.store, TaskSpec.model_validate(task["spec"]), files=True)
        if kind == "feedback" and task_id:
            self.book.put("feedback", key(e["binding_id"], task_id), {
                "binding_id": e["binding_id"], "task": task_id, "rating": action["rating"],
                "updated_at": time.time(),
            })
            self.book.stage(e, "notice", text="已记录你的反馈。")
            return
        if kind == "menu":
            self.open_menu(e, action["menu"])
            return
        if kind == "claim_report":
            self.claim_report(e, action.get("report_task") or task_id, action["artifacts"])
            return
        if kind == "revision":
            aid = action["artifact"]
            self.revision_artifact(sid, aid)
            self.book.stage(e, "menu", menu="revision_ready", artifact_ref=aid, label=action["label"])
            return
        if kind not in {"submit", "filter", "evidence"}:
            raise StoreError("操作已失效，请刷新任务卡。", 409, "invalid_reference")
        question = action["question"]
        params = action.get("params", {})
        query = action.get("query")
        for file_id, version in action.get("file_versions", {}).items():
            try:
                record = self.store.get_file(file_id, sid)
            except StoreError:
                raise StoreError("追问使用的文件已不可用，请用当前数据重新提问。", 409, "invalid_reference") from None
            if record["hash"] != version:
                raise StoreError("追问使用的文件版本已变化，请用当前数据重新提问。", 409, "invalid_reference")
        if action.get("report_hash"):
            artifact = self.store.get_artifact(params["base_report_id"])
            if artifact.session_id != sid or artifact.hash != action["report_hash"]:
                raise StoreError("追问引用的报告版本已变化，请重新选择。", 409, "invalid_reference")
        required = action.get("required_columns")
        if required:
            catalog = DatabaseService(self.store).catalog("olist")
            selected = set(params["database_tables"]["olist"])
            columns = {f"{table['qualified_name']}.{column['name']}"
                       for table in catalog["tables"] if table["qualified_name"] in selected
                       for column in table["columns"]}
            if not set(required) <= columns:
                raise StoreError("追问需要的表或字段已不可用，请重新提问。", 409, "invalid_reference")
        if kind == "filter":
            choices = e.get("choices", [])
            if not choices or not set(choices) <= action["options"].keys():
                raise StoreError("请从卡片选择可查询的选项。", 422, "invalid_reference")
            values = sorted(action["options"][choice] for choice in choices)
            query = {**query, "customer_states": values, "limit": len(values)}
            question = f"按同一口径查询所选客户州（{'、'.join(values)}）。"
        task = self.services.submit(
            sid, MessageRequest(content=question, source_mode="manual", **params),
            channel="feishu", key="feishu-" + e["id"], _semantic_query=query, _semantic_release=action.get("release"),
            _explain_analysis_ids=params.get("analysis_ids") if kind == "evidence" else None,
        )
        e["task"] = task["task_id"]

    def revision_artifact(self, sid, aid):
        obj = self.store.get_artifact(aid)
        original = self.task(obj.task_id)
        if obj.session_id != sid or aid not in (original.get("result") or {}).get("report_ids", []):
            raise StoreError("该报告版本已不可用。", 409, "invalid_reference")
        ReportService(self.store).read_report(TaskSpec.model_validate(original["spec"]), aid)

    def claim_report(self, e, task_id, artifacts):
        if not task_id or not artifacts:
            raise StoreError("本对话暂无可领取的报告。请先生成报告，或引用对应的报告卡片。", 409, "invalid_reference")
        task = self.task(task_id)
        issued = (task.get("result") or {}).get("report_ids", [])
        if task["session_id"] != e["session"] or task["status"] != "succeeded" or not set(artifacts) <= set(issued):
            raise StoreError("该报告版本已不可用。", 409, "invalid_reference")
        for artifact in artifacts:
            self.revision_artifact(e["session"], artifact)
        e["task"] = task_id
        e["claim_only"] = True
        for artifact in dict.fromkeys(artifacts):
            self.book.stage(e, "report-" + artifact, artifact=artifact)

    def claim_from_reference(self, e, ref):
        tid = ref.get("task")
        if ref.get("artifact"):
            self.claim_report(e, tid, [ref["artifact"]])
            return
        if tid:
            task = self.task(tid)
            self.claim_report(e, tid, (task.get("result") or {}).get("report_ids", []))
            return
        sid = e["session"]
        visible = [task for task in self.store.list_tasks(session_id=sid) if task_sources_visible(task)]
        versions = list_report_versions(self.store, sid, visible)
        if not versions:
            self.claim_report(e, None, [])
            return
        latest = versions[0]
        self.claim_report(e, latest["task_id"], [item["artifact_id"] for item in latest["artifacts"]])

    def dispatch(self, raw):
        e = dict(raw)
        if not self.allowed(e):
            self.finish_in(e, "revoked")
            return
        try:
            # Temporary onboarding mode: record the group id without running a
            # task or touching user data. The flag is off by default.
            if (e["group"] and e["chat"] not in self.config.groups
                    and self.config.group_discovery):
                self.book.put("discovery", key(e["app"], e["tenant"], e["chat"]), dict(
                    app=e["app"], tenant=e["tenant"], chat=e["chat"],
                    chat_name=e.get("chat_name", ""), sender=e["sender"],
                    received=e.get("received"), message=e["message"]))
                self.book.stage(
                    e, "notice", destination="group",
                    text=f"已记录群 chat_id：{e['chat']}。请让管理员把它加入 FEISHU_ALLOWED_CHAT_IDS。")
                self.finish_in(e)
                return
            if e["kind"] == "bind":
                with self.store.lock:
                    self.book.stage(e, "notice", text=self.book.claim(e))
                    self.finish_in(e)
                return
            with self.book.authorized(e):
                if e["kind"] == "unsupported":
                    raise StoreError(
                        "请发送文本问题或支持的文件。", 422, "unsupported_file"
                    )
                file = nullcontext(None)
                if e["kind"] == "file":
                    if (
                        not self.config.attachments
                        or Path(e["filename"]).suffix.lower() not in FILE_TYPES
                    ):
                        raise StoreError(
                            "请通过工作台上传 CSV、Excel 或 HTML。",
                            422,
                            "unsupported_file",
                        )
                    file = self.transport.download(
                        e["message"],
                        e["file_key"],
                        min(100_000_000, self.store.settings.max_upload_bytes),
                    )
                with file as data, self.store.lock:
                    self.command(e, data)
                    claim_only = e.pop("claim_only", False)
                    self.finish_in(e, "watch" if e.get("task") and not claim_only else "done")
        except StoreError as err:
            with self.store.lock:
                if err.code in {
                    "unsupported_file",
                    "invalid_reference",
                    "binding_required",
                    "source_not_granted",
                }:
                    notice = str(err)
                else:
                    notice = (
                        "当前请求无法执行，请检查可用资料、账号权限或在工作台查看任务。"
                    )
                destination = ("group" if e["group"] and err.code in {"binding_required", "group_busy"}
                               else "private")
                self.book.stage(e, "notice", destination=destination, text=notice)
                self.finish_in(e)
        except Exception as exc:
            self.retry("in", raw, exc)

    def finish_in(self, e, state="done"):
        for name in ("text", "code_digest", "file_key", "filename", "choices"):
            e.pop(name, None)
        e.update(state=state, next_at=0)
        self.book.put("in", e["id"], e)

    def watch(self, e):
        try:
            with self.book.authorized(e), self.store.lock:
                task = self.task(e["task"])
                status = task["status"]
                if status in {"running", "queued"}:
                    stage = active_stage(self.store, task)
                    destination = self.group_destination(e, "progress")
                    if (destination and e.get("stage") != stage
                            and time.time() - e.get("progress_at", 0) >= 2):
                        sequence = e.get("progress_seq", 0) + 1
                        e.update(stage=stage, progress_at=time.time(), progress_seq=sequence)
                        self.book.stage(e, f"progress-{sequence}", progress=True,
                                        destination=destination)
                    e["next_at"] = time.time() + 1
                    self.book.put("in", e["id"], e)
                    return
                self.book.stage(e, "final", destination=self.group_destination(e, "final"))
                if status == "waiting_user":
                    pending = self.book.get("waiting", e["session"], {}).get(
                        "tasks", []
                    )
                    self.book.put(
                        "waiting",
                        e["session"],
                        {"tasks": list(dict.fromkeys([*pending, e["task"]]))},
                    )
                if status == "succeeded":
                    for artifact in (task.get("result") or {}).get("report_ids", []):
                        self.book.stage(e, "report-" + artifact, artifact=artifact,
                                        destination=self.group_destination(e, "report"))
                self.finish_in(e)
        except StoreError:
            self.finish_in(e)
        except Exception as exc:
            self.retry("in", e, exc)

    def reports(self, e, task):
        versions = list_report_versions(
            self.store, e["session"], self.store.list_tasks(session_id=e["session"])
        )
        return [v for v in versions if v["task_id"] == task["task_id"]]

    def issue_action(self, e, out, slot, data):
        token = key(out["id"], slot)[:32]
        if not self.book.get("action", token):
            self.book.put("action", token, dict(
                data, binding_id=e["binding_id"], task=e.get("task"), session=e["session"],
                delivery=out["id"], expires=time.time() + 86400,
            ))
        return token

    def open_menu(self, e, menu):
        if menu == "ds_claim":
            self.claim_from_reference(e, {})
            return
        if menu == "ds_new":
            e["session"] = self.session({**e, "kind": "new"})
            self.book.stage(e, "notice", destination=self.group_destination(e, "final"),
                            text="已开启新的分析会话。发送问题或上传数据即可开始。")
            return
        anchor = None
        if menu in {"ds_followups", "ds_report_latest"}:
            for task in reversed(self.store.list_tasks(session_id=e["session"])):
                result = task.get("result") or {}
                if (task["status"] == "succeeded" and result.get("analysis_ids") and task_sources_visible(task)):
                    anchor = task["task_id"]
                    break
        self.book.stage(e, "menu", menu=menu, anchor=anchor,
                        destination=self.group_destination(e, "final"))

    def menu_card(self, e, out, rich):
        sid, menu = e["session"], out["menu"]
        if menu == "ds_home":
            groups = [
                (group, [(label, self.issue_action(e, out, option, {"kind": "menu", "menu": option}))
                         for label, option in entries])
                for group, entries in MENU_GROUPS
            ]
            return card("快捷菜单", "选一项继续当前会话。", link=self.config.link(sid), rich=rich, menu_groups=groups)
        if menu == "revision_ready":
            self.revision_artifact(sid, out["artifact_ref"])
            out["reference_artifact"] = out["artifact_ref"]
            return card("继续修改", f"已选中{out['label']}。请引用这张卡片，输入你希望修改的内容。",
                        link=self.config.link(sid, out["artifact_ref"]), rich=rich)
        title, question = MENU[menu]
        buttons = []
        if menu in {"ds_followups", "ds_report_latest"}:
            if not out.get("anchor"):
                return card(title, "本会话暂无可复用的分析结果。先发一道数据问题，等分析完成后再试。", rich=rich)
            task = self.task(out["anchor"])
            if task["session_id"] != sid or task["status"] != "succeeded":
                raise StoreError("上次分析已不可用。", 409, "invalid_reference")
            spec = TaskSpec.model_validate(task["spec"])
            verify_bound(self.store, spec, files=True)
            e["task"] = task["task_id"]
            subtitle = f"依据：{spec.request[:90]}"
            if menu == "ds_report_latest":
                action = {"kind": "submit", "question": "根据已有分析结果生成 HTML 报告",
                          "params": {"analysis_ids": task["result"]["analysis_ids"], "expected_outputs": ["html"]}}
                primary = ("生成 HTML 报告", self.issue_action(e, out, "render-previous", action))
                return card(title, "复用这次分析的结果生成一份 HTML 报告。", rich=rich,
                            subtitle=subtitle, primary_action=primary)
            report_id = next(iter((task["result"] or {}).get("report_ids", [])), None)
            candidates, details, _ = suggestions(self.store, task, report_id=report_id)
            followups = [(label, self.issue_action(e, out, str(index) + label, action))
                         for index, (label, action) in enumerate(candidates)]
            return card(title, "选择一个方向继续。" if followups else "这次结果没有合适的预设追问，可以直接输入想查的问题。",
                        rich=rich, subtitle=subtitle, details=details, followups=followups)
        if menu == "ds_recent":
            lines = [
                f"{RECENT_STATUS.get(t['status'], '已结束')} · {t['spec']['request'][:100]}"
                for t in reversed(self.store.list_tasks(session_id=sid)) if task_sources_visible(t)
            ][:5]
            description = "\n".join(lines) or "本对话还没有分析任务。"
        elif menu == "ds_help":
            description = ("可直接提问，或发送「菜单」打开快捷操作。点「接着问」可新建分析。\n"
                           "回复任务卡并发送「取消任务」或「重新运行」。发送「新对话」可开启新会话。")
        elif menu in {"ds_revision", "ds_reports"}:
            visible = [task for task in self.store.list_tasks(session_id=sid) if task_sources_visible(task)]
            versions = list_report_versions(self.store, sid, visible)
            for v in versions[:8]:
                label = f"V{v['number']} · {v['title'][:66]}"
                aid = v["artifacts"][0]["artifact_id"]
                action = ({"kind": "revision", "artifact": aid, "label": label} if menu == "ds_revision" else
                          {"kind": "claim_report", "report_task": v["task_id"],
                           "artifacts": [item["artifact_id"] for item in v["artifacts"]]})
                token = self.issue_action(e, out, aid, action)
                buttons.append((label, token))
            description = ("选择要修改的版本。" if menu == "ds_revision" else "点击版本领取对应附件。") if buttons else "本对话还没有报告。"
        else:
            for label, params in menu_sources(self.store, sid):
                params["expected_outputs"] = ["html"] if menu == "ds_report" else []
                slot = (params.get("file_ids") or params["database_source_ids"])[0]
                token = self.issue_action(e, out, slot, {"kind": "submit", "question": question, "params": params})
                buttons.append((f"使用 {label}", token))
            description = "点击一个数据源，确认并开始执行。" if buttons else "当前没有可用数据，请先上传文件或在工作台申请访问。"
        return card(title, description, buttons, self.config.link(sid), rich=rich)

    @validated_method
    def content(self, e, out):
        rich = not out.get("legacy") and (
            e.get("card_v2", False) if e.get("card") and not out.get("artifact") else self.config.rich_cards
        )
        if out.get("menu"):
            self.store.get_session(e["session"])
            return "interactive", self.menu_card(e, out, rich)
        task = self.task(e["task"])
        link = self.config.link(e["session"])
        mention = (e["sender"] if e["group"] and out.get("destination") == "group"
                   and self.config.group_mention else None)
        if out.get("progress"):
            if task["status"] not in {"running", "queued"}:
                return None
            return "interactive", card(
                "DS Studio · 处理中",
                steps_text(self.store, task, active_stage(self.store, task)),
                link=link, rich=rich, mention=mention,
            )
        if out.get("artifact"):
            aid = out["artifact"]
            result = task.get("result") or {}
            if task["status"] != "succeeded" or aid not in result.get("report_ids", []):
                raise StoreError("报告未交付。", 409)
            obj = self.store.get_artifact(aid)
            if obj.task_id != e["task"] or obj.kind != "report":
                raise StoreError("报告归属不匹配。", 403)
            report = ReportService(self.store).read_report(
                TaskSpec.model_validate(task["spec"]), aid
            )
            path = self.store.resolve_artifact(aid)
            version = next((v for v in self.reports(e, task)
                            if any(a["artifact_id"] == aid for a in v["artifacts"])), {})
            number = version.get("number")
            if (
                not self.config.links_only
                and not out.get("link_fallback")
                and 0 < path.stat().st_size <= 30_000_000
            ):
                file_key = out.get("file_key")
                if not file_key:
                    name = report_attachment_name(report["attachment_title"], path.suffix, number)
                    file_key = self.transport.upload(path, name)
                    out["file_key"] = file_key
                    self.book.put("out", out["id"], out)
                return "file", {"file_key": file_key}
            session = self.store.get_session(e["session"])
            error = out.get("attachment_error")
            if self.config.links_only:
                reason = "当前机器人配置为通过工作台交付报告。"
            elif error == "99991672" or error == "99991679":
                reason = "飞书应用的附件上传权限未生效。管理员开通并发布权限后，可回复「领取报告」重试。"
            elif error:
                reason = f"飞书附件投递失败（{error}）。可回复「领取报告」重试。"
            else:
                reason = "报告超过飞书附件大小限制。"
            return "interactive", card(
                "报告已生成 · 附件未送达",
                f"{reason}\n工作台位置：「{session['title'][:120]}」 · 版本 {number or '—'}",
                link=self.config.link(e["session"], aid), rich=rich,
            )
        result = task.get("result") or {}
        answer = task.get("final_response") or result.get("final_response") or ""
        status = task["status"]
        title = {
            "succeeded": "分析完成",
            "waiting_user": "需要补充信息",
            "cancelled": "任务已取消",
            "interrupted": "任务已中断",
            "failed": "分析失败",
        }.get(status, "任务状态")
        if status not in {"succeeded", "waiting_user"}:
            answer = "可在工作台查看本次任务记录。"
        versions = self.reports(e, task) if result.get("report_ids") else []
        subtitle = None
        primary_action = None
        if versions:
            title = "报告已生成"
            version = versions[0]
            subtitle = f"版本 {version['number']} · {version['title'][:120]}"
            out["reference_artifact"] = version["artifacts"][0]["artifact_id"]
            link = self.config.link(e["session"], out["reference_artifact"])
            if not self.config.links_only:
                artifacts = [a["artifact_id"] for a in version["artifacts"] if a["artifact_id"] in result["report_ids"]]
                if artifacts:
                    token = self.issue_action(e, out, "claim-report", {"kind": "claim_report", "artifacts": artifacts})
                    primary_action = ("领取报告附件", token)
                    answer = answer.replace("报告已生成，请在任务产物中预览或下载。", "").strip()
        buttons = []
        for choice in (
            (task.get("source_resolution") or {}).get("choices", [])[:3]
            if status == "waiting_user"
            else []
        ):
            token = self.issue_action(
                e, out, choice["id"], dict(choice=choice["id"], question=choice["label"])
            )
            buttons.append((choice["label"], token))
        followups, feedback, details, filter_form = [], [], "", None
        if status == "succeeded":
            try:
                verify_bound(self.store, TaskSpec.model_validate(task["spec"]), files=True)
                candidates, details, offered_filter = suggestions(
                    self.store, task, report_id=out.get("reference_artifact"),
                )
                for index, (label, action) in enumerate(candidates):
                    token = self.issue_action(e, out, str(index) + label, action)
                    followups.append((label, token))
                if rich and offered_filter:
                    options = {f"opt_{index}": value for index, value in enumerate(offered_filter["options"])}
                    token = self.issue_action(e, out, "filter", {
                        **offered_filter, "kind": "filter", "options": options, "question": "查询所选项",
                    })
                    filter_form = (offered_filter["label"], options, token)
                for label, rating in (("有用", "useful"), ("这答得不对", "incorrect")):
                    feedback.append((label, self.issue_action(e, out, rating, {"kind": "feedback", "rating": rating})))
            except Exception as exc:
                logging.warning("飞书结果卡补充信息生成失败 (%s)", type(exc).__name__)
            if not e["group"]:
                token = self.issue_action(e, out, "ds_home", {"kind": "menu", "menu": "ds_home"})
                feedback.append(("快捷菜单", token))
        charts = self.chart_images(e, out, task) if status == "succeeded" else []
        menu_groups = []
        if e["group"] and rich:
            menu_groups = [
                (group, [(label, self.issue_action(e, out, option, {"kind": "menu", "menu": option}))
                         for label, option in entries])
                for group, entries in MENU_GROUPS
            ]
        elif e["group"]:
            feedback.append(("快捷菜单", self.issue_action(e, out, "ds_home", {"kind": "menu", "menu": "ds_home"})))
        return "interactive", card(
            title, answer or ("文件将发送到本对话。也可以点击下方按钮重新领取。" if primary_action else title),
            buttons, link, steps=steps_text(self.store, task), primary_action=primary_action,
            rich=rich, details=details, followups=followups, feedback=feedback, filter_form=filter_form,
            answer_markdown=status in {"succeeded", "waiting_user"}, subtitle=subtitle,
            charts=charts, mention=mention, menu_groups=menu_groups,
        )

    def chart_images(self, e, out, task):
        """Upload up to two verified PNG chart artifacts for the result card.

        Only artifacts registered to the current task/session and ending in
        .png are eligible. Upload failures degrade to a text-only card; they
        never fail the analysis delivery. Image keys are cached on the outbox
        record so a retry does not upload the same chart again.
        """
        result = task.get("result") or {}
        cache = out.setdefault("image_keys", {})
        images = []
        for aid in (result.get("analysis_ids") or [])[:6]:
            try:
                analysis = self.store.get_analysis(aid, e["session"])
            except Exception:
                continue
            for cid in (analysis.chart_ids or [])[:2]:
                try:
                    artifact = self.store.get_artifact(cid)
                    if (artifact.session_id != e["session"] or artifact.task_id != task["task_id"]
                            or artifact.kind not in {"chart", "chart_preview"}
                            or Path(artifact.relative_path).suffix.lower() != ".png"):
                        continue
                    key = cache.get(cid)
                    if not key:
                        key = self.transport.upload_image(
                            self.store.resolve_artifact(cid), artifact.name or Path(artifact.relative_path).name)
                        cache[cid] = key
                        self.book.put("out", out["id"], out)
                    images.append(dict(img_key=key, alt=artifact.name or "分析图表"))
                except Exception as exc:
                    logging.warning("飞书图表图片上传失败 (%s)", type(exc).__name__)
                if len(images) >= 2:
                    return images
        return images

    def deliver(self, out):
        e = self.book.get("in", out["incoming"])
        notice = out.get("text")
        if not self.allowed(e):
            out["state"] = "revoked"
            self.book.put("out", out["id"], out)
            return
        rich = False
        try:
            # An unknown network outcome is retried only within Feishu's UUID window.
            if out.get("attempted") and time.time() - out["attempted"] >= 3500:
                out["state"] = "review"
                self.book.put("out", out["id"], out)
                if out["purpose"] == "final":
                    self.delivery_event(e, "unknown")
                return
            if not notice:
                with self.book.authorized(e):
                    payload = self.content(e, out)
            else:
                payload = "text", {"text": notice}
            if not payload:
                out["state"] = "done"
                self.book.put("out", out["id"], out)
                return
            kind, body = payload
            if out.get("plain") and kind == "interactive":
                kind, body = "text", {"text": card_text(body)}
            rich = kind == "interactive" and body.get("schema") == "2.0"
            out.setdefault("attempted", time.time())
            self.book.put("out", out["id"], out)
            dst = out["destination"]
            direct = e["kind"] in {"action", "menu"} or (e["group"] and dst == "private")
            prior = (
                e.get("card")
                if kind == "interactive" and not out.get("artifact") and rich == e.get("card_v2", False)
                else None
            )
            if not notice:
                with self.book.authorized(e):
                    if out.get("menu"):
                        self.store.get_session(e["session"])
                    else:
                        self.task(e["task"])
            if prior:
                self.transport.update(prior, body)
                mid = prior
            else:
                mid = self.transport.send(
                    e["sender"] if direct else e["message"],
                    direct,
                    kind,
                    body,
                    out["id"],
                )
            with self.store.lock:
                current = self.book.get("in", e["id"])
                if not notice and kind == "interactive" and not out.get("artifact"):
                    current["card"] = mid
                    current["card_v2"] = rich
                    self.book.put("in", e["id"], current)
                if not notice or dst == "group":
                    self.remember(
                        e, mid, out.get("artifact") or out.get("reference_artifact")
                    )
                out.update(state="done", message_id=mid)
                if out["purpose"] == "final":
                    task = self.store.get_task(e["task"])

                    def timestamp(name):
                        value = task.get(name)
                        return (
                            datetime.fromisoformat(value).timestamp() if value else None
                        )

                    marks = [
                        e["received"],
                        timestamp("created_at"),
                        timestamp("started_at"),
                        timestamp("finished_at"),
                        time.time(),
                    ]
                    phases = ("submit", "queue", "execute", "deliver")
                    out["elapsed_ms"] = {
                        phase: round(max(0, end - start) * 1000)
                        for phase, start, end in zip(phases, marks, marks[1:])
                        if start is not None and end is not None
                    }
                self.book.put("out", out["id"], out)
            if out["purpose"] == "final":
                self.delivery_event(e, "delivered", out.get("elapsed_ms", {}).get("deliver"))
        except StoreError:
            out["state"] = "revoked"
            self.book.put("out", out["id"], out)
        except DeliveryError as exc:
            if (
                not exc.temporary
                and out.get("artifact")
                and not out.get("link_fallback")
            ):
                out.update(link_fallback=True, attachment_error=exc.code, next_at=0)
                self.book.put("out", out["id"], out)
            elif not exc.temporary and rich:
                out.update(legacy=True, next_at=0)
                self.book.put("out", out["id"], out)
            elif (
                not exc.temporary
                and not notice
                and not out.get("plain")
                and not out.get("artifact")
            ):
                out.update(plain=True, next_at=0)
                self.book.put("out", out["id"], out)
            else:
                self.retry("out", out, exc)
                if out["state"] == "review" and out["purpose"] == "final":
                    self.delivery_event(e, "failed")
        except Exception as exc:
            self.retry("out", out, exc)

            if out["state"] == "review" and out["purpose"] == "final":
                self.delivery_event(e, "unknown")

    def delivery_event(self, incoming, state, milliseconds=None):
        # Delivery is already committed. Telemetry must never cause a re-send.
        try:
            with self.book.authorized(incoming):
                self.store.add_event(incoming["task"], "channel_delivery", "飞书最终答复投递",
                                     delivery_state=state, delivery_seconds=(milliseconds / 1000 if milliseconds is not None else None))
        except Exception:
            logging.getLogger(__name__).warning("Feishu delivery telemetry unavailable")

    def retry(self, queue, item, exc):
        item["attempts"] = item.get("attempts", 0) + 1
        item["error"] = (
            exc.code if isinstance(exc, DeliveryError) else type(exc).__name__
        )
        if (
            item["attempts"] >= 8
            or isinstance(exc, DeliveryError)
            and not exc.temporary
        ):
            item["state"] = "review"
        delay = max(min(2 ** item["attempts"], 120), getattr(exc, "retry_after", 0))
        item["next_at"] = time.time() + delay
        self.book.put(queue, item["id"], item)

    def cycle(self):
        for event in self.book.pending("in", self.config.app, ["new"]):
            if self.book.has_earlier(event):
                event["next_at"] = time.time() + 1
                self.book.put("in", event["id"], event)
            else:
                self.dispatch(event)
        for event in self.book.pending("in", self.config.app, ["watch"]):
            self.watch(event)
        for out in self.book.pending("out", self.config.app, ["ready"]):
            self.deliver(out)
