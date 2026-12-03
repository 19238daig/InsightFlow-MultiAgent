"""Render model-authored Markdown into the small formatting subset used in Feishu."""

from dataclasses import dataclass
from html import escape
import re
from textwrap import indent

from markdown_it import MarkdownIt
from markdown_it.tree import SyntaxTreeNode


_PARSER = MarkdownIt("commonmark", {"html": False, "maxNesting": 16})
_URL = re.compile(r"(?i)\b(?:[a-z][a-z0-9+.-]*://|mailto:|www\.)(?!\u200b)")
_MENTION = re.compile(r"</?(?:at|person|link|local_datetime)\b[^<>\n]*>", re.IGNORECASE)
_HEADING = re.compile(r"^(\*{2,3})[ \t]*([一二三四五六七八九十]+、[^\n*]+)(?:$|\n)")
_SECTION_LABEL = re.compile(r"^(?:[一二三四五六七八九十]+、|\d+[、.]\s*)")
_LIMIT_NOTICE = "完整回答已保存在本次工作台对话。"


@dataclass(frozen=True)
class AnswerText:
    rich: str
    plain: str


def _inert_text(text):
    # Keep URL-looking text readable without triggering client-side auto-links.
    text = _URL.sub(lambda match: re.sub(r"[:.]", lambda ch: ch[0] + "\u200b", match[0], count=1), text)
    return _MENTION.sub(lambda match: match[0].replace("<", "‹").replace(">", "›"), text)


def _literal(text, rich):
    text = _inert_text(text)
    if not rich:
        return text
    return re.sub(r"([\\`*_{}\[\]#+!|~])", r"\\\1", escape(text, quote=False))


def _code(text, marker):
    longest = max((len(run) for run in re.findall(re.escape(marker) + "+", text)), default=0)
    return marker * (longest + 1)


def _render(node, rich):
    kind = node.type
    if kind == "text":
        return _literal(node.content, rich)
    if kind in {"softbreak", "hardbreak"}:
        return "  \n" if rich else "\n"
    if kind == "code_inline":
        content = _inert_text(node.content)
        if not rich:
            return content
        delimiter = _code(content, "`")
        return f"{delimiter} {content} {delimiter}"
    if kind in {"fence", "code_block"}:
        content = _inert_text(node.content.rstrip("\n"))
        fence = _code(content, "`") + "``"
        return f"{fence}\n{content}\n{fence}" if rich else content
    if kind == "hr":
        return "---" if rich else ""
    if kind in {"bullet_list", "ordered_list"}:
        start = int(node.attrs.get("start", 1))
        lines = []
        for index, item in enumerate(node.children, start):
            marker = f"{index}. " if kind == "ordered_list" else ("- " if rich else "• ")
            value = _render(item, rich)
            first, _, tail = value.partition("\n")
            lines.append(marker + first + ("\n" + indent(tail, " " * len(marker)) if tail else ""))
        return "\n".join(lines)
    if kind == "image":
        # Keep the alternative text. Never emit an image or its destination.
        return _literal(node.content, rich)
    if kind == "paragraph" and len(node.children) == 1:
        inline = node.children[0]
        # Match the raw line so that an escaped, intentional star stays visible.
        if clipped := _HEADING.fullmatch(inline.content):
            return _literal(clipped[2], rich)
        if rich:
            spans = [child for child in inline.children if child.type != "text" or child.content]
            if len(spans) == 1 and spans[0].type == "strong" and _SECTION_LABEL.match(_render(spans[0], False)):
                return "### " + "".join(_render(child, True) for child in spans[0].children)
    separator = "\n\n" if kind in {"blockquote", "list_item"} else ""
    content = separator.join(_render(child, rich) for child in node.children)
    if rich and content:
        if kind in {"strong", "em"}:
            marker = "**" if kind == "strong" else "*"
            return marker + content + marker
        if kind == "heading":
            return "#" * min(int(node.tag[1:]), 3) + " " + content
        if kind == "blockquote":
            return "\n".join("> " + line for line in content.splitlines())
    return content


def format_answer(text, *, limit=2200):
    """Keep complete blocks within the card budget and escape untrusted markup."""
    source_limit = 16000
    limit = max(64, limit)
    root = SyntaxTreeNode(_PARSER.parse(text[:source_limit]))
    rich_parts, plain_parts = [], []
    length = 0
    truncated = len(text) > source_limit
    for node in root.children:
        plain = _render(node, False).strip()
        rich = _render(node, True).strip()
        if not rich:
            continue
        length += max(len(plain), len(rich)) + (2 if rich_parts else 0)
        if length > limit:
            truncated = True
            if not rich_parts:
                plain = plain[:limit - 32].rstrip()
                rendered = _literal(plain, True)
                while len(rendered) >= limit - 16:
                    plain = plain[:len(plain) // 2].rstrip()
                    rendered = _literal(plain, True)
                rich_parts.append(rendered + "…")
                plain += "…"
                plain_parts.append(plain)
            break
        rich_parts.append(rich)
        if plain:
            plain_parts.append(plain)
    if truncated:
        rich_parts.append(_LIMIT_NOTICE)
        plain_parts.append(_LIMIT_NOTICE)
    return AnswerText("\n\n".join(rich_parts), "\n\n".join(plain_parts))
