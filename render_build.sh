#!/usr/bin/env bash
set -euo pipefail

echo "==> [render_build] Setting up Python virtual environment & production deps (NO torch)..."
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt

STOCKFISH_VERSION="${STOCKFISH_VERSION:-sf_17}"
BIN_DIR="./bin"
mkdir -p "${BIN_DIR}"

if [ ! -x "${BIN_DIR}/stockfish" ]; then
  echo "==> [render_build] Downloading Stockfish binary (${STOCKFISH_VERSION})..."
  ARCHIVE="/tmp/stockfish.tar"
  URL="https://github.com/official-stockfish/Stockfish/releases/download/${STOCKFISH_VERSION}/stockfish-ubuntu-x86-64-avx2.tar"
  FALLBACK_URL="https://github.com/official-stockfish/Stockfish/releases/download/${STOCKFISH_VERSION}/stockfish-ubuntu-x86-64.tar"

  if curl -fsSL -o "${ARCHIVE}" "${URL}"; then
    tar -xf "${ARCHIVE}" -C /tmp
  elif curl -fsSL -o "${ARCHIVE}" "${FALLBACK_URL}"; then
    tar -xf "${ARCHIVE}" -C /tmp
  else
    echo "[WARN] Failed to download Stockfish binary; app will run with fallback evaluator."
    exit 0
  fi

  SF_BIN="$(find /tmp/stockfish -type f -name 'stockfish*' -executable | head -n 1 || true)"
  if [ -n "${SF_BIN}" ]; then
    cp "${SF_BIN}" "${BIN_DIR}/stockfish"
    chmod +x "${BIN_DIR}/stockfish"
    echo "==> [render_build] Stockfish installed at ${BIN_DIR}/stockfish"
  else
    echo "[WARN] Could not locate extracted Stockfish executable."
  fi
  rm -rf "${ARCHIVE}" /tmp/stockfish
else
  echo "==> [render_build] Stockfish binary already present at ${BIN_DIR}/stockfish"
fi

echo "==> [render_build] Build complete."
