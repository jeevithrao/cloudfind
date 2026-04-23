FROM python:3.11-slim
WORKDIR /app
COPY search_service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY search_service/ .
COPY shared_db/ ./shared_db/
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8003"]
