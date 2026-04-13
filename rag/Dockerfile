FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*
COPY shared/ ./shared/
COPY rag/ ./rag/
COPY rag/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
EXPOSE 8002
CMD ["uvicorn", "rag.main:app", "--host", "0.0.0.0", "--port", "8002"]
