FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml ./
COPY src/candidate_agent/ ./src/candidate_agent/
RUN python -m pip install --no-cache-dir . \
    && mkdir -p /app/data /app/private

USER 10001:10001
CMD ["python", "-m", "candidate_agent.ops", "serve-paid", "--authorization-file", "/app/data/paid-startup"]
