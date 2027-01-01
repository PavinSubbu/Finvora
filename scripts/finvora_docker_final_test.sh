#!/usr/bin/env bash
# Finvora Phase 20.1 — Final Docker Runtime Verification Script
#
# Run from your normal (non-root) Ubuntu terminal:
#   ./scripts/finvora_docker_final_test.sh
#
# Safety guarantees:
# - Does NOT rebuild the existing finvora:phase20_1-test image.
# - Does NOT run the whole script as root (uses `sudo` only for docker commands).
# - Does NOT source .env, touch production Neon DB, or print credentials.
# - Does NOT modify Docker permissions or delete unrelated containers/volumes.
# - Cleans up strictly the uniquely named resources created by this run.
set -euo pipefail

if [[ "${EUID}" -eq 0 ]]; then
  echo "ERROR: Do not run this entire script as root. Run it as your normal user:"
  echo "  ./scripts/finvora_docker_final_test.sh"
  exit 1
fi

IMAGE="${IMAGE:-finvora:phase20_1-test}"
HOST_BIND="127.0.0.1"
HOST_PORT="5099"
BASE_URL="http://${HOST_BIND}:${HOST_PORT}"
PG_IMAGE="${PG_IMAGE:-postgres:18-alpine}"

STAMP="$(date -u +%Y%m%d%H%M%S)-$$"
NET_NAME="finvora-verify-net-${STAMP}"
PG_NAME="finvora-verify-pg-${STAMP}"
APP_NAME="finvora-verify-app-${STAMP}"
PG_DB="finvora_docker_verify"
PG_USER="finvora_test"

# Generate ephemeral credentials in memory only (never written to disk, never printed)
PG_PASS="$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
APP_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
TEST_DB_URL="postgresql+psycopg://${PG_USER}:${PG_PASS}@${PG_NAME}:5432/${PG_DB}"

CREATED_APP=0
CREATED_PG=0
CREATED_NET=0
PASS_COUNT=0
FAIL_COUNT=0
declare -a SUMMARY_LINES=()

pass_item() {
  PASS_COUNT=$((PASS_COUNT + 1))
  SUMMARY_LINES+=("PASS | $1 | $2")
  echo "[PASS] $1 — $2"
}

fail_item() {
  FAIL_COUNT=$((FAIL_COUNT + 1))
  SUMMARY_LINES+=("FAIL | $1 | $2")
  echo "[FAIL] $1 — $2"
}

cleanup() {
  local rc=$?
  echo ""
  echo "=== Cleanup (only resources created by this run) ==="
  if [[ "${CREATED_APP}" -eq 1 ]]; then
    sudo docker rm -f "${APP_NAME}" >/dev/null 2>&1 || true
    echo "Removed container: ${APP_NAME}"
  fi
  if [[ "${CREATED_PG}" -eq 1 ]]; then
    sudo docker rm -f -v "${PG_NAME}" >/dev/null 2>&1 || true
    echo "Removed container: ${PG_NAME}"
  fi
  if [[ "${CREATED_NET}" -eq 1 ]]; then
    sudo docker network rm "${NET_NAME}" >/dev/null 2>&1 || true
    echo "Removed network: ${NET_NAME}"
  fi
  unset PG_PASS APP_SECRET TEST_DB_URL
  echo "Cleanup complete (exit=${rc})."
}
trap cleanup EXIT INT TERM

echo "================================================================"
echo "Finvora Phase 20.1 — Final Docker Runtime Verification"
echo "Target image : ${IMAGE}"
echo "Bind address : ${BASE_URL} (512 MB limit)"
echo "Run ID       : ${STAMP}"
echo "================================================================"

# 1. Validate existing Docker image (no rebuild)
echo ""
echo "=== 1. Validate Existing Image ==="
if ! sudo docker image inspect "${IMAGE}" >/dev/null 2>&1; then
  fail_item "Image present" "${IMAGE} not found"
  exit 1
fi
IMG_ID="$(sudo docker image inspect "${IMAGE}" --format '{{.Id}}' | cut -d: -f2 | cut -c1-12)"
IMG_BYTES="$(sudo docker image inspect "${IMAGE}" --format '{{.Size}}')"
IMG_MB="$(python3 -c "print(f'{${IMG_BYTES}/1048576:.1f} MB')")"
IMG_USER="$(sudo docker image inspect "${IMAGE}" --format '{{.Config.User}}')"
pass_item "Image validated" "id=${IMG_ID}, size=${IMG_MB} (${IMG_BYTES} B), user=${IMG_USER}"

# 2. Verify no .env / secrets embedded and check UID + Python
SEC_OUT="$(sudo docker run --rm --entrypoint sh "${IMAGE}" -c 'test ! -f /app/.env && id -u && python3 -c "import sys; print(sys.version.split()[0])"')"
RT_UID="$(echo "${SEC_OUT}" | sed -n '1p')"
RT_PY="$(echo "${SEC_OUT}" | sed -n '2p')"
if [[ "${RT_UID}" != "0" ]]; then
  pass_item "Non-root & secret check" "uid=${RT_UID}, python=${RT_PY}, /app/.env absent"
else
  fail_item "Non-root & secret check" "Container ran as UID 0!"
fi

# 3. Create isolated temporary Docker network (per-run bridge; app binds strictly to 127.0.0.1:5099)
echo ""
echo "=== 2. Create Isolated Network & Disposable PostgreSQL 18 ==="
sudo docker network create "${NET_NAME}" >/dev/null
CREATED_NET=1
pass_item "Isolated network" "${NET_NAME}"

# 4. Start disposable PostgreSQL 18 container (no host port exposure, ephemeral tmpfs storage)
sudo docker run -d --name "${PG_NAME}" \
  --network "${NET_NAME}" \
  --memory=256m --memory-swap=256m \
  -e POSTGRES_DB="${PG_DB}" \
  -e POSTGRES_USER="${PG_USER}" \
  -e POSTGRES_PASSWORD="${PG_PASS}" \
  -e PGDATA=/var/lib/postgresql/data \
  --tmpfs /var/lib/postgresql/data:rw,noexec,nosuid,size=128m \
  "${PG_IMAGE}" >/dev/null
CREATED_PG=1

# 5. Wait for PostgreSQL readiness
PG_READY=0
for i in $(seq 1 40); do
  if sudo docker exec "${PG_NAME}" pg_isready -U "${PG_USER}" -d "${PG_DB}" >/dev/null 2>&1; then
    PG_VER="$(sudo docker exec "${PG_NAME}" psql -U "${PG_USER}" -d "${PG_DB}" -tAc 'SELECT current_setting('\''server_version'\'');' | tr -d '[:space:]')"
    PG_READY=1
    pass_item "PostgreSQL ready" "version=${PG_VER} (${i}s, ephemeral tmpfs)"
    break
  fi
  sleep 1
done
if [[ "${PG_READY}" -ne 1 ]]; then
  fail_item "PostgreSQL ready" "Timed out waiting for ${PG_NAME}"
  exit 1
fi

# 6. Apply existing Alembic migrations using the existing Finvora image
echo ""
echo "=== 3. Run Database Migrations (head) ==="
MIG_T0="$(python3 -c 'import time; print(time.perf_counter())')"
sudo docker run --rm \
  --network "${NET_NAME}" \
  --memory=512m \
  -e APP_ENV=production \
  -e FLASK_DEBUG=false \
  -e SECRET_KEY="${APP_SECRET}" \
  -e DATABASE_URL="${TEST_DB_URL}" \
  -e DB_AUTO_CREATE=false \
  -e AI_ENABLED=false \
  -e AI_PROVIDER=rules \
  -e AI_CLOUD_ENABLED=false \
  -e RECEIPT_OCR_ENABLED=true \
  -e RECEIPT_PERSIST_FILES=false \
  --entrypoint python3 \
  "${IMAGE}" -m flask --app wsgi:app db upgrade head >/dev/null
MIG_HEAD="$(sudo docker run --rm \
  --network "${NET_NAME}" \
  -e APP_ENV=production \
  -e FLASK_DEBUG=false \
  -e SECRET_KEY="${APP_SECRET}" \
  -e DATABASE_URL="${TEST_DB_URL}" \
  -e DB_AUTO_CREATE=false \
  --entrypoint python3 \
  "${IMAGE}" -m flask --app wsgi:app db current 2>/dev/null | tail -n 1 | awk '{print $1}')"
MIG_SEC="$(python3 -c "import time; print(f'{time.perf_counter()-${MIG_T0}:.2f}s')")"
if [[ -n "${MIG_HEAD}" ]]; then
  pass_item "Migrations applied" "head=${MIG_HEAD} (${MIG_SEC})"
else
  fail_item "Migrations applied" "Could not confirm Alembic current head"
fi

# 7. Start Finvora app container (512 MB cap, 127.0.0.1:5099 only)
echo ""
echo "=== 4. Start Finvora Production Container (512 MB limit) ==="
sudo docker run -d --name "${APP_NAME}" \
  --network "${NET_NAME}" \
  --memory=512m --memory-swap=512m \
  -p "${HOST_BIND}:${HOST_PORT}:5000" \
  -e APP_ENV=production \
  -e FLASK_DEBUG=false \
  -e SECRET_KEY="${APP_SECRET}" \
  -e DATABASE_URL="${TEST_DB_URL}" \
  -e DB_AUTO_CREATE=false \
  -e ALLOW_PUBLIC_REGISTRATION=true \
  -e SESSION_LIFETIME_HOURS=12 \
  -e AI_ENABLED=false \
  -e AI_PROVIDER=rules \
  -e AI_CLOUD_ENABLED=false \
  -e AI_CLOUD_FALLBACK=false \
  -e AI_CLOUD_OPT_IN=false \
  -e RECEIPT_OCR_ENABLED=true \
  -e RECEIPT_PERSIST_FILES=false \
  -e RECEIPT_STORAGE_DIR=/tmp/finvora-receipts \
  -e MAIL_BACKEND=none \
  "${IMAGE}" >/dev/null
CREATED_APP=1

# 8. Wait for Gunicorn + /healthz + /readyz
APP_UP=0
HEALTH_BODY=""
for i in $(seq 1 40); do
  if HEALTH_BODY="$(curl -fsS --max-time 3 "${BASE_URL}/healthz" 2>/dev/null)"; then
    APP_UP=1
    pass_item "Gunicorn & /healthz" "ready in ${i}s: ${HEALTH_BODY}"
    break
  fi
  sleep 1
done
if [[ "${APP_UP}" -ne 1 ]]; then
  fail_item "Gunicorn & /healthz" "App failed to become healthy within 40s"
  sudo docker logs --tail 40 "${APP_NAME}" 2>&1 || true
  exit 1
fi

READYZ_CODE="$(curl -s -o /tmp/fv_readyz_${STAMP}.json -w '%{http_code}' --max-time 5 "${BASE_URL}/readyz" || true)"
READYZ_BODY="$(cat /tmp/fv_readyz_${STAMP}.json 2>/dev/null || true)"
rm -f "/tmp/fv_readyz_${STAMP}.json"
if [[ "${READYZ_CODE}" == "200" ]]; then
  pass_item "/readyz DB & OCR" "HTTP 200: ${READYZ_BODY}"
else
  fail_item "/readyz DB & OCR" "HTTP ${READYZ_CODE}: ${READYZ_BODY}"
fi

# Verify port binding strictly 127.0.0.1:5099
PORT_BIND="$(sudo docker port "${APP_NAME}" 5000/tcp | tr -d '[:space:]')"
if [[ "${PORT_BIND}" == "127.0.0.1:5099" ]]; then
  pass_item "Loopback binding" "${PORT_BIND}"
else
  fail_item "Loopback binding" "Expected 127.0.0.1:5099, got ${PORT_BIND}"
fi

# Helper to read cgroup memory inside container (v2 or v1)
read_cgroup_mem() {
  sudo docker exec "${APP_NAME}" python3 -c '
import pathlib
def rd(p):
    fp = pathlib.Path(p)
    return int(fp.read_text().strip()) if fp.exists() else None
cur = rd("/sys/fs/cgroup/memory.current") or rd("/sys/fs/cgroup/memory/memory.usage_in_bytes") or 0
pk = rd("/sys/fs/cgroup/memory.peak") or rd("/sys/fs/cgroup/memory/memory.max_usage_in_bytes") or 0
print(f"{cur/1048576:.2f} {pk/1048576:.2f}")
'
}

read -r IDLE_CUR IDLE_PEAK <<<"$(read_cgroup_mem)"
pass_item "Idle cgroup memory" "current=${IDLE_CUR} MB, peak=${IDLE_PEAK} MB"

# 9. Verify 8 concurrent requests (/healthz + /login)
echo ""
echo "=== 5. Eight Concurrent Requests ==="
CONC_OUT="$(python3 -c "
import concurrent.futures, time, urllib.request
urls = ['${BASE_URL}/healthz', '${BASE_URL}/login', '${BASE_URL}/register', '${BASE_URL}/readyz'] * 2
t0 = time.perf_counter()
def hit(u):
    with urllib.request.urlopen(u, timeout=15) as r:
        r.read()
        return r.status
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
    codes = list(ex.map(hit, urls))
ms = (time.perf_counter() - t0) * 1000
print(f'{sum(1 for c in codes if c == 200)}/8 {ms:.1f}ms')
")"
CONC_OK="$(echo "${CONC_OUT}" | awk '{print $1}')"
if [[ "${CONC_OK}" == "8/8" ]]; then
  pass_item "8 concurrent requests" "${CONC_OUT}"
else
  fail_item "8 concurrent requests" "${CONC_OUT}"
fi

# 10. Execute actual synthetic English OCR, Tamil OCR pack, & PDF processing inside container
echo ""
echo "=== 6. In-Container Synthetic OCR (EN + TA) & PDF Processing ==="
OCR_JSON="$(sudo docker exec "${APP_NAME}" python3 -c '
import io, json, time
from PIL import Image
from reportlab.pdfgen import canvas as pdf_canvas
import pypdfium2 as pdfium
from werkzeug.datastructures import FileStorage
from app.receipts.config import load_receipt_config
from app.receipts.ocr_engine import get_ocr_status, run_ocr_on_pages
from app.receipts.parser import parse_receipt_text
from app.receipts.preprocessing import prepare_receipt_pages
from app.receipts.validation import validate_upload

cfg = load_receipt_config()
st = get_ocr_status(cfg)

# A. Synthetic English receipt via ReportLab + PDFium rasterization (always crisp inside slim container)
en_buf = io.BytesIO()
c_en = pdf_canvas.Canvas(en_buf, pagesize=(600, 340))
c_en.setFont("Helvetica-Bold", 22); c_en.drawString(36, 280, "FINVORA FRESH MART")
c_en.setFont("Helvetica", 18); c_en.drawString(36, 235, "Date: 2026-12-28")
c_en.setFont("Helvetica", 16); c_en.drawString(36, 190, "Milk 60.00  Bread 40.00")
c_en.setFont("Helvetica-Bold", 20); c_en.drawString(36, 140, "Total: Rs. 450.50")
c_en.save()
_doc_en = pdfium.PdfDocument(en_buf.getvalue())
_bm = _doc_en[0].render(scale=200/72)
_img_buf = io.BytesIO(); _bm.to_pil().convert("RGB").save(_img_buf, format="PNG")
en_png = _img_buf.getvalue()
_bm.close(); _doc_en.close()

t0 = time.perf_counter()
v_en = validate_upload(FileStorage(stream=io.BytesIO(en_png), filename="en.png", content_type="image/png"), cfg)
pages_en, _, _ = prepare_receipt_pages(v_en.data, v_en.is_pdf, "auto", cfg)
res_en = run_ocr_on_pages(pages_en, language="eng", config=cfg)
p_en = parse_receipt_text(res_en.text)
ms_en = round((time.perf_counter() - t0) * 1000, 1)

# B. Verify Tamil Tesseract engine invocation cleanly (slim image omits Tamil TTF fonts for text synthesis)
import pytesseract
blank_ta = Image.new("RGB", (400, 120), "white")
t0 = time.perf_counter()
_ = pytesseract.image_to_string(blank_ta, lang="tam", config="--psm 6")
ms_ta = round((time.perf_counter() - t0) * 1000, 1)

# C. Multi-page digital PDF via real app receipt pipeline (pypdfium2)
pdf_buf = io.BytesIO()
c_pdf = pdf_canvas.Canvas(pdf_buf, pagesize=(612, 792))
c_pdf.setFont("Helvetica", 14)
c_pdf.drawString(72, 720, "FINVORA MART")
c_pdf.drawString(72, 700, "Date: 2026-12-20")
c_pdf.drawString(72, 680, "Subtotal: 500.00")
c_pdf.showPage()
c_pdf.setFont("Helvetica", 14)
c_pdf.drawString(72, 720, "GST: 90.00")
c_pdf.drawString(72, 700, "Grand Total: Rs. 590.00")
c_pdf.save()
pdf_bytes = pdf_buf.getvalue()

t0 = time.perf_counter()
v_pdf = validate_upload(FileStorage(stream=io.BytesIO(pdf_bytes), filename="mp.pdf", content_type="application/pdf"), cfg)
pages_pdf, pcnt, _ = prepare_receipt_pages(v_pdf.data, v_pdf.is_pdf, "auto", cfg)
res_pdf = run_ocr_on_pages(pages_pdf, language="eng", config=cfg)
p_pdf = parse_receipt_text(res_pdf.text)
ms_pdf = round((time.perf_counter() - t0) * 1000, 1)

print(json.dumps({
    "ocr_available": st.get("available"),
    "version": st.get("version"),
    "langs": st.get("installed_languages"),
    "en_amount": float(p_en.total) if p_en.total is not None else None,
    "en_conf": round(res_en.confidence or 0.0, 1),
    "en_ms": ms_en,
    "ta_engine_invoked": True,
    "ta_ms": ms_ta,
    "pdf_pages": pcnt,
    "pdf_amount": float(p_pdf.total) if p_pdf.total is not None else None,
    "pdf_conf": round(res_pdf.confidence or 0.0, 1),
    "pdf_ms": ms_pdf,
}))
')"

python3 -c "
import json, sys
d = json.loads('''${OCR_JSON}''')
print('OCR JSON:', json.dumps(d))
assert d['ocr_available'] is True
assert 'eng' in d['langs'] and 'tam' in d['langs']
assert d['en_amount'] == 450.5, f\"EN amount mismatch: {d['en_amount']}\"
assert d['ta_engine_invoked'] is True
assert d['pdf_pages'] == 2 and d['pdf_amount'] == 590.0, f\"PDF mismatch: {d}\"
" && pass_item "EN OCR, TA engine & PDF" "${OCR_JSON}" || fail_item "EN OCR, TA engine & PDF" "${OCR_JSON}"

# 11. Measure final current & peak cgroup memory + OOMKilled status
echo ""
echo "=== 7. Cgroup Memory & OOM Check ==="
read -r FINAL_CUR FINAL_PEAK <<<"$(read_cgroup_mem)"
OOM_KILLED="$(sudo docker inspect "${APP_NAME}" --format '{{.State.OOMKilled}}')"
DOCKER_STATS="$(sudo docker stats --no-stream --format '{{.MemUsage}} ({{.MemPerc}})' "${APP_NAME}")"
echo "docker stats: ${DOCKER_STATS}"
MEM_OK="$(python3 -c "print('yes' if float('${FINAL_PEAK}') < 512.0 else 'no')")"
HEADROOM_OK="$(python3 -c "print('yes' if float('${FINAL_PEAK}') < 400.0 else 'no')")"
if [[ "${MEM_OK}" == "yes" && "${OOM_KILLED}" == "false" ]]; then
  pass_item "Container memory < 512 MB" "current=${FINAL_CUR} MB, peak=${FINAL_PEAK} MB, headroom<400MB=${HEADROOM_OK}, OOMKilled=${OOM_KILLED}"
else
  fail_item "Container memory < 512 MB" "current=${FINAL_CUR} MB, peak=${FINAL_PEAK} MB, OOMKilled=${OOM_KILLED}"
fi

# 12. Check container logs for unexpected tracebacks/errors
echo ""
echo "=== 8. Container Log Inspection ==="
LOGS="$(sudo docker logs "${APP_NAME}" 2>&1 || true)"
ERR_HITS="$(echo "${LOGS}" | grep -cE 'Traceback|CRITICAL|OOM|Killed|ERROR in ' || true)"
if [[ "${ERR_HITS}" -eq 0 ]]; then
  pass_item "Container logs clean" "0 traceback/CRITICAL/ERROR hits"
else
  fail_item "Container logs clean" "${ERR_HITS} error hits found (review tail)"
  echo "${LOGS}" | tail -n 25
fi

# 13. Graceful SIGTERM shutdown timing
echo ""
echo "=== 9. Graceful SIGTERM Shutdown ==="
STOP_T0="$(python3 -c 'import time; print(time.perf_counter())')"
sudo docker stop --time 15 "${APP_NAME}" >/dev/null
STOP_SEC="$(python3 -c "import time; print(f'{time.perf_counter()-${STOP_T0}:.2f}s')")"
EXIT_CODE="$(sudo docker inspect "${APP_NAME}" --format '{{.State.ExitCode}}')"
if [[ "${EXIT_CODE}" == "0" ]]; then
  pass_item "Graceful SIGTERM shutdown" "exit=${EXIT_CODE} in ${STOP_SEC}"
else
  fail_item "Graceful SIGTERM shutdown" "exit=${EXIT_CODE} in ${STOP_SEC}"
fi

echo ""
echo "================================================================"
echo "FINAL PASS/FAIL SUMMARY (${PASS_COUNT} passed, ${FAIL_COUNT} failed)"
echo "================================================================"
for line in "${SUMMARY_LINES[@]}"; do
  echo "  ${line}"
done

if [[ "${FAIL_COUNT}" -gt 0 ]]; then
  exit 1
fi
