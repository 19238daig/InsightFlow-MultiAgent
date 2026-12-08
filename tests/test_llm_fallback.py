"""Multi-provider fallback + pricing cost accounting tests (no live calls)."""
import json

from src.config import Settings
from src.llm import FallbackModel
from src.pricing import estimate_cost, load_prices
from src.telemetry import summarize_task


class FakeChat:
    def __init__(self, name, fail=False):
        self.model_name = name
        self.fail = fail
        self.calls = 0

    def invoke(self, *a, **k):
        self.calls += 1
        if self.fail:
            raise TimeoutError('connection error: timed out')
        return f'ok-{self.model_name}'

    def bind_tools(self, tools, **kwargs):
        return FakeChat(self.model_name, self.fail)


def test_report_model_temperature_is_omitted_for_kimi_k3(tmp_path):
    from src.llm import _chat_openai

    settings = Settings(_env_file=None, workspace=tmp_path, api_key='offline', report_temperature=0.1)
    for model, expected in [('kimi-k3', None), ('other-report-model', 0.1)]:
        chat = _chat_openai(settings, 'report_designer', model=model)
        assert chat._default_params.get('temperature') == expected


def test_fallback_switches_on_transient_error():
    model = FallbackModel([FakeChat('primary', fail=True), FakeChat('backup')])
    assert model.invoke('hi') == 'ok-backup'
    assert model.providers[1].calls == 1


def test_non_budgeted_fallback_receipt_matches_the_actual_provider():
    from types import SimpleNamespace
    from src.agent_support import _model_call_with_retry
    events, receipt = [], {}
    def event(kind, _message, **details):
        events.append({'type': kind, **details})

    runtime = SimpleNamespace(event=event, active_model_calls={})
    primary, backup = FakeChat('primary', fail=True), FakeChat('backup')
    model = FallbackModel([primary, backup])
    result = _model_call_with_retry(runtime, 'main', 'request', lambda _: model.invoke('x'),
                                    SimpleNamespace(model=model), attempt_receipt=receipt)
    assert result == 'ok-backup'
    assert [e['model'] for e in events] == ['primary', 'backup']
    assert receipt['model'] == 'backup' and receipt['call_id'] == events[-1]['call_id'] != events[0]['call_id']
    events.append(dict(type='model_usage', call_id=receipt['call_id'], role='main',
                       usage=dict(input_tokens=1,output_tokens=1,total_tokens=2)))
    summary = summarize_task({'status':'succeeded'}, events)
    assert summary['model_calls'] == 2 and summary['unreported_calls'] == 1


def test_fallback_preserves_primary_model_name():
    model = FallbackModel([FakeChat('deepseek-v4.1-flash'), FakeChat('backup')])
    assert model.model_name == 'deepseek-v4.1-flash'


def test_non_transient_error_does_not_failover():
    class Boom(FakeChat):
        def invoke(self, *a, **k):
            raise ValueError('invalid api key for all providers')

    model = FallbackModel([Boom('primary'), FakeChat('backup')])
    try:
        model.invoke('hi')
        assert False, 'should raise'
    except ValueError:
        pass
    assert model.providers[1].calls == 0


def test_bind_tools_rebuilds_fallback():
    model = FallbackModel([FakeChat('a'), FakeChat('b')])
    bound = model.bind_tools([])
    assert isinstance(bound, FallbackModel) and len(bound.providers) == 2


def test_pricing_estimate_and_overrides():
    settings = Settings(workspace='.', _env_file=None)
    settings.pricing_overrides = json.dumps({'custom-model': [1.0, 2.0]})
    assert estimate_cost(settings, 'custom-model', 500_000, 500_000) == 1.5
    # unregistered model => zero, never fabricated
    assert estimate_cost(settings, 'unknown-model', 1_000_000, 1_000_000) is None


def _usage(role, model, call_id, input_tokens, output_tokens):
    return dict(type='model_usage', role=role, model=model, call_id=call_id,
                usage=dict(input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=input_tokens + output_tokens))


def test_telemetry_cost_by_model():
    settings = Settings(workspace='.', _env_file=None)
    settings.pricing_overrides = json.dumps({'deepseek-v4.1-flash': [1.0, 2.0]})
    events = [_usage('main', 'deepseek-v4.1-flash', 'c1', 1_000_000, 1_000_000),
              _usage('analyst', 'unknown-model', 'c2', 500_000, 500_000)]
    task = dict(status='succeeded', created_at='2026-11-02T00:00:00Z',
                finished_at='2026-11-02T00:01:00Z', spec={'request': 'x'})
    summary = summarize_task(task, events, settings=settings)
    assert summary['cost_status'] == 'partial'
    assert summary['cost_by_model']['deepseek-v4.1-flash'] == 3.0  # 1M*1 + 1M*2
    assert summary['cost_usd'] == 3.0  # unknown-model contributes 0


def test_load_prices_ignores_malformed_overrides():
    settings = Settings(workspace='.', _env_file=None)
    settings.pricing_overrides = 'not-json'
    assert load_prices(settings) == {}
