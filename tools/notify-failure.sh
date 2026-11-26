#!/usr/bin/env bash
# Aviso cuando falla la actualización diaria.
#
# Orden de canales:
#   1. Telegram (si existen los secretos TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID).
#   2. Webhook genérico JSON (si existe ALERT_WEBHOOK_URL; sirve Slack, Discord,
#      Zapier o cualquier endpoint que acepte {"text": "..."}).
#   3. Si no hay ninguno configurado, el aviso queda en el resumen del job y
#      GitHub notifica por correo al propietario del repositorio.
#
# Nunca hace fallar el job: el fallo original ya está registrado.

set -uo pipefail

RUN_URL="${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY:-repo}/actions/runs/${GITHUB_RUN_ID:-0}"
TEXTO="Aviso Premios MX: la actualizacion automatica fallo. Revisa el registro: ${RUN_URL}"

if [ -n "${TELEGRAM_BOT_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
  if curl -fsS --max-time 20 -X POST \
      "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
      --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
      --data-urlencode "text=${TEXTO}" \
      --data-urlencode "disable_web_page_preview=true" >/dev/null 2>&1; then
    echo "Aviso enviado por Telegram."
    exit 0
  fi
  echo "No se pudo enviar por Telegram; se intenta el webhook."
fi

if [ -n "${ALERT_WEBHOOK_URL:-}" ]; then
  if curl -fsS --max-time 20 -X POST "${ALERT_WEBHOOK_URL}" \
      -H "Content-Type: application/json" \
      -d "{\"text\":\"${TEXTO}\"}" >/dev/null 2>&1; then
    echo "Aviso enviado al webhook."
    exit 0
  fi
  echo "No se pudo enviar al webhook."
fi

echo "${TEXTO}"
echo "Sin canales de aviso configurados: el fallo queda en el resumen del job."
exit 0
