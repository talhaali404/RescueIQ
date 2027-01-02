FROM postgres:17-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv python3-pip ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --create-home --home-dir /home/rescueiq --shell /usr/sbin/nologin rescueiq \
    && mkdir -p /opt/rescueiq-backup \
    && chown -R rescueiq:rescueiq /opt/rescueiq-backup /home/rescueiq

WORKDIR /opt/rescueiq-backup
COPY requirements.txt ./
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --requirement requirements.txt
ENV PATH="/opt/venv/bin:$PATH"

COPY main.py restore.py retention.py replicate.py ./
RUN chown -R rescueiq:rescueiq /opt/rescueiq-backup
USER rescueiq
ENTRYPOINT ["python", "-u", "main.py"]
