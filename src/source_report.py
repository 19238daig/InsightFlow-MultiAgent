"""Conservative presentation-edit route reusing the pinned report and its evidence."""
import re

from src.storage import StoreError


def standard_result_report(request: str) -> bool:
    """Only a formatting-only request, never a new subject/chart/style/edit.

    The complete request must match. Novel business requirements cannot be
    discarded by matching a loose substring such as 'generate report'.
    """
    text = re.sub(r'[\s，。！!,.、：:;；?？]', '', request).casefold()
    chinese = (r'(?:请)?(?:帮我)?(?:(?:根据|基于|使用|把|将)?'
               r'(?:刚才|刚刚|上次|上述|以上|已有|当前|本次)(?:的)?(?:分析结果|分析|结果))?'
               r'(?:生成|制作|导出|整理成|转成|输出)(?:一份|一个)?(?:中文)?'
               r'(?:(?:html|excel|xlsx)(?:和|及|与|/)?)*(?:分析)?报告')
    english = r'(?:please)?(?:generate|create|export)(?:a)?(?:(?:html|excel|xlsx)(?:and|/)?)*(?:analysis)?report(?:from(?:the)?(?:previous|above|existing)results)?'
    return bool(re.fullmatch(chinese, text) or re.fullmatch(english, text))


def latest_analysis_bundle(store, session_id):
    """The latest business turn is the reference. Never jump over a failed or pending turn."""
    for task_id in reversed(store.get_session(session_id).get('tasks', [])):
        task = store.get_task(task_id)
        if task.get('kind', 'message') in {'message', 'business_metric', 'semantic_query', 'mcp_metric'}:
            return list(dict.fromkeys((task.get('result') or {}).get('analysis_ids', []))) if task['status'] == 'succeeded' else []
    return []


def refers_to_latest_report(text):
    plain = text.strip().rstrip('。！？?!').rstrip()
    if '报告' in plain and (_TITLE_EDIT.fullmatch(plain) or _REMOVE.fullmatch(plain) or _REMOVE_SUFFIX.fullmatch(plain)
                           or _RANK_EDIT.fullmatch(re.sub(r'\s+', '', plain).casefold())):
        return True
    return bool(re.search(r'上一份|刚才(?:的)?|上一次(?:的)?|上个|上一个|这份', text)
                and '报告' in text and re.search(r'改|调整|删除|去掉|换|翻译|新增', text))


_RANK_EDIT = re.compile(
        r'(?:请|帮我)?(?:把|将)?(?:上一份|这份|刚才的)?(?:报告(?:里的|中的|的)?)?'
        r'top(\d{1,2})(?:报告)?(?:改成|改为|改|调整为|调整成)top(\d{1,2})')
_TITLE_EDIT = re.compile(
    r'(?:请)?(?:把|将)?(?:这份|上一份)?(?:报告的?)?(?:主标题|标题)\s*(?:改为|改成|修改为|设为|调整为)\s*'
    r'(?:“([^”\n]{1,200})”|「([^」\n]{1,200})」|"([^"\n]{1,200})")'
    r'(?:[，,。]\s*(?:其他|其它|其余)(?:内容)?(?:保留|不变))?')
_REMOVE = re.compile(
    r'(?:请)?(?:删除|移除|去掉|隐藏)(?:这份|上一份)?(?:报告(?:当中|中|内|里)?的?)?'
    r'[“「"]?([^”」"\n]{1,120}?)[”」"]?(?:模块|章节|部分)?')
_REMOVE_SUFFIX = re.compile(
    r'(?:请)?(?:把|将)?(?:这份|上一份)?(?:报告(?:当中|中|内|里)?的?)?'
    r'[“「"]?([^”」"\n]{1,120}?)[”」"]?(?:模块|章节|部分)?(?:也)?(?:删除|移除|去掉|隐藏)')
_LAYOUT = {'数据质量与局限': 'include_quality_and_limitations', '主要发现': 'include_findings',
           '来源与可追溯信息': 'include_sources', '指标汇总': 'include_metrics_summary',
           '结论': 'include_conclusion', '结果明细': 'include_tables', '图表分析': 'include_charts'}


def direct_reports_enabled(store):
    from src.platform_db import workspace_context
    allowed = getattr(store.settings, 'report_direct_edits_workspaces', 'default')
    workspaces = {name.strip() for name in allowed.split(',') if name.strip()}
    return getattr(store.settings, 'report_direct_edits_enabled', True) and (
        not workspaces or (workspace_context.get() or {}).get('id', 'default') in workspaces)


def try_presentation_revision(task, store, event, cancel_check):
    """Apply a single, unambiguous edit to the authorized registered version."""
    text = task.request.strip().rstrip('。！？?!').rstrip()
    rank = _RANK_EDIT.fullmatch(re.sub(r'\s+', '', text).casefold())
    title = _TITLE_EDIT.fullmatch(text)
    remove = _REMOVE.fullmatch(text) or _REMOVE_SUFFIX.fullmatch(text)
    if not any((rank, title, remove)):
        return None
    revision = task.constraints['report_revision']
    enabled = direct_reports_enabled(store)
    event('report_route_candidate', '已识别局部修订请求', candidate='rank' if rank else 'title' if title else 'section',
          pilot=enabled, base_version=revision.get('base_version'),
          analysis_count=len(revision.get('base_analysis_ids') or []))
    if not enabled and not rank:
        return None
    from src.reporting import ReportService
    report_service = ReportService(store)
    base = report_service.read_report(task, revision['base_report_id'])
    if base['hash'] != revision['base_report_hash']:
        raise StoreError('报告版本已变化，请重新选择基准。', 409, 'stale_revision_plan')
    if rank:
        old, new = map(int, rank.groups())
        if not 1 <= new <= 50 or new == old:
            return None
        charts = [c for c in base['charts'] if c['visible'] and (c.get('edit_spec') or {}).get('top_n') == old]
        if len(charts) > 1:
            labels = '、'.join(c['title'] for c in charts)
            return dict(status='waiting_user', final_response=f'有多张 Top {old} 图，请指定图表标题：{labels}',
                        analysis_ids=base['analysis_ids'], report_ids=[])
        if not charts:
            return None
        if new > old and not enabled:
            return dict(status='waiting_user', final_response='扩大排名范围可能需要补查，请确认要使用的范围。',
                        analysis_ids=base['analysis_ids'], report_ids=[])
        change = dict(chart_changes=[dict(chart_id=charts[0]['chart_id'], top_n=new)])
        target = 'chart:' + charts[0]['chart_id']
        answer = f'已将报告的排名展示调整为 Top {new}。'
    elif title:
        new_title = next(part.strip() for part in title.groups() if part is not None)
        if not new_title or new_title == base['presentation']['title']:
            return None
        change, target = dict(title=new_title), 'title'
        answer = f'报告标题已改为“{new_title}”。'
    else:
        heading = remove.group(1).strip()
        option = _LAYOUT.get(heading)
        matches = [s for s in base['presentation']['sections'] if s['heading'] == heading]
        visible_option = option and base['presentation']['layout'].get(option)
        if len(matches) + bool(visible_option) != 1:
            return None
        if visible_option:
            change, target = dict(layout={option: False}), 'layout:' + option
        else:
            change, target = dict(section_edits=[dict(section_heading=heading, remove=True)]), 'section:' + heading
        answer = f'新版报告已移除“{heading}”。'
    if revision.get('targets') and target not in revision['targets']:
        return None
    if cancel_check():
        raise InterruptedError('Report revision cancelled')
    store.update_task(task.task_id, stage='report', stages=['understanding', 'source_selection', 'report'])
    event('agent_assigned', '复用原报告证据，修改指定内容', role='main', target='report_designer')
    result = report_service.generate(task, base['analysis_ids'], base_report_id=base['report_id'],
        formats=task.expected_outputs or base['formats'], **change)
    if result.status != 'completed' or not result.report_ids:
        return None
    return dict(status='completed', final_response=answer + '原报告已保留。',
                analysis_ids=result.analysis_ids, report_ids=result.report_ids, execution_mode='verified_report')
