"""Prompt version resolution and the opt-in task override."""

from pathlib import Path

import pytest

from src.prompt_loader import PROMPT_ROOT, load_role_prompt
from src.storage import StoreError


def test_default_prompt_is_unchanged():
    text, path = load_role_prompt('main', compact=False)
    assert path == PROMPT_ROOT / 'reference/main.txt'
    assert text == (PROMPT_ROOT / 'reference/main.txt').read_text(encoding='utf-8')


def test_compact_prompt_uses_current_file():
    text, path = load_role_prompt('analyst', compact=True)
    assert path == PROMPT_ROOT / 'analyst.txt'
    assert text


def test_v1_snapshot_matches_current_files():
    for role in ('main', 'analyst', 'report_designer', 'planner', 'retriever', 'sql_analyst', 'verifier'):
        snapshot, _ = load_role_prompt(role, compact=True, version='v1')
        current, _ = load_role_prompt(role, compact=True)
        assert snapshot == current, role


def test_v2_changes_only_the_main_prompt():
    v2, _ = load_role_prompt('main', compact=True, version='v2')
    v1, _ = load_role_prompt('main', compact=True, version='v1')
    assert v2 != v1
    assert 'v2 候选' in v2
    analyst_v2, _ = load_role_prompt('analyst', compact=True, version='v2')
    analyst_v1, _ = load_role_prompt('analyst', compact=True, version='v1')
    assert analyst_v2 == analyst_v1


def test_missing_version_fails_closed():
    with pytest.raises(StoreError) as exc:
        load_role_prompt('main', compact=True, version='does-not-exist')
    assert exc.value.code == 'prompt_version_missing'


def test_path_like_version_is_rejected():
    with pytest.raises(StoreError) as exc:
        load_role_prompt('main', compact=True, version='../secret')
    assert exc.value.code == 'prompt_version_invalid'


def test_unknown_role_is_rejected():
    with pytest.raises(StoreError) as exc:
        load_role_prompt('../../etc/passwd', compact=True)
    assert exc.value.code == 'prompt_role_unknown'


def test_message_request_accepts_and_validates_prompt_version():
    from src.schemas import MessageRequest
    assert MessageRequest(content='q', prompt_version='v1').prompt_version == 'v1'
    with pytest.raises(Exception):
        MessageRequest(content='q', prompt_version='../bad')