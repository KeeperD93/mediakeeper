#!/bin/bash
set -e

# MediaKeeper single-container entrypoint: remap the runtime user, create the data
# dirs and secrets, start PostgreSQL (initialised on first launch), apply the
# migrations, then run uvicorn and the background tasks.

DATA_DIR="/data"
PG_DATA="$DATA_DIR/pg"
PG_PWD_FILE="$DATA_DIR/.pg_password"
JWT_SECRET_FILE="$DATA_DIR/.jwt_secret"
ENCRYPTION_KEY_FILE="$DATA_DIR/.encryption_key"
PG_LOG="$DATA_DIR/logs/postgresql.log"
PG_BIN="/usr/lib/postgresql/16/bin"

# 0. Remap mkuser to PUID/PGID when PUID is non-zero
PUID=${PUID:-0}
PGID=${PGID:-0}
if [ "$PUID" -ne 0 ]; then
    echo ">> Remapping mkuser UID -> $PUID / users GID -> $PGID"
    # Make sure mkuser has a valid shell so usermod accepts it
    sed -i 's|mkuser:/usr/sbin/nologin|mkuser:/bin/bash|' /etc/passwd 2>/dev/null || true
    groupmod -o -g "$PGID" users 2>/dev/null || true
    usermod -o -u "$PUID" -g "$PGID" -s /bin/bash mkuser 2>/dev/null || true
    # Confirm the change actually applied
    ACTUAL_UID=$(id -u mkuser 2>/dev/null || echo "?")
    echo ">> mkuser effective UID: $ACTUAL_UID (expected: $PUID)"
    chown -R mkuser:users /app/backend 2>/dev/null || true
    # Re-chown the /data root so mkuser can create new subdirs (avatars,
    # future /data/* targets). /data/pg is re-chowned to postgres below.
    chown mkuser:users /data 2>/dev/null || true
    chown -R mkuser:users /data/logs /data/backups 2>/dev/null || true
fi

# 0a. Secrets kept from an earlier launch follow the runtime user, even when PUID
# changes or is unset. Links are skipped: chown and chmod would act on their target.
for secret in "$PG_PWD_FILE" "$JWT_SECRET_FILE" "$ENCRYPTION_KEY_FILE"; do
    if [ -f "$secret" ] && [ ! -L "$secret" ]; then
        chown mkuser:users "$secret" 2>/dev/null || true
        chmod 600 "$secret" 2>/dev/null || true
    fi
done

# 0b. Persistent dirs that must exist before first use
# Created here (not only in the Dockerfile) so a fresh /data — a named
# volume OR a bind-mount to an empty host dir — has them on boot, without a
# manual ``docker exec mkdir`` from the operator. pg is re-owned to postgres
# and logs/backups to mkuser by the steps further down; initdb sets pg's mode.
mkdir -p /data/avatars /data/pg /data/logs /data/backups || true
# The app user owns /data: root never follows a link it could plant there (-h, link
# checks). The image cache is re-owned without a walk: it can be large.
chown -h mkuser:users /data/avatars 2>/dev/null || true
[ -L /data/avatars ] || chmod 750 /data/avatars 2>/dev/null || true
if [ ! -L /data/cache ]; then
    mkdir -p /data/cache/images || true
    chown -h mkuser:users /data/cache /data/cache/images 2>/dev/null || true
fi
# The notes of the copies under way, without which one cut short would stay beside the media.
if [ ! -L /data/media-copies ]; then
    mkdir -p /data/media-copies || true
    chown -h mkuser:users /data/media-copies 2>/dev/null || true
fi

# 0c. PostgreSQL refuses a data dir it does not own: check the storage before any secret
# is written (NFS, SMB and Docker Desktop host folders ignore or refuse ownership changes).
chown -h postgres:postgres "$PG_DATA" 2>/dev/null || true
PG_DATA_OWNER=$(stat -L -c %u "$PG_DATA")
if [ "$PG_DATA_OWNER" != "$(id -u postgres)" ]; then
    echo ">> ⚠  $PG_DATA still belongs to UID $PG_DATA_OWNER after chown: the storage behind /data ignores ownership changes. Put /data on a Docker volume or a local disk (media can stay on a network share)."
    exit 1
fi

# 1. Auto-generated PostgreSQL password
if [ ! -f "$PG_PWD_FILE" ]; then
    echo ">> First launch: generating the PostgreSQL password..."
    PG_PASSWORD=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
    echo "$PG_PASSWORD" > "$PG_PWD_FILE"
    chmod 600 "$PG_PWD_FILE"
    chown mkuser:users "$PG_PWD_FILE"
fi

PG_PASSWORD=$(cat "$PG_PWD_FILE")

# 1b. Auto-generated JWT secret if none is provided
if [ -z "$JWT_SECRET_KEY" ] && [ ! -f "$JWT_SECRET_FILE" ]; then
    echo ">> Auto-generating the JWT secret..."
    python3 -c "import secrets; print(secrets.token_urlsafe(64))" > "$JWT_SECRET_FILE"
    chmod 600 "$JWT_SECRET_FILE"
    chown mkuser:users "$JWT_SECRET_FILE"
fi

# 1c. Fernet key for sensitive settings (API keys, webhooks)
if [ -z "$MEDIAKEEPER_ENCRYPTION_KEY" ] && [ ! -f "$ENCRYPTION_KEY_FILE" ]; then
    echo ">> Auto-generating the Fernet encryption key..."
    python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" > "$ENCRYPTION_KEY_FILE"
    chmod 600 "$ENCRYPTION_KEY_FILE"
    chown mkuser:users "$ENCRYPTION_KEY_FILE"
fi

# PostgreSQL writes its log beside the others, unless its account cannot (a share, a USB drive).
choose_pg_log() {
    { touch "$PG_LOG" && chown postgres:postgres "$PG_LOG"; } 2>/dev/null || true
    su -s /bin/bash postgres -c "test -w $PG_LOG" || PG_LOG="$PG_DATA/postgresql.log"
}

# 2. Initialise the PG cluster if missing
if [ ! -f "$PG_DATA/PG_VERSION" ]; then
    echo ">> Initialising the PostgreSQL cluster..."
    chown -R postgres:postgres "$PG_DATA"
    su - postgres -c "$PG_BIN/initdb -D $PG_DATA --encoding=UTF8 --locale=C"

    # Configure authentication
    echo "host all all 127.0.0.1/32 md5" >> "$PG_DATA/pg_hba.conf"
    echo "local all all md5" >> "$PG_DATA/pg_hba.conf"

    # Listen on localhost only
    sed -i "s/#listen_addresses = 'localhost'/listen_addresses = '127.0.0.1'/" "$PG_DATA/postgresql.conf"
    sed -i "s/#port = 5432/port = 5432/" "$PG_DATA/postgresql.conf"

    # Start temporarily to create the user + db
    choose_pg_log
    su - postgres -c "$PG_BIN/pg_ctl -D $PG_DATA -l $PG_LOG start -w"

    su - postgres -c "$PG_BIN/psql -c \"CREATE USER mediakeeper WITH PASSWORD '$PG_PASSWORD';\""
    su - postgres -c "$PG_BIN/psql -c \"CREATE DATABASE mediakeeper_db OWNER mediakeeper;\""
    su - postgres -c "$PG_BIN/psql -c \"GRANT ALL PRIVILEGES ON DATABASE mediakeeper_db TO mediakeeper;\""

    su - postgres -c "$PG_BIN/pg_ctl -D $PG_DATA stop -w"
    echo ">> PostgreSQL cluster initialised."
fi

# 3. Start PostgreSQL
chown -R postgres:postgres "$PG_DATA"
# Clean up any leftover PID file (previous crash)
rm -f "$PG_DATA/postmaster.pid"
# The PG log file must be writable by the postgres user
choose_pg_log
echo ">> Starting PostgreSQL..."
su - postgres -c "$PG_BIN/pg_ctl -D $PG_DATA -l $PG_LOG start -w"

# Wait until PG is ready
for i in $(seq 1 30); do
    if su - postgres -c "$PG_BIN/pg_isready -h 127.0.0.1 -p 5432" > /dev/null 2>&1; then
        echo ">> PostgreSQL ready."
        break
    fi
    sleep 1
done

# 4. Environment variables for FastAPI
export DATABASE_URL="postgresql://mediakeeper:${PG_PASSWORD}@127.0.0.1:5432/mediakeeper_db"

# Logs and backups dir permissions. A network share or a USB drive mounted there can refuse
# the change and still be writable: say so only when it is not.
for folder in /data/logs /data/backups; do
    chown -R mkuser:users "$folder" 2>/dev/null || true
    su -s /bin/bash mkuser -c "test -w $folder" ||
        echo ">> ⚠  MediaKeeper cannot write in $folder: give UID $(id -u mkuser) write access to it on the host."
done

# 4b. Apply Alembic migrations (idempotent)
# Alembic stores the current revision in ``alembic_version``, so running
# ``upgrade head`` on every boot only applies newer migrations.
echo ">> Applying Alembic migrations..."
su -s /bin/bash mkuser -c "cd /app/backend && alembic upgrade head" || {
    echo ">> ⚠  Alembic migrations failed — aborting."
    exit 1
}

# 5. Launch uvicorn and the background tasks
echo ">> Starting MediaKeeper..."
MK_DEBUG="${MK_DEBUG:-false}"
MK_SEPARATE_BACKGROUND_WORKER="${MK_SEPARATE_BACKGROUND_WORKER:-true}"

terminate_child() {
    local pid="$1"
    if [ -z "$pid" ]; then
        return
    fi
    pkill -TERM -P "$pid" 2>/dev/null || true
    kill -TERM "$pid" 2>/dev/null || true
}

shutdown_all() {
    terminate_child "$WEB_PID"
    terminate_child "$WORKER_PID"
    wait "$WEB_PID" "$WORKER_PID" 2>/dev/null || true
    su - postgres -c "$PG_BIN/pg_ctl -D $PG_DATA stop -m fast" >/dev/null 2>&1 || true
}

# A chat WebSocket frame holds one message, ~24 KB at most. Refuse anything bigger
# before it is inflated: uvicorn's default (16 MiB) lets a small compressed frame
# freeze the server.
WS_MAX_SIZE=65536

# uvicorn's own default, pinned: FORWARDED_ALLOW_IPS (or UVICORN_FORWARDED_ALLOW_IPS) must
# never let uvicorn take the client address from X-Forwarded-For before MediaKeeper reads it.
UVICORN_FORWARDED_IPS="127.0.0.1,::1"

if [ "$MK_DEBUG" = "true" ]; then
    echo ">> DEBUG mode enabled (reload + verbose logs)"
    exec su -s /bin/bash mkuser -c "cd /app/backend && exec env MK_PROCESS_ROLE=combined uvicorn main:app --host 0.0.0.0 --port 8888 --ws-max-size $WS_MAX_SIZE --forwarded-allow-ips $UVICORN_FORWARDED_IPS --reload --log-level debug"
else
    if [ "$MK_SEPARATE_BACKGROUND_WORKER" = "true" ]; then
        echo ">> Production mode: web API / background tasks split"
        trap shutdown_all INT TERM

        su -s /bin/bash mkuser -c "cd /app/backend && exec env MK_PROCESS_ROLE=worker python run_worker.py" &
        WORKER_PID=$!

        su -s /bin/bash mkuser -c "cd /app/backend && exec env MK_PROCESS_ROLE=web uvicorn main:app --host 0.0.0.0 --port 8888 --ws-max-size $WS_MAX_SIZE --forwarded-allow-ips $UVICORN_FORWARDED_IPS --workers 1" &
        WEB_PID=$!

        # `||`: when one of them fails, `set -e` would leave here with PostgreSQL still running.
        STATUS=0
        wait -n "$WEB_PID" "$WORKER_PID" || STATUS=$?
        shutdown_all
        exit "$STATUS"
    fi

    exec su -s /bin/bash mkuser -c "cd /app/backend && exec env MK_PROCESS_ROLE=combined uvicorn main:app --host 0.0.0.0 --port 8888 --ws-max-size $WS_MAX_SIZE --forwarded-allow-ips $UVICORN_FORWARDED_IPS --workers 1"
fi
