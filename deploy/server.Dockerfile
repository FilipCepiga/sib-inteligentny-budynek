# Serwer aplikacji SIB (rozdz. 4.2: Python 3.12 + FastAPI) – obraz używany też przez bramę piętra.
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/sib ./sib
ENV SIB_DATA_DIR=/data PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "sib.main:app", "--host", "0.0.0.0", "--port", "8000"]
