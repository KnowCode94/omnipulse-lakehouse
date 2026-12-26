FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

COPY pyproject.toml requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir pandas PyYAML pytest duckdb pyarrow

COPY configs/ ./configs/
COPY contracts/ ./contracts/
COPY sql/ ./sql/
COPY src/ ./src/
COPY scripts/ ./scripts/
COPY tests/ ./tests/

CMD ["python", "-m", "omnipulse.pipeline", "run"]
