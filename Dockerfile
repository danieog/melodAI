# One target per service, each with only its own dependencies.
# Ingestion needs nothing beyond the standard library.
FROM python:3.13-slim AS base
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
RUN useradd --create-home melodai

FROM base AS ingestion
RUN mkdir /catalog && chown melodai /catalog
COPY src src
COPY data data
USER melodai
CMD ["python", "-m", "melodai.ingest", "--out", "/catalog/catalog.json"]

FROM base AS retrieval
COPY requirements/retrieval.txt requirements.txt
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt
# Bake the embedding model into the image so new replicas need no download.
ENV HF_HOME=/app/model-cache
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')" \
    && chown -R melodai /app/model-cache
ENV HF_HUB_OFFLINE=1
COPY src src
USER melodai
CMD ["uvicorn", "melodai.services.retrieval_api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8001"]

FROM base AS ranking
COPY requirements/ranking.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY src src
USER melodai
CMD ["uvicorn", "melodai.services.ranking_api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

FROM base AS web
COPY requirements/web.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY src src
ENV HOST=0.0.0.0 PORT=8501
USER melodai
CMD ["python", "src/app.py"]
