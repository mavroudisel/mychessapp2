#!/usr/bin/env bash
# Idempotent setup script for Oracle Cloud Free Tier (Ubuntu 22.04 / 24.04)
# Supports both ARM64 (Ampere A1 — Always Free up to 4 OCPU / 24GB RAM) and x86_64 (E2.1.Micro).
#
# Usage on the Oracle VM:
#   sudo APP_DOMAIN="yourapp.duckdns.org" bash deploy/oracle/setup_oracle.sh

set -euo pipefail

APP_DIR="/opt/mychessapp"
SRC_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
APP_DOMAIN="${APP_DOMAIN:-}"
SERVICE_USER="${SUDO_USER:-ubuntu}"

if [ "$(id -u)" -ne 0 ]; then
  echo "[ERROR] Run with sudo: sudo APP_DOMAIN=\"your-domain\" bash deploy/oracle/setup_oracle.sh"
  exit 1
fi

ARCH="$(uname -m)"
echo "==> [oracle-setup] Architecture: ${ARCH} | Source: ${SRC_DIR}"

echo "==> [oracle-setup] Installing system packages (Python, Stockfish, Caddy, UFW)..."
apt-get update -y
apt-get install -y python3 python3-venv python3-pip git curl ufw stockfish debian-keyring debian-archive-keyring apt-transport-https

# Install official Caddy if not already available
if ! command -v caddy >/dev/null 2>&1; then
  echo "==> [oracle-setup] Installing Caddy for automatic free HTTPS..."
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  apt-get update -y
  apt-get install -y caddy
fi

echo "==> [oracle-setup] Syncing application to ${APP_DIR}..."
mkdir -p "${APP_DIR}/user_profiles"
if [ "${SRC_DIR}" != "${APP_DIR}" ]; then
  rsync -a --delete \
    --exclude ".venv" \
    --exclude ".env" \
    --exclude "user_profiles" \
    --exclude "__pycache__" \
    "${SRC_DIR}/" "${APP_DIR}/"
fi

if [ ! -f "${APP_DIR}/.env" ]; then
  cp "${APP_DIR}/.env.example" "${APP_DIR}/.env"
  SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  sed -i "s|FLASK_SECRET_KEY=.*|FLASK_SECRET_KEY=${SECRET}|" "${APP_DIR}/.env"
  sed -i "s|FLASK_ENV=.*|FLASK_ENV=production|" "${APP_DIR}/.env"
  if [ -n "${APP_DOMAIN}" ]; then
    sed -i "s|# LICHESS_REDIRECT_URI=.*|LICHESS_REDIRECT_URI=https://${APP_DOMAIN}/auth/callback|" "${APP_DIR}/.env"
  fi
  echo "[INFO] Created ${APP_DIR}/.env with generated FLASK_SECRET_KEY. Review it before enabling the bot worker."
fi

echo "==> [oracle-setup] Creating Python venv & installing production deps (NO torch)..."
python3 -m venv "${APP_DIR}/.venv"
"${APP_DIR}/.venv/bin/pip" install --upgrade pip
"${APP_DIR}/.venv/bin/pip" install -r "${APP_DIR}/requirements.txt"

SF_BIN=""
# Install official Stockfish 19 universal binary matching architecture (ARM64 or x86_64)
mkdir -p "${APP_DIR}/bin"
SF_TAG="${STOCKFISH_VERSION:-sf_19}"
if [ "${ARCH}" = "aarch64" ] || [ "${ARCH}" = "arm64" ]; then
  SF_ASSET_URL="$(curl -fsSL "https://api.github.com/repos/official-stockfish/Stockfish/releases/tags/${SF_TAG}" | python3 -c "import sys,json; d=json.load(sys.stdin); hits=[a['browser_download_url'] for a in d.get('assets',[]) if 'arm64' in a['name'].lower() and 'linux' in a['name'].lower() and 'universal' in a['name'].lower()]; print(hits[0] if hits else '')" 2>/dev/null || true)"
else
  SF_ASSET_URL="$(curl -fsSL "https://api.github.com/repos/official-stockfish/Stockfish/releases/tags/${SF_TAG}" | python3 -c "import sys,json; d=json.load(sys.stdin); hits=[a['browser_download_url'] for a in d.get('assets',[]) if 'x86-64' in a['name'].lower() and ('universal' in a['name'].lower() or 'ubuntu' in a['name'].lower())]; print(hits[0] if hits else '')" 2>/dev/null || true)"
fi

if [ -n "${SF_ASSET_URL}" ]; then
  echo "==> [oracle-setup] Downloading official Stockfish (${SF_TAG}): ${SF_ASSET_URL}"
  TMP_SF="/tmp/sf_download"
  rm -rf "${TMP_SF}" && mkdir -p "${TMP_SF}"
  if curl -fsSL "${SF_ASSET_URL}" -o "${TMP_SF}/sf.archive"; then
    tar -xf "${TMP_SF}/sf.archive" -C "${TMP_SF}" || true
    FOUND_SF="$(find "${TMP_SF}" -type f -name 'stockfish*' ! -name '*.tar*' ! -name '*.gz' | head -n 1 || true)"
    if [ -n "${FOUND_SF}" ]; then
      cp "${FOUND_SF}" "${APP_DIR}/bin/stockfish"
      chmod +x "${APP_DIR}/bin/stockfish"
      SF_BIN="${APP_DIR}/bin/stockfish"
    fi
  fi
  rm -rf "${TMP_SF}"
fi

if [ -z "${SF_BIN}" ]; then
  SF_BIN="$(ls /usr/games/stockfish /usr/bin/stockfish 2>/dev/null | head -n 1 || command -v stockfish || true)"
fi

if [ -n "${SF_BIN}" ]; then
  echo "==> [oracle-setup] Stockfish verified at ${SF_BIN}"
  grep -q '^STOCKFISH_PATH=' "${APP_DIR}/.env" && sed -i "s|^STOCKFISH_PATH=.*|STOCKFISH_PATH=${SF_BIN}|" "${APP_DIR}/.env" || echo "STOCKFISH_PATH=${SF_BIN}" >> "${APP_DIR}/.env"
else
  echo "[WARN] Stockfish binary not found — check installation."
fi

chown -R "${SERVICE_USER}:${SERVICE_USER}" "${APP_DIR}"

echo "==> [oracle-setup] Installing systemd services..."
sed "s|User=ubuntu|User=${SERVICE_USER}|g; s|Group=ubuntu|Group=${SERVICE_USER}|g" \
  "${APP_DIR}/deploy/oracle/chess-coach-web.service" > /etc/systemd/system/chess-coach-web.service
sed "s|User=ubuntu|User=${SERVICE_USER}|g; s|Group=ubuntu|Group=${SERVICE_USER}|g" \
  "${APP_DIR}/deploy/oracle/chess-coach-bot.service" > /etc/systemd/system/chess-coach-bot.service

systemctl daemon-reload
systemctl enable chess-coach-web.service
systemctl restart chess-coach-web.service

if grep -q '^LICHESS_BOT_TOKEN=.\+' "${APP_DIR}/.env"; then
  systemctl enable chess-coach-bot.service
  systemctl restart chess-coach-bot.service
  echo "==> [oracle-setup] Started 24/7 bot worker service."
else
  echo "[INFO] LICHESS_BOT_TOKEN is empty in ${APP_DIR}/.env; bot worker installed but not started yet."
fi

if [ -n "${APP_DOMAIN}" ]; then
  echo "==> [oracle-setup] Configuring Caddy HTTPS for ${APP_DOMAIN}..."
  sed "s|{\$APP_DOMAIN}|${APP_DOMAIN}|g" "${APP_DIR}/deploy/oracle/Caddyfile.template" > /etc/caddy/Caddyfile
  systemctl enable caddy
  systemctl restart caddy
else
  echo "[INFO] APP_DOMAIN not provided; skipped Caddy HTTPS setup. Re-run with APP_DOMAIN=yourdomain after DNS points to this VM."
fi

echo "==> [oracle-setup] Opening firewall ports 22, 80, 443..."
ufw allow OpenSSH || true
ufw allow 80/tcp || true
ufw allow 443/tcp || true
# Also note: Oracle Cloud requires Ingress Rules for TCP 80 & 443 in VCN -> Security Lists!

echo ""
echo "✅ Oracle Cloud setup complete!"
echo "   Web status : sudo systemctl status chess-coach-web"
echo "   Bot status : sudo systemctl status chess-coach-bot"
echo "   Health URL : curl http://127.0.0.1:8000/api/health"
if [ -n "${APP_DOMAIN}" ]; then
  echo "   Public URL : https://${APP_DOMAIN}"
fi
