FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN useradd --system --uid 10002 --no-create-home gateway
COPY deploy/realtime-gateway/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY realtime_gateway.py .
USER 10002
EXPOSE 8080
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "64", "--worker-class", "gthread", "--timeout", "0", "--graceful-timeout", "25", "realtime_gateway:app"]
