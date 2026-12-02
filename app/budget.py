
from collections.abc import Callable
from datetime import UTC, date, datetime
from threading import Lock

from app.providers import LLMProvider


def estimate_cost_usd(provider: LLMProvider, prompt: str, max_output_tokens: int) -> float:
    input_cost = provider.count_tokens(prompt) * provider.price_in_per_mtok
    output_cost = max_output_tokens * provider.price_out_per_mtok
    return (input_cost + output_cost) / 1_000_000


def actual_cost_usd(provider: LLMProvider, prompt: str, output_tokens: int) -> float:
    input_cost = provider.count_tokens(prompt) * provider.price_in_per_mtok
    output_cost = output_tokens * provider.price_out_per_mtok
    return (input_cost + output_cost) / 1_000_000


class DailyBudget:
    def __init__(
        self,
        limit_usd: float,
        today: Callable[[], date] = lambda: datetime.now(UTC).date()
    ):
        self.limit_usd = limit_usd
        self.today = today
        self.spending = {}
        self.pending = {}
        self.lock = Lock()

    def remaining(self, tenant: str) -> float:
        key = (tenant, self.today())

        with self.lock:
            spent = self.spending.get(key, 0.0)
            return max(0.0, self.limit_usd - spent)

    def try_reserve(self, tenant: str, amount: float) -> bool:
        current_date = self.today()
        key = (tenant, current_date)

        with self.lock:
            spent = self.spending.get(key, 0.0)

            if amount > self.limit_usd - spent:
                return False

            self.spending[key] = spent + amount

            pending_key = (tenant, amount)
            self.pending.setdefault(pending_key, []).append(current_date)

            return True

    def settle(self, tenant: str, reserved: float, actual: float) -> None:
        pending_key = (tenant, reserved)

        with self.lock:
            dates = self.pending.get(pending_key)

            if dates:
                reserved_date = dates.pop(0)

                if not dates:
                    del self.pending[pending_key]
            else:
                reserved_date = self.today()

            key = (tenant, reserved_date)
            spent = self.spending.get(key, 0.0)

            self.spending[key] = max(0.0, spent - reserved) + actual
