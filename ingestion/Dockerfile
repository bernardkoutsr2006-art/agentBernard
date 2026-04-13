FROM python:3.11-slim
WORKDIR /app
RUN apt-get update && apt-get install -y curl && rm -rf /var/lib/apt/lists/*
COPY shared/ ./shared/
COPY ingestion/ ./ingestion/
COPY ingestion/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
EXPOSE 8004
CMD ["uvicorn", "ingestion.main:app", "--host", "0.0.0.0", "--port", "8004"]
