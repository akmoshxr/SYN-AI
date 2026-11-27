#!/bin/zsh
set -u
ROOT="${0:A:h}"
cd -- "$ROOT" || exit 1

APP_URL="http://127.0.0.1:8000/"
MODEL_URL="http://127.0.0.1:18089/health"

APP_ALREADY_RUNNING=0
curl -fsS "$APP_URL" >/dev/null 2>&1 && APP_ALREADY_RUNNING=1

if [[ ! -x .venv/bin/python ]]; then
  print "Не найдено окружение Python проекта. Сначала выполните установку из README.md."
  read -k 1 "?Нажмите клавишу, чтобы закрыть окно..."
  exit 1
fi

if [[ -f .env ]]; then
  set -a
  source .env
  set +a
fi

MODEL_PID=""
API_PID=""
stop_services() {
  [[ -n "$API_PID" ]] && kill "$API_PID" 2>/dev/null
  [[ -n "$MODEL_PID" ]] && kill "$MODEL_PID" 2>/dev/null
}
trap stop_services EXIT INT TERM

if [[ "${SYN_PROVIDER:-}" == "local" ]] && ! curl -fsS "$MODEL_URL" >/dev/null 2>&1; then
  CACHE="$HOME/Library/Caches/syn-ai"
  MODEL_FILE="$CACHE/qwen.gguf"
  LLAMA_BIN=""
  for candidate in "$CACHE"/llama-*/llama-server; do
    if [[ -x "$candidate" ]]; then
      LLAMA_BIN="$candidate"
      break
    fi
  done
  if [[ -z "$LLAMA_BIN" || ! -f "$MODEL_FILE" ]]; then
    print "Не найдена локальная модель SYN.AI в $CACHE. Проверьте установку модели и повторите запуск."
    read -k 1 "?Нажмите клавишу, чтобы закрыть окно..."
    exit 1
  fi
  mkdir -p output
  "$LLAMA_BIN" -m "$MODEL_FILE" --alias "${LOCAL_MODEL:-qwen2.5-1.5b-instruct}" \
    --host 127.0.0.1 --port 18089 -c 16384 -np "${SYN_AUDIT_WORKERS:-3}" \
    --temp 0 --seed 19 -n 4096 > output/llama-server.log 2>&1 &
  MODEL_PID=$!
  for _ in {1..90}; do
    curl -fsS "$MODEL_URL" >/dev/null 2>&1 && break
    sleep 1
  done
  if ! curl -fsS "$MODEL_URL" >/dev/null 2>&1; then
    print "Локальная модель не запустилась. Подробности: output/llama-server.log"
    exit 1
  fi
fi

if (( APP_ALREADY_RUNNING )); then
  open "$APP_URL"
  if [[ -n "$MODEL_PID" ]]; then
    wait "$MODEL_PID"
  fi
  exit 0
fi

.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!
for _ in {1..30}; do
  curl -fsS "$APP_URL" >/dev/null 2>&1 && break
  sleep 1
done
if ! curl -fsS "$APP_URL" >/dev/null 2>&1; then
  print "Веб-сервис не запустился. Проверьте настройки Supabase в .env и зависимости из README.md."
  exit 1
fi

open "$APP_URL"
wait "$API_PID"
