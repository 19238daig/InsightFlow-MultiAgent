"""Versioned role prompts with a safe default path.

`PROMPT_VERSION` is opt-in. When it is empty the loader reproduces the
existing behavior exactly: compact prompts use `<role>.txt`, older roles may
use `reference/<role>.txt`, and workflow roles use `<role>.txt`.

A version directory may contain only the roles it changes. Missing role files
fall back to the current prompt so a partial A/B version does not remove
unrelated roles.
"""
from __future__ import annotations

import re
from pathlib import Path

from src.storage import StoreError

PROMPT_ROOT = Path(__file__).resolve().parents[1] / 'config' / 'prompts'
ROLES = {'main', 'analyst', 'report_designer', 'planner', 'retriever', 'sql_analyst', 'verifier'}
_VERSION = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$')


def _current(role: str, compact: bool) -> Path:
    legacy = PROMPT_ROOT / 'reference' / f'{role}.txt'
    return PROMPT_ROOT / f'{role}.txt' if compact or not legacy.exists() else legacy


def load_role_prompt(role: str, *, compact: bool, version: str = '') -> tuple[str, Path]:
    if role not in ROLES:
        raise StoreError(f'Unknown prompt role: {role}', 500, 'prompt_role_unknown')
    if version:
        if not _VERSION.fullmatch(version):
            raise StoreError(f'Invalid prompt version: {version}', 500, 'prompt_version_invalid')
        directory = PROMPT_ROOT / 'versions' / version
        if not directory.is_dir():
            raise StoreError(f'Prompt version not found: {version}', 500, 'prompt_version_missing')
        candidate = directory / f'{role}.txt'
        if candidate.is_file():
            return candidate.read_text(encoding='utf-8'), candidate
    path = _current(role, compact)
    if not path.is_file():
        raise StoreError(f'Prompt file not found for role: {role}', 500, 'prompt_missing')
    return path.read_text(encoding='utf-8'), path