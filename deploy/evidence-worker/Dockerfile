FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# The worker does not need root privileges or an inbound listening port.
RUN useradd --system --uid 10001 --create-home rescueiq \
    && chown -R rescueiq:rescueiq /app
USER rescueiq

CMD ["python", "scripts/evidence_worker_loop.py"]
