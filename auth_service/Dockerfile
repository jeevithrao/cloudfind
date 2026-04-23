FROM python:3.11-slim
WORKDIR /app
COPY auth_service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY auth_service/ .
COPY shared_db/ ./shared_db/
COPY init_db.py .
RUN mkdir -p /app/data
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
