FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.8.13 /uv /uvx /bin/

WORKDIR /code

RUN useradd --create-home --uid 10001 appuser

COPY ./pyproject.toml ./README.md ./uv.lock* ./

COPY ./voyage_gate ./voyage_gate

RUN uv sync --frozen --no-dev

ENV PATH="/code/.venv/bin:$PATH"

ARG AGENT_VERSION=0.1.0
ENV AGENT_VERSION=${AGENT_VERSION}

USER appuser

EXPOSE 8080

CMD ["uvicorn", "voyage_gate.fast_api_app:app", "--host", "0.0.0.0", "--port", "8080"]
