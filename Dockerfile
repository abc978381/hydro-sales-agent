FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api ./api
COPY core ./core
COPY data/hydroenergiser.json data/hydrosoft.json ./data/
COPY spatial_engine/groundwater_index.pkl ./spatial_engine/
COPY frontend ./frontend

RUN useradd --create-home appuser
USER appuser

EXPOSE 8000
# Most hosts (Render, Railway, Fly, HF Spaces) inject $PORT.
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
