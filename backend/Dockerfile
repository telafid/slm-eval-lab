FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY slm_eval ./slm_eval
RUN pip install --no-cache-dir .

ENV DEMO_MODE=1 \
    DEMO_PACE_MS=45 \
    DATABASE_PATH=/data/results.sqlite \
    DATA_DIR=/data \
    OLLAMA_HOST=http://127.0.0.1:11434

EXPOSE 8000
CMD ["slm-eval", "serve", "--host", "0.0.0.0", "--port", "8000"]
