FROM python:3.12-slim

WORKDIR /app

RUN useradd --create-home --uid 10001 uiuser

RUN pip install --no-cache-dir \
    "fastapi>=0.115.0" \
    "uvicorn[standard]>=0.32.0" \
    "httpx>=0.27.0" \
    "google-auth>=2.35.0" \
    "pydantic>=2.9.0" \
    "python-dotenv>=1.0.1"

COPY ./frontend /app/frontend

USER uiuser

EXPOSE 8080

CMD ["uvicorn", "frontend.main:app", "--host", "0.0.0.0", "--port", "8080"]
