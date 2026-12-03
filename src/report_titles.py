"""Choose a report name from verified report content."""

import re


_GENERIC = {
    "report", "analysis report", "html报告", "excel报告", "xlsx报告", "报告", "分析报告", "数据分析报告",
    "结果", "分析结果", "结果明细", "指标汇总", "结论", "摘要", "报告摘要", "主要发现", "概览",
    "结果概览", "报告概览", "图表", "图表分析", "数据质量", "数据质量与局限", "来源与可追溯信息",
    "result", "results", "data", "summary", "conclusion", "analysis", "overview",
}
_INSTRUCTION = re.compile(
    r"^(?:请帮我|帮我|请|我想|我要|能否|可以|只)?\s*(?:把|将|根据|基于|使用|用|生成|制作|导出|整理|输出|领取|下载|修改|重命名).*"
    r"(?:报告|\bhtml\b|\bxlsx\b|\bexcel\b)", re.I
)


def _clean_label(value):
    return " ".join(value.split()).strip(" .。:：-") if isinstance(value, str) else ""


def usable_report_title(value, request=""):
    label = re.sub(r"\.(?:html|xlsx)$", "", _clean_label(value), flags=re.I)
    if not label or label.casefold() in _GENERIC:
        return ""
    if label == _clean_label(request) and re.search(r"[?？]|(?:是多少|多少|如何|怎么)$", label):
        return ""
    if _INSTRUCTION.match(label) or re.match(r"^(?:please\s+)?(?:generate|create|export|download)\b", label, re.I):
        return ""
    if not any(char.isalpha() for char in label):
        return ""
    return label


def report_content_title(presentation, charts, sources, analyses, *, request=""):
    """Read sources of meaning in the order used by the HTML and IM delivery."""
    title = usable_report_title(presentation.get("title"), request)
    if title:
        return title

    for item, field in ((charts, "title"), (presentation.get("sections", []), "heading")):
        for row in item:
            if not row.get("visible", True):
                continue
            label = usable_report_title(row.get(field), request)
            if label and len(label) <= 64:
                return label if label.endswith("报告") else label + "分析报告"

    summary = presentation.get("summary") or ""
    opening = re.split(r"[，,。！？!?；;\n]", summary, maxsplit=1)[0]
    opening = re.split(r"为\s*(?=[\d+-])|[=:：]\s*(?=[\d+-])", opening, maxsplit=1)[0]
    label = usable_report_title(opening, request)
    if (label and len(label) <= 36 and not re.search(r"本报告|已验证|已完成|已保存|未登记|^结果|来自授权", label)
            and not re.search(r"\d+", label)):
        return label if label.endswith("报告") else label + "分析报告"

    source = ""
    for item in sources:
        name = re.sub(r"\.(?:csv|xlsx?|html?|md|txt)$", "", _clean_label(item.get("name")), flags=re.I)
        source = usable_report_title(name, request)[:32]
        if source:
            break
    metric = ""
    for analysis in analyses:
        for key, definition in analysis.metric_definitions.items():
            name = definition.get("name") if isinstance(definition, dict) else None
            if not name and re.search(r"^(?:result_rows|row_count|row_total|total_rows|observations|output_rows)$", key):
                continue
            metric = usable_report_title(name or key.replace("_", " "), request)[:30]
            if metric:
                break
        if metric:
            break
    if source or metric:
        return " · ".join(dict.fromkeys(value for value in (source, metric) if value)) + "分析报告"
    return "数据分析报告"
