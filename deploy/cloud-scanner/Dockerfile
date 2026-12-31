FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    CLAMAV_SOCKET_PATH=/run/clamav/clamd.ctl

RUN apt-get update \
    && apt-get install -y --no-install-recommends clamav-daemon clamav-freshclam supervisor tini ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -o clamav -g clamav /run/clamav /var/lib/clamav /opt/rescueiq-scanner

WORKDIR /opt/rescueiq-scanner
COPY requirements.txt ./
RUN pip install --no-cache-dir --requirement requirements.txt

COPY clamd.conf /etc/clamav/clamd.conf
COPY freshclam.conf /etc/clamav/freshclam.conf
COPY supervisord.conf /etc/supervisor/conf.d/rescueiq-cloud-scanner.conf
COPY main.py entrypoint.sh ./
RUN chmod 0555 entrypoint.sh \
    && chown -R clamav:clamav /opt/rescueiq-scanner /run/clamav /var/lib/clamav

USER clamav
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "--", "/opt/rescueiq-scanner/entrypoint.sh"]
