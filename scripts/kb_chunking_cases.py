"""Frozen synthetic policy corpus with version- and source-bound answer labels."""

from html import escape
from hashlib import sha256


TOPICS = (
    ('returns', '跨境退货', '已签收并保留运单的订单', '冷链商品', '售后组长', 24, 48),
    ('repair', '设备报修', '装有资产编号的生产设备', '外包租赁设备', '维修主管', 12, 18),
    ('invoice', '电子开票', '企业实名且已付款的订单', '海外免税订单', '税务专员', 36, 42),
    ('freight', '运费复核', '已入账且带承运记录的运费', '自提订单', '物流主管', 20, 26),
    ('stock', '库存调整', '完成盘点并已登记的库存', '寄售库存', '仓储主管', 14, 22),
    ('reconcile', '销售对账', '已过账且能匹配流水的交易', '测试账号交易', '财务主管', 30, 54),
    ('quality', '质量申诉', '附原始检测记录的批次', '未入库的样品', '质控组长', 16, 32),
    ('privacy', '权限变更', '完成岗位核验的在职成员', '临时协作人员', '安全专员', 8, 10),
    ('payment', '支付核对', '有平台交易凭证的支付单', '线下现金支付单', '结算主管', 15, 27),
    ('warranty', '保修申请', '在保修期且有购买凭证的设备', '人为拆卸的设备', '服务经理', 21, 33),
    ('delivery', '交付延期', '已签约且登记里程碑的项目', '暂停交付的项目', '交付经理', 28, 40),
    ('refund', '退款复审', '已关闭且有退款流水的工单', '试运行工单', '风险主管', 19, 31),
)

_FILLER = (
    '经办人员应完整填写工单信息，确保来源资料清晰可读。录入后需要将相关文件附在同一工单，方便接手人员快速复现处理经过。',
    '同一业务单据在多个系统出现时，应先确认记录是否属于同一次操作，核对标识后继续处理，保留能够识别来源的登记信息。',
    '业务表中的时间使用已批准的登记值，发现来源不同或含义不同的时间字段时，应记录差异，并请对应人员说明字段含义。',
    '处理过程中应保留附件提交与签收记录，必要的说明可纳入工单。信息修改需要留下变更记录并注明修改依据，便于后续复核。',
    '统计时将已经处理与仍在处理的事项单独列示，检查重复记录、空白值和无法归类的异常状态。例外情况应在任务记录中说明。',
    '材料归档人员应关注文档目录、关键字及访问范围是否一致。发现重复文件或文件被覆盖时，应保留有效版本的登记证据。',
    '工作交接以公开的工单摘要为来源，写明已办事项和仍待确认的事项。交接完成后确认所涉材料的状态，并记录后续联系人。',
    '培训人员可以按业务类别抽取匿名工单，用于说明日志字段和审计过程。培训材料保留模板字段，并删除个人姓名与凭证号码。',
    '例行审核时检查工单附件的格式、命名和完整性。附件涉及跨部门资料时，应登记共享来源并向接收方说明材料的适用范围。',
    '每次任务结束后可记录需要补充的说明及潜在流程问题。统计汇总时同时保留字段释义和原始记录存放位置供复查。',
)


def corpus():
    documents, cases = {}, []
    development = {'returns', 'repair', 'invoice', 'freight', 'stock', 'reconcile', 'quality'}
    for index, (family, title, scope, exclusion, owner, early, late) in enumerate(TOPICS):
        for second, value in enumerate((early, late)):
            key = f'{family}-{second + 1}'
            other = f'{family}-{2 - second}'
            period = '2025年下半年' if second else '2025年上半年'
            version = f'{title}制度（{period}）'
            fields = {
                '有效期': (period, f'有效期为{period}'),
                '受理时限': (f'{value}小时', f'受理时限为{value}小时'),
                '适用范围': (scope, f'适用范围为{scope}'),
                '不适用对象': (exclusion, f'不适用对象为{exclusion}'),
                '复核人': (owner, f'复核人为{owner}'),
                '归档期限': (f'{3 + index % 5 + second}工作日', f'归档期限为{3 + index % 5 + second}工作日'),
                '超期动作': ('登记升级工单', '超期动作是登记升级工单'),
            }
            # Alternate long continuous text, wrapped prose and marked structural blocks.
            filler = _FILLER[index % len(_FILLER):] + _FILLER[:index % len(_FILLER)]
            process = [f'{title}登记与校验。{line}' for line in filler[:5]]
            archival = [f'{title}归档与审核。{line}' for line in filler[5:]]
            distractors = ['页面体验回访用于核对培训资料的可读性。' + line for line in filler[::2]]
            lines = [f'{version}。{fields["有效期"][1]}。{filler[0]}{filler[1]}',
                     ''.join(process[:3]) + f'{title}受理规则。{fields["受理时限"][1]}。' + ''.join(process[3:]),
                     f'{fields["适用范围"][1]}。'+''.join(distractors)+f'{fields["不适用对象"][1]}。{filler[5]}',
                     ''.join(archival[:3])+f'{fields["复核人"][1]}。{fields["归档期限"][1]}。'+''.join(archival[3:]),
                     f'工单异常处理。{fields["超期动作"][1]}。{filler[8]}{filler[9]}']
            suffix = ('md', 'txt', 'html')[index % 3]
            if suffix == 'md':
                raw = '## ' + lines[0] + '\n' + ''.join(lines[1:3]) + '\n\n## 复核与归档\n' + ''.join(lines[3:])
            elif suffix == 'html':
                raw = '<h2>' + escape(lines[0]) + '</h2><p>' + escape(''.join(lines[1:3])) + '</p><p>' + escape(''.join(lines[3:])) + '</p>'
            else:
                raw = '\n'.join([lines[0], ''.join(lines[1:3]), ''.join(lines[3:])])
            filename = f'{key}.{suffix}'
            documents[key] = {'name': filename, 'body': raw, 'sha256': sha256(raw.encode()).hexdigest()}

            templates = [
                (f'{version}规定多少小时内受理？请给受理时限。', ['受理时限'], 'answer', 'single'),
                (f'{version}里受理适用于哪些对象，排除哪些对象？给出适用范围及不适用对象。',
                 ['适用范围', '不适用对象'], 'answer', 'cross_clause'),
                (f'{version}的实际生效期、复核人和归档期限分别是什么？',
                 ['有效期', '复核人', '归档期限'], 'answer', 'version'),
                (f'{version}里多少小时内受理，超期采取什么动作？',
                 ['受理时限', '超期动作'], 'answer', 'cross_clause'),
                (f'{version}规定每单补偿多少钱？', ['每单补偿'], 'insufficient', 'no_answer') if not second else
                (f'{title}在2025年的受理时限是多少？上下半年都有资料，我还没确定要核查哪个期间，请先问我选择。',
                 ['受理时限'], 'clarify', 'missing_version') if index in {2,5,8,11} else
                (f'只看已授权文档，{version}规定多少小时内受理？', ['受理时限'], 'insufficient', 'restricted'),
            ]
            for number, (query, keys, action, category) in enumerate(templates, 1):
                facts = [{'key': f, 'value': fields[f][0], 'doc': key, 'quote': fields[f][1]}
                         for f in keys] if action == 'answer' else []
                cases.append(dict(id=f'{key}-{number}', family=family, category=category, query=query,
                                  split='dev' if family in development else 'heldout', status=action,
                                  keys=keys, facts=facts, files=[other] if category == 'restricted' else [key, other]))
    return documents, cases
