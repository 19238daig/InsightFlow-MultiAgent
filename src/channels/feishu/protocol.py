"""Convert authenticated SDK events into bounded channel commands."""

import json
import re
from dataclasses import dataclass
from urllib.parse import urlparse

from .answer_format import format_answer
from .followups import MENU
from .state import key


@dataclass(frozen=True)
class ChannelConfig:
    app: str
    tenants: frozenset[str]
    groups: frozenset[str] = frozenset()
    base_url: str = ""
    attachments: bool = True
    links_only: bool = False
    rich_cards: bool = True
    # Group chats answer in-group by default; reports stay private unless
    # explicitly enabled. 'private' restores the pre-group behavior.
    group_reply_mode: str = "group"
    group_progress: str = "long"
    group_reports: bool = False
    group_mention: bool = True
    group_max_active: int = 2
    group_progress_delay_seconds: int = 8
    group_discovery: bool = False

    def __post_init__(self):
        if self.group_reply_mode not in {"private", "group", "group_all"}:
            raise ValueError("Invalid FEISHU_GROUP_REPLY_MODE")
        if self.group_progress not in {"off", "long", "all"}:
            raise ValueError("Invalid FEISHU_GROUP_PROGRESS")
        if self.group_max_active < 1:
            raise ValueError("Invalid FEISHU_GROUP_MAX_ACTIVE")

    def link(self, session, artifact=None):
        url = urlparse(self.base_url)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            return None
        if url.hostname in {"localhost", "::1"} or url.hostname.startswith("127."):
            return None
        tail = "reports/" + artifact if artifact else "chat"
        return f"{self.base_url.rstrip('/')}/sessions/{session}/{tail}"


def visible_text(kind, body):
    if kind == "text":
        return str(body.get("text", "")).strip()
    if kind != "post":
        return ""
    if "content" not in body:
        body = next(
            (v for v in body.values() if isinstance(v, dict) and "content" in v), {}
        )
    lines = [str(body.get("title", ""))]
    for row in body.get("content", []):
        if isinstance(row, list):
            lines.append(
                "".join(
                    str(node.get("text", ""))
                    for node in row
                    if isinstance(node, dict)
                    and node.get("tag") in {"text", "a", "md", "code_block"}
                )
            )
    return "\n".join(lines).strip()


def normalize(payload, config, bot_id):
    header, event = payload.get("header") or {}, payload.get("event") or {}
    app, tenant = header.get("app_id"), header.get("tenant_key")
    if app != config.app or tenant not in config.tenants:
        return None
    event_type = header.get("event_type")
    if event_type == "application.bot.menu_v6":
        sender = ((event.get("operator") or {}).get("operator_id") or {}).get("open_id")
        menu, event_id = event.get("event_key"), header.get("event_id")
        if sender and sender != bot_id and isinstance(menu, str) and menu in MENU and event_id:
            return dict(app=app, tenant=tenant, sender=sender, identity=key(app, tenant, sender),
                        id=key(app, tenant, "menu", event_id), kind="menu", menu=menu,
                        chat="", group=False, thread="", message="", parent="")
        return None
    if event_type == "card.action.trigger":
        operator, context = event.get("operator") or {}, event.get("context") or {}
        action = event.get("action") or {}
        token = (action.get("value") or {}).get("ds_action", "")
        sender = operator.get("open_id")
        if (
            not sender
            or not isinstance(token, str)
            or not re.fullmatch("[0-9a-f]{32}", token)
            or not context.get("open_message_id")
        ):
            return None
        parent = context["open_message_id"]
        form = action.get("form_value")
        choices = (form or {}).get("choices", []) if isinstance(form, dict) else []
        valid = isinstance(choices, list) and len(choices) <= 27 and all(
            isinstance(value, str) and re.fullmatch(r"opt_[0-9]{1,2}", value) for value in choices
        )
        options = sorted(set(choices)) if valid else []
        return dict(
            app=app,
            tenant=tenant,
            sender=sender,
            identity=key(app, tenant, sender),
            id=key(app, tenant, sender, "action", token, parent, "valid" if valid else "invalid", *options),
            kind="action",
            action=token,
            chat=context.get("open_chat_id", ""),
            group=False,
            thread="",
            message=parent,
            parent=parent,
            choices=options,
        )
    if event_type != "im.message.receive_v1":
        return None
    author, msg = event.get("sender") or {}, event.get("message") or {}
    sender = (author.get("sender_id") or {}).get("open_id")
    if author.get("sender_type") != "user" or not sender or sender == bot_id:
        return None
    chat, message = msg.get("chat_id"), msg.get("message_id")
    if not chat or not message or msg.get("chat_type") not in {"p2p", "group"}:
        return None
    group = msg["chat_type"] == "group"
    mentions = [
        m
        for m in msg.get("mentions") or []
        if isinstance(m, dict)
        and bot_id
        and (m.get("id") or {}).get("open_id") == bot_id
    ]
    if group and (not mentions or (chat not in config.groups and not config.group_discovery)):
        return None
    try:
        body = json.loads(msg.get("content") or "{}")
    except (ValueError, TypeError):
        body = {}
    if not isinstance(body, dict):
        body = {}
    item = dict(
        id=key(app, tenant, message),
        app=app,
        tenant=tenant,
        identity=key(app, tenant, sender),
        sender=sender,
        message=message,
        chat=chat,
        group=group,
        thread=msg.get("thread_id") or "",
        parent=msg.get("parent_id") or msg.get("root_id") or "",
    )
    if msg.get("message_type") == "file" and body.get("file_key"):
        return dict(
            item,
            kind="file",
            file_key=body["file_key"],
            filename=re.split(r"[/\\]", str(body.get("file_name", "")))[-1][:240],
        )
    question = visible_text(msg.get("message_type"), body)
    for mention in mentions:
        if mention.get("key"):
            question = question.replace(mention["key"], "").strip()
    match = re.fullmatch(r"绑定\s+([A-Fa-f0-9]{16})", question)
    if match and not group:
        return dict(item, kind="bind", code_digest=key(match[1].upper()))
    if question == "新对话":
        return dict(item, kind="new")
    if not group and question.casefold() in {"菜单", "快捷菜单", "/menu"}:
        return dict(item, kind="menu", menu="ds_home")
    if not question or len(question) > 20000 or question.startswith("绑定 "):
        return dict(item, kind="unsupported")
    return dict(item, kind="question", text=question)


def _plain(content, length=3000):
    return {"tag": "plain_text", "content": content[:length]}


def _text(content):
    return {"tag": "div", "text": _plain(content)}


def _fold(title, content):
    return {"tag": "collapsible_panel", "expanded": False,
            "header": {"title": _plain(title)}, "elements": [_text(content)]}


def _button(label, token, *, type_="default", width="default"):
    return {"tag": "button", "text": _plain(label, 80), "type": type_, "width": width,
            "behaviors": [{"type": "callback", "value": {"ds_action": token}}]}


def _button_row(buttons, *, emphasize=False):
    return {"tag": "column_set", "flex_mode": "flow", "horizontal_spacing": "medium",
            "columns": [
                {"tag": "column", "width": "auto", "elements": [
                    _button(label, token, type_="primary" if emphasize and i == 0 else "default")
                ]}
                for i, (label, token) in enumerate(buttons)
            ]}


def card(title, text, buttons=(), link=None, *, steps=None, rich=False, details=None,
         followups=(), feedback=(), filter_form=None, answer_markdown=False, subtitle=None,
         primary_action=None, menu_groups=(), charts=(), mention=None):
    elements = [_text(subtitle)] if subtitle else []
    if mention:
        # Card markdown mentions use the Feishu open_id directly; do not accept
        # display names or @all here.
        elements.append({"tag": "markdown", "content": f'<at id="{mention}"></at>'}
                        if rich else
                        {"tag": "div", "text": {"tag": "lark_md", "content": f'<at id="{mention}"></at>'}})
    if answer_markdown:
        body = format_answer(text)
        elements.append({"tag": "markdown", "content": body.rich} if rich else _text(body.plain))
    else:
        elements.append(_text(text))
    # Charts are pre-authorized PNG artifacts uploaded by the connector. The
    # image element is supported by both card schemas; a failed upload simply
    # omits the image rather than failing the answer.
    for chart in charts:
        if not isinstance(chart, dict) or not chart.get("img_key"):
            continue
        elements.append({"tag": "img", "img_key": chart["img_key"],
                         "alt": _plain(chart.get("alt") or "分析图表", 120)})
    header = {"template": "blue", "title": _plain(title)}
    if rich:
        if primary_action:
            elements.append(_button(*primary_action, type_="primary", width="fill"))
        elements.extend(_button(label, token, width="fill") for label, token in buttons)
        if link:
            elements.append({"tag": "button", "text": _plain("在工作台打开"),
                             "type": "default" if primary_action else "primary",
                             "behaviors": [{"type": "open_url", "default_url": link}]})
        if details:
            elements.append(_fold("相关数据", details))
        if followups:
            elements.extend((
                {"tag": "hr"},
                {"tag": "markdown", "content": "**接着问**"},
                _button_row(followups, emphasize=True),
            ))
        for label, actions in menu_groups:
            elements.extend(({"tag": "hr"}, _text(label), _button_row(actions)))
        if filter_form:
            label, options, token = filter_form
            elements.append({"tag": "form", "name": "ds_filter", "elements": [
                {"tag": "multi_select_static", "name": "choices", "width": "fill",
                 "placeholder": _plain(label), "required": True,
                 "options": [{"text": _plain(value), "value": option} for option, value in options.items()]},
                {**_button("查询所选项", token, type_="primary"), "name": "run_filter",
                 "form_action_type": "submit"},
            ]})
        if steps:
            elements.append(_fold("执行步骤", steps))
        if feedback:
            elements.append({"tag": "column_set", "columns": [
                {"tag": "column", "width": "auto", "elements": [_button(label, token)]}
                for label, token in feedback
            ]})
        return {"schema": "2.0", "config": {"update_multi": True},
                "header": header, "body": {"elements": elements}}

    if details:
        elements.append(_text(details))
    if steps:
        elements.append(_text(steps))
    for lead, group in ((None, (primary_action,) if primary_action else ()), (None, buttons),
                        *menu_groups, ("接着问", followups), (None, feedback)):
        if not group:
            continue
        actions = [
            {
                "tag": "button",
                "text": _plain(label, 80),
                "value": {"ds_action": token},
                **({"type": "primary"} if primary_action and token == primary_action[1] else {}),
            }
            for label, token in group
        ]
        if lead:
            elements.append(_text(lead))
        for start in range(0, len(actions), 4):
            elements.append({"tag": "action", "actions": actions[start:start + 4]})
    if link:
        elements.append({"tag": "action", "actions": [
            {
                "tag": "button",
                "text": {"tag": "plain_text", "content": "在工作台打开"},
                "url": link,
            }
        ]})
    return {
        "config": {"wide_screen_mode": True, "update_multi": True},
        "header": header,
        "elements": elements,
    }


def card_text(body):
    elements = body.get("body", body)["elements"]
    lines = [body["header"]["title"]["content"]]
    for element in elements:
        if element["tag"] in {"div", "button"}:
            lines.append(element["text"]["content"])
        if element["tag"] == "markdown":
            lines.append(format_answer(element["content"], limit=5000).plain)
        if element["tag"] == "collapsible_panel":
            lines.extend(child["text"]["content"] for child in element["elements"] if child["tag"] == "div")
        if element["tag"] == "action":
            lines.extend(item["text"]["content"] for item in element["actions"] if "value" in item)
    return "\n\n".join(lines)[:5000]
