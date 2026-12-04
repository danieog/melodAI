FROM python:3.13-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

# Bake the embedding model into the image so new replicas start quickly.
ENV HF_HOME=/app/model-cache
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

COPY src src
COPY data data
RUN useradd --create-home melodai && chown -R melodai /app
USER melodai
ENV PYTHONPATH=/app/src
