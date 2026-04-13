FROM python:3.11-slim
WORKDIR /app
COPY shared/ ./shared/
COPY tools_services/emailing/ ./tools_services/emailing/
RUN pip install --no-cache-dir fastapi==0.115.0 uvicorn==0.30.6 pydantic==2.8.2 pydantic-settings==2.4.0
EXPOSE 8012
CMD ["uvicorn", "tools_services.emailing.main:app", "--host", "0.0.0.0", "--port", "8012"]
