
from collections.abc import Sequence
from dataclasses import dataclass
import json
from typing import Literal

from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, Field

from app import providers as provider_module
from app.budget import DailyBudget, estimate_cost_usd
from app.providers import LLMProvider
from app.stream import explain_stream


@dataclass
class StreamSettings:
    ttft_timeout_s: float = 2.0
    total_timeout_s: float = 20.0
    max_output_tokens: int = 400


class ExplainRequest(BaseModel):
    clause_text: str = Field(min_length=1, max_length=8000)
    language: Literal["ar", "en"]


def create_app(
    providers: Sequence[LLMProvider],
    budget: DailyBudget,
    settings: StreamSettings | None = None
) -> FastAPI:

    app = FastAPI()

    if settings is None:
        settings = StreamSettings()

    @app.post("/v1/clauses/explain")
    async def explain_clause(
        body: ExplainRequest,
        tenant: str = Header(
            ...,
            alias="X-Tenant-ID",
            min_length=1,
            max_length=64
        )
    ):

        prompt = provider_module.build_prompt(
            body.clause_text,
            body.language
        )

        if providers:
            cheapest_estimate = min(
                estimate_cost_usd(
                    provider,
                    prompt,
                    settings.max_output_tokens
                )
                for provider in providers
            )

            if budget.remaining(tenant) < cheapest_estimate:
                return JSONResponse(
                    status_code=429,
                    media_type="application/problem+json",
                    content={
                        "type": "/problems/budget-exhausted",
                        "title": "Daily AI budget exhausted",
                        "status": 429
                    }
                )

        
        async def generate_events():
            async for event in explain_stream(
                prompt,
                providers,
                tenant=tenant,
                budget=budget,
                ttft_timeout_s=settings.ttft_timeout_s,
                total_timeout_s=settings.total_timeout_s,
                max_output_tokens=settings.max_output_tokens
            ):
                data = json.dumps(event.data, ensure_ascii=False)

                yield (
                    f"event: {event.kind}\n"
                    f"data: {data}\n\n"
                )


        return EventSourceResponse(generate_events())

    return app
