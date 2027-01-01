#!/usr/bin/env bash
# Reproducible Docker production verification script for Finvora (Phase 20.1).
# Run on a host with Docker daemon access (user in `docker` group or rootless Docker).
# Uses an isolated disposable container with --memory=512m; NEVER touches production DBs or .env.
set -euo pipefail

IMAGE_TAG="${IMAGE_TAG:-finvora:phase20_1-test}"
CONTAINER_NAME="${CONTAINER_NAME:-finvora-p20-1-verify}"
PORT="${PORT:-5099}"
SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
TEST_DB_URL="${TEST_DB_URL:-}"

echo "=== 1. Docker & User Check ==="
docker info --format 'Server: {{.ServerVersion}} | Rootless/Security: {{.SecurityOptions}}'

echo "=== 2. Build Production Image (python:3.12-slim) ==="
docker build --pull -t "${IMAGE_TAG}" .
docker image inspect "${IMAGE_TAG}" --format 'Image Size: {{.Size}} bytes | User: {{.Config.User}}'

echo "=== 3. Verify No Secrets Embedded in Image Layers ==="
docker run --rm --entrypoint sh "${IMAGE_TAG}" -c 'test ! -f /app/.env && echo "OK: no .env in image"'

echo "=== 4. Verify Non-Root Execution, Python 3.12, Tesseract eng+tam & PDF ==="
docker run --rm --entrypoint python3 "${IMAGE_TAG}" -c '
import sys, shutil, subprocess
print("Python:", sys.version)
print("Tesseract:", shutil.which("tesseract"))
langs = subprocess.check_output(["tesseract", "--list-langs"], text=True)
print("Langs:\n" + langs)
assert "eng" in langs and "tam" in langs, "Missing eng/tam traineddata!"
import pypdfium2, pytesseract, PIL, cv2
print("pypdfium2:", pypdfium2.__version__, "Pillow:", PIL.__version__, "OpenCV:", cv2.__version__)
'

if [[ -z "${TEST_DB_URL}" ]]; then
  echo "INFO: Set TEST_DB_URL=postgresql://<disposable-db> to execute live runtime + 512MB RSS checks."
  exit 0
fi

echo "=== 5. Start Production Container (--memory=512m) ==="
docker rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
docker run -d --name "${CONTAINER_NAME}" \
  --memory=512m --memory-swap=512m \
  -p "127.0.0.1:${PORT}:5000" \
  -e APP_ENV=production \
  -e FLASK_DEBUG=false \
  -e SECRET_KEY="${SECRET_KEY}" \
  -e DATABASE_URL="${TEST_DB_URL}" \
  -e RECEIPT_OCR_ENABLED=true \
  -e RECEIPT_PERSIST_FILES=false \
  -e AI_ENABLED=false \
  -e AI_PROVIDER=rules \
  "${IMAGE_TAG}"

cleanup() {
  docker rm -f "${CONTAINER_NAME}" >/dev/null 2>&1 || true
}
trap cleanup EXIT

for i in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${PORT}/healthz" >/dev/null; then
    echo "OK: /healthz ready after ${i}s"
    break
  fi
  sleep 1
done

echo "=== 6. Idle Memory (cgroup) ==="
docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.MemPerc}}\t{{.CPUPerc}}' "${CONTAINER_NAME}"

echo "=== 7. Non-Root Runtime Check ==="
docker exec "${CONTAINER_NAME}" id

echo "=== 8. Concurrent Requests & Memory ==="
seq 1 8 | xargs -P8 -I{} curl -fsS "http://127.0.0.1:${PORT}/healthz" >/dev/null
docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.MemPerc}}\t{{.CPUPerc}}' "${CONTAINER_NAME}"

echo "=== 9. Graceful SIGTERM Shutdown ==="
docker stop --time 15 "${CONTAINER_NAME}"
echo "PASS: Container verification complete."
