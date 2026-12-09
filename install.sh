#!/usr/bin/env bash
# Bookshelf installer / updater for Debian 12/13 (inside an LXC container).
#
# Fresh install (as root):
#   bash -c "$(curl -fsSL https://raw.githubusercontent.com/sgusenba/bookshelf/main/install.sh)"
# Update later:
#   bookshelf-update
#
# Optional environment variables:
#   BOOKSHELF_REPO       git URL (default: https://github.com/sgusenba/bookshelf.git)
#   BOOKSHELF_BRANCH     branch to install (default: main)
#   BOOKSHELF_SRC        install from this local directory instead of git (development)
#   BOOKSHELF_HOSTNAMES  names/IPs for the HTTPS certificate (default: hostname, hostname.lan, IPs)
#   BOOKSHELF_ADMIN_PASSWORD  initial login password (default: admin)
#   BOOKSHELF_LOCAL_AI   yes | no | auto (default): local image recognition model via Ollama;
#                        auto installs it when the container has at least 5.5 GB RAM
#   BOOKSHELF_LOCAL_MODEL  vision model to download (default: the app's default, see app/config.py)
set -euo pipefail

# Proxmox's Debian templates set LANG=en_US.UTF-8 without generating it; C.UTF-8 always exists.
# This also makes a new PostgreSQL cluster default to UTF-8.
export LANG=C.UTF-8 LC_ALL=C.UTF-8

# Settings from the first install; variables given explicitly on this run win.
CONF_FILE=/etc/bookshelf/install.conf
_env_repo=${BOOKSHELF_REPO:-}
_env_branch=${BOOKSHELF_BRANCH:-}
_env_hosts=${BOOKSHELF_HOSTNAMES:-}
_env_local=${BOOKSHELF_LOCAL_AI:-}
if [[ -r $CONF_FILE ]]; then
  # shellcheck disable=SC1090
  source "$CONF_FILE"
fi
[[ -n $_env_repo ]] && BOOKSHELF_REPO=$_env_repo
[[ -n $_env_branch ]] && BOOKSHELF_BRANCH=$_env_branch
[[ -n $_env_hosts ]] && BOOKSHELF_HOSTNAMES=$_env_hosts
[[ -n $_env_local ]] && BOOKSHELF_LOCAL_AI=$_env_local

REPO="${BOOKSHELF_REPO:-https://github.com/sgusenba/bookshelf.git}"
BRANCH="${BOOKSHELF_BRANCH:-main}"
SRC="${BOOKSHELF_SRC:-}"
APP_DIR=/opt/bookshelf
DATA_DIR=/var/lib/bookshelf
ETC_DIR=/etc/bookshelf
ENV_FILE=$ETC_DIR/bookshelf.env
APP_USER=bookshelf
DB_NAME=bookshelf
OLLAMA_VERSION=0.40.21
LOCAL_AI="${BOOKSHELF_LOCAL_AI:-auto}"
if [[ $LOCAL_AI == auto ]]; then
  mem_kb=$(awk '/^MemTotal/ {print $2}' /proc/meminfo)
  if (( mem_kb >= 5500000 )); then LOCAL_AI=yes; else LOCAL_AI=no; fi
fi

say() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m!!  %s\033[0m\n' "$*" >&2; }
die() { printf '\033[1;31mxx  %s\033[0m\n' "$*" >&2; exit 1; }
db_exists() { runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1; }

[[ $EUID -eq 0 ]] || die "Please run as root."
[[ -r /etc/debian_version ]] || die "This installer supports Debian (12 or 13) only."

FIRST_INSTALL=1
[[ -d $APP_DIR/.venv ]] && FIRST_INSTALL=0

say "Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  ca-certificates curl git \
  python3 python3-venv \
  postgresql postgresql-contrib \
  tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng \
  caddy zstd

say "Creating user and directories"
id -u $APP_USER >/dev/null 2>&1 || useradd --system --home-dir $DATA_DIR --shell /usr/sbin/nologin $APP_USER
install -d -o $APP_USER -g $APP_USER -m 750 $DATA_DIR $DATA_DIR/covers $DATA_DIR/scans $DATA_DIR/backups
install -d -o root -g $APP_USER -m 750 $ETC_DIR

systemctl enable --now postgresql >/dev/null

if [[ $FIRST_INSTALL -eq 0 ]] && db_exists; then
  say "Backing up the database before updating"
  runuser -u $APP_USER -- pg_dump --format=custom --no-owner \
    --file="$DATA_DIR/backups/pre-update-$(date +%Y%m%d-%H%M%S).dump" $DB_NAME \
    || warn "pre-update backup failed (continuing)"
fi

say "Fetching the application"
if [[ -n $SRC ]]; then
  [[ -d $SRC ]] || die "BOOKSHELF_SRC=$SRC is not a directory"
  mkdir -p $APP_DIR
  tar -C "$SRC" --exclude=.git --exclude=.venv --exclude=__pycache__ --exclude='*.egg-info' -cf - . \
    | tar -C $APP_DIR --no-same-owner -xf -
elif [[ -d $APP_DIR/.git ]]; then
  git -C $APP_DIR fetch --quiet origin "$BRANCH"
  git -C $APP_DIR checkout --quiet -B "$BRANCH" "origin/$BRANCH"
  git -C $APP_DIR reset --quiet --hard "origin/$BRANCH"
else
  rm -rf $APP_DIR.new
  git clone --quiet --branch "$BRANCH" "$REPO" $APP_DIR.new
  if [[ -d $APP_DIR ]]; then
    [[ -d $APP_DIR/.venv ]] && mv $APP_DIR/.venv $APP_DIR.new/.venv
    rm -rf $APP_DIR
  fi
  mv $APP_DIR.new $APP_DIR
fi
chmod +x $APP_DIR/install.sh $APP_DIR/deploy/*.sh $APP_DIR/scripts/*.sh

say "Installing Python dependencies"
[[ -x $APP_DIR/.venv/bin/python ]] || python3 -m venv $APP_DIR/.venv
$APP_DIR/.venv/bin/pip install --quiet --upgrade pip wheel
$APP_DIR/.venv/bin/pip install --quiet -e $APP_DIR

say "Downloading front-end libraries"
bash $APP_DIR/scripts/fetch_vendor.sh

say "Setting up PostgreSQL"
if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='$APP_USER'" | grep -q 1; then
  runuser -u postgres -- createuser $APP_USER
fi
if ! db_exists; then
  runuser -u postgres -- createdb --owner=$APP_USER --encoding=UTF8 --template=template0 $DB_NAME
fi
runuser -u postgres -- psql -q -d $DB_NAME -c "CREATE EXTENSION IF NOT EXISTS pg_trgm"

if [[ ! -f $ENV_FILE ]]; then
  say "Writing $ENV_FILE"
  secret=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
  cat > $ENV_FILE <<EOF
# Bookshelf configuration. Restart after changes:
#   systemctl restart bookshelf-web bookshelf-worker
BOOKSHELF_DATABASE_URL=postgresql+psycopg://$APP_USER@/$DB_NAME?host=/var/run/postgresql
BOOKSHELF_SECRET_KEY=$secret
BOOKSHELF_DATA_DIR=$DATA_DIR
BOOKSHELF_SECURE_COOKIES=true

# Optional: Google Books API key (higher rate limits)
#BOOKSHELF_GOOGLE_BOOKS_API_KEY=

# Optional: Gemini fallback for photos (key from https://aistudio.google.com/apikey).
# Switch it on in the app under Settings after adding the key.
#BOOKSHELF_GEMINI_API_KEY=
#BOOKSHELF_GEMINI_MODEL=gemini-flash-latest
#BOOKSHELF_GEMINI_DAILY_BUDGET=20

# Days to keep processed scan photos
#BOOKSHELF_SCAN_RETENTION_DAYS=30
EOF
  chown root:$APP_USER $ENV_FILE
  chmod 640 $ENV_FILE
fi

say "Migrating the database"
cd $APP_DIR
runuser -u $APP_USER -- $APP_DIR/.venv/bin/alembic -c $APP_DIR/alembic.ini upgrade head
runuser -u $APP_USER -- $APP_DIR/.venv/bin/bookshelf-admin seed

say "Installing services"
install -m 644 $APP_DIR/deploy/systemd/*.service $APP_DIR/deploy/systemd/*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --quiet bookshelf-web bookshelf-worker bookshelf-vision bookshelf-backup.timer
systemctl restart bookshelf-web bookshelf-worker bookshelf-vision
systemctl start bookshelf-backup.timer

if [[ $LOCAL_AI == yes ]]; then
  say "Local image recognition (Ollama $OLLAMA_VERSION)"
  if [[ "$(/opt/ollama/bin/ollama --version 2>/dev/null | awk '{print $NF}')" != "$OLLAMA_VERSION" ]]; then
    tmp=$(mktemp -d)
    curl -fsSL -o "$tmp/ollama.tar.zst" \
      "https://github.com/ollama/ollama/releases/download/v$OLLAMA_VERSION/ollama-linux-amd64.tar.zst"
    rm -rf /opt/ollama && mkdir -p /opt/ollama
    tar --zstd -xf "$tmp/ollama.tar.zst" -C /opt/ollama
    rm -rf "$tmp" /opt/ollama/lib/ollama/cuda_* /opt/ollama/lib/ollama/rocm*   # CPU only in this container
  fi
  id -u ollama >/dev/null 2>&1 || useradd --system --home-dir /var/lib/ollama --create-home --shell /usr/sbin/nologin ollama
  systemctl enable --quiet ollama
  systemctl restart ollama
  model="${BOOKSHELF_LOCAL_MODEL:-$(cd $APP_DIR && .venv/bin/python -c 'from app.config import Settings; print(Settings.model_fields["local_ai_model"].default)')}"
  for _ in $(seq 1 20); do curl -fsS http://127.0.0.1:11434/api/version >/dev/null 2>&1 && break; sleep 1; done
  if ! /opt/ollama/bin/ollama list 2>/dev/null | awk 'NR>1 {print $1}' | grep -qx "$model"; then
    echo "   downloading the model $model (a few GB, this takes a while)..."
    /opt/ollama/bin/ollama pull "$model" || warn "model download failed; retry under Settings -> Local image recognition"
  fi
else
  systemctl disable --now --quiet ollama 2>/dev/null || true
fi

cat > /usr/local/bin/bookshelf-update <<'EOF'
#!/usr/bin/env bash
# Update Bookshelf from GitHub (runs a copy of the installer, because the update replaces it).
set -euo pipefail
tmp=$(mktemp)
cp /opt/bookshelf/install.sh "$tmp"
exec bash "$tmp" "$@"
EOF
chmod 755 /usr/local/bin/bookshelf-update

say "Configuring HTTPS (Caddy with a local certificate authority)"
if [[ -z ${BOOKSHELF_HOSTNAMES:-} ]]; then
  ips=$(hostname -I 2>/dev/null | tr ' ' '\n' | grep -E '^[0-9.]+$' || true)
  BOOKSHELF_HOSTNAMES="$(hostname) $(hostname).lan $ips"
fi
BOOKSHELF_HOSTNAMES=$(echo "$BOOKSHELF_HOSTNAMES" | xargs -n1 | sort -u | xargs)
sites=$(for h in $BOOKSHELF_HOSTNAMES; do printf 'https://%s, ' "$h"; done | sed 's/, $//')
sed "s|__SITES__|$sites|" $APP_DIR/deploy/Caddyfile.template > /etc/caddy/Caddyfile
systemctl enable --quiet caddy
systemctl restart caddy

ca=/var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt
for _ in $(seq 1 20); do [[ -f $ca ]] && break; sleep 1; done
if [[ -f $ca ]]; then
  install -o $APP_USER -g $APP_USER -m 644 $ca $DATA_DIR/caddy-root.crt
else
  warn "Caddy's root certificate did not appear yet; re-run bookshelf-update later to publish it."
fi

cat > $CONF_FILE <<EOF
BOOKSHELF_REPO="$REPO"
BOOKSHELF_BRANCH="$BRANCH"
BOOKSHELF_HOSTNAMES="$BOOKSHELF_HOSTNAMES"
BOOKSHELF_LOCAL_AI="$LOCAL_AI"
EOF

if ! runuser -u $APP_USER -- $APP_DIR/.venv/bin/bookshelf-admin has-user; then
  say "Creating the login"
  pw=${BOOKSHELF_ADMIN_PASSWORD:-admin}
  printf '%s\n' "$pw" \
    | runuser -u $APP_USER -- $APP_DIR/.venv/bin/bookshelf-admin set-password --username admin --password-stdin
  if [[ $pw == admin ]]; then
    echo "   Login: admin / admin  (change the password under Settings)"
  fi
fi

for _ in $(seq 1 15); do
  curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1 && break
  sleep 1
done
curl -fsS http://127.0.0.1:8000/health >/dev/null || warn "The web app does not answer yet: journalctl -u bookshelf-web"

say "Done"
for h in $BOOKSHELF_HOSTNAMES; do echo "   https://$h"; done
echo
echo "   Phones: open the site, then Settings → Phone setup to install the certificate."
echo "   Update later with:  bookshelf-update"
