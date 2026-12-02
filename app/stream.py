
import asyncio
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field

from app.budget import DailyBudget, estimate_cost_usd, actual_cost_usd
from app.providers import LLMProvider, ProviderError


@dataclass(frozen=True)
class Event:
    kind: str
    data: dict = field(default_factory=dict)


async def explain_stream(
    prompt: str,
    providers: Sequence[LLMProvider],
    *,
    tenant: str,
    budget: DailyBudget,
    ttft_timeout_s: float,
    total_timeout_s: float,
    max_output_tokens: int
) -> AsyncIterator[Event]:

    loop = asyncio.get_running_loop()
    deadline = loop.time() + total_timeout_s
    affordable_count = 0

    for provider in providers:

        if loop.time() >= deadline:
            yield Event("error", {
                "code": "deadline_exceeded",
                "partial": False
            })
            return

        reserved = estimate_cost_usd(
            provider, prompt, max_output_tokens
        )

        if not budget.try_reserve(tenant, reserved):
            continue

        affordable_count += 1

        stream = None
        output_tokens = 0
        success = False
        final_error = None

        try:
            stream = provider.stream(prompt, max_output_tokens)
            iterator = stream.__aiter__()

            remaining = deadline - loop.time()

            if remaining <= 0:
                final_error = {
                    "code": "deadline_exceeded",
                    "partial": False
                }
            else:
                timeout = min(ttft_timeout_s, remaining)

                try:
                    first_token = await asyncio.wait_for(
                        anext(iterator),
                        timeout=timeout
                    )

                except asyncio.TimeoutError:
                    if loop.time() >= deadline:
                        final_error = {
                            "code": "deadline_exceeded",
                            "partial": False
                        }

                except (ProviderError, StopAsyncIteration):
                    pass

                else:
                    output_tokens = 1

                    yield Event("meta", {
                        "provider": provider.name
                    })

                    yield Event("token", {
                        "text": first_token
                    })

                    while True:
                        remaining = deadline - loop.time()

                        if remaining <= 0:
                            final_error = {
                                "code": "deadline_exceeded",
                                "partial": True
                            }
                            break

                        try:
                            token = await asyncio.wait_for(
                                anext(iterator),
                                timeout=remaining
                            )

                        except asyncio.TimeoutError:
                            final_error = {
                                "code": "deadline_exceeded",
                                "partial": True
                            }
                            break

                        except StopAsyncIteration:
                            success = True
                            break

                        except ProviderError:
                            final_error = {
                                "code": "upstream_interrupted",
                                "partial": True
                            }
                            break

                        output_tokens += 1

                        yield Event("token", {
                            "text": token
                        })

        finally:
            try:
                if stream is not None:
                    close = getattr(stream, "aclose", None)

                    if close is not None:
                        await close()

            finally:
                actual = actual_cost_usd(
                    provider, prompt, output_tokens
                )

                budget.settle(
                    tenant,
                    reserved,
                    actual
                )

        if success:
            actual = actual_cost_usd(
                provider, prompt, output_tokens
            )

            yield Event("done", {
                "provider": provider.name,
                "output_tokens": output_tokens,
                "cost_usd": actual
            })
            return

        if final_error is not None:
            yield Event("error", final_error)
            return

    if affordable_count == 0:
        yield Event("error", {
            "code": "budget_exhausted"
        })
    else:
        yield Event("error", {
            "code": "all_providers_failed"
        })
