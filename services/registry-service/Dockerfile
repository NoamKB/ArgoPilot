# Stage 1 - Build
FROM python:3.12-slim AS build

RUN pip install --no-cache-dir uv 

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev

# Stage 2 - Runtime
FROM python:3.12-slim AS runtime
WORKDIR /app

COPY --from=build /app/.venv /app/.venv
COPY . .

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

