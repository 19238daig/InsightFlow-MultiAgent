from dataclasses import replace

from src.kb_chunking import Chunking, chunk_ranges, load_chunking, prose_blocks
from scripts.kb_chunking_score import answer_scores, covering_hits


def test_profile_change_affects_signature_and_preserves_source_coverage(tmp_path):
    original = load_chunking(tmp_path/'absent.json')
    changed = replace(original, chunk_size=1200, overlap=360)
    assert original == Chunking() and original.signature() != changed.signature()
    text = ('甲'*310+'。')*8
    ranges = chunk_ranges(text,config=changed)
    assert ranges[0][0]==0 and ranges[-1][1]==len(text)
    assert all(0 < end-start <= 1200 for start,end in ranges)
    assert all(c < a <= b < d and b-a <= 360 for (c,b),(a,d) in zip(ranges,ranges[1:]))


def test_structure_reflows_wrapped_lines_with_source_offsets():
    text='  # 第1节\n第一行\n第二行\n\n- 条件\n补充说明'
    blocks=list(prose_blocks(text,'section'))
    assert [b for _,_,b in blocks]==['# 第1节\n第一行\n第二行','- 条件\n补充说明']
    assert all(text[start:start+len(block)]==block for _,start,block in blocks)


def test_refuses_negated_or_stale_policy_evidence():
    fact=dict(key='周期',value='季度',start=3,end=10,doc='current',sha256='new')
    case=dict(facts=[fact],status='answer')
    stale=dict(file_id='current',hash='old',source_start=0,text='周期要求按季度核对。')
    partial=dict(file_id='current',hash='new',source_start=0,text='周期要求按')
    rest=dict(file_id='current',hash='new',source_start=5,text='季度核对。')
    assert covering_hits(fact,[stale,partial])==[]
    assert covering_hits(fact,[partial,rest])==[1,2]
    payload=dict(status='answer',claims=[dict(key='周期',value='不按季度，应按月度',citations=['E1'])])
    score=answer_scores(case,payload,[stale],{'current'})
    assert not score['correct'] and score['verdicts'][0]['status']=='contradicted'
    payload['claims'][0]['value']='季度'
    score=answer_scores(case,payload,[stale],{'current'})
    assert score['correct'] and score['verdicts'][0]['status']=='unsupported'
