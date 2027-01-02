#!/bin/sh
set -eu

: "${RESCUEIQ_CLOUD_SCANNER_TOKEN:?RESCUEIQ_CLOUD_SCANNER_TOKEN must be configured as a cloud secret}"

# A fresh database is required before clamd starts. Failure to fetch signatures
# aborts container startup; the API never reports READY with no database.
freshclam --config-file=/etc/clamav/freshclam.conf --stdout --verbose

exec /usr/bin/supervisord --nodaemon --configuration=/etc/supervisor/conf.d/rescueiq-cloud-scanner.conf
