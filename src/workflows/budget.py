"""One atomic task budget shared by isolated node contexts."""
from threading import RLock
from src.agent_support import BudgetExceeded


class WorkflowBudget:
    def __init__(self, max_calls: int, max_tokens: int, max_tools: int, parent=None):
        self.max_calls, self.max_tokens, self.max_tools = max_calls, max_tokens, max_tools
        self.lock = RLock()
        self.calls = self.tokens = self.tools = self.reserved = 0
        self.unknown_usage = 0
        self.parent = parent
        self.on_change = None

    def reserve(self, estimate: int) -> int:
        with self.lock:
            if self.calls >= self.max_calls:
                raise BudgetExceeded('已达到模型调用次数上限，已完成结果保留。', code='model_call_limit')
            if self.tokens + self.reserved + estimate > self.max_tokens:
                code = 'token_limit' if self.tokens >= self.max_tokens else 'token_reservation_limit'
                raise BudgetExceeded('剩余 Token 额度不足以继续模型请求，已完成结果保留。', code=code)
            self.calls += 1
            self.reserved += estimate
            if self.parent:
                try:
                    self.parent.reserve(estimate)
                except BaseException:
                    self.calls -= 1
                    self.reserved -= estimate
                    raise
            if self.on_change:
                self.on_change(self.snapshot())
            return estimate

    def settle(self, reservation: int, usage: int | None):
        with self.lock:
            if self.parent:
                self.parent.settle(reservation, usage)
            self.reserved -= reservation
            if usage is None:
                self.unknown_usage += 1
                self.tokens += reservation  # retain the estimate, never treat unknown as zero
            else:
                self.tokens += max(0, usage)
            if self.on_change:
                self.on_change(self.snapshot())

    def tool(self):
        with self.lock:
            if self.tools >= self.max_tools:
                raise BudgetExceeded('已达到共享工具调用上限。', code='tool_call_limit')
            if self.parent:
                self.parent.tool()
            self.tools += 1

    def snapshot(self):
        with self.lock:
            return dict(model_calls=self.calls, accounted_tokens=self.tokens,
                        reserved_tokens=self.reserved, tool_calls=self.tools,
                        unknown_usage_calls=self.unknown_usage, token_budget=self.max_tokens,
                        max_model_calls=self.max_calls, accounting='actual_or_conservative_estimate')
