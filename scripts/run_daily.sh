#!/usr/bin/env bash
# Ciclo diario completo en el Mac (lo lanza launchd; también puedes ejecutarlo a mano).
#   1) prepare: sincroniza canal, aprende, investiga, genera 20 ideas → 10 y el brief
#   2) guiones: UNA sesión de Claude Code (tu plan) escribe y valida los guiones
#   3) produce: edita los Shorts y los deja en revisión (media/review)
set -uo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate
export PATH="/usr/local/bin:/opt/homebrew/bin:$PATH"
LOG="logs/daily_$(date +%F).log"
mkdir -p logs
{
  echo "=== $(date) prepare"
  factory daily --phase prepare
  if command -v claude >/dev/null 2>&1; then
    echo "=== $(date) guiones (Claude Code)"
    claude -p "$(cat prompts/guiones_diarios.md)" \
      --max-turns 40 \
      --allowedTools "Read" "Write" "Edit" "WebFetch" "Bash(factory scripts import:*)" "Bash(date:*)" "Bash(cat:*)" "Bash(ls:*)" \
      || echo "AVISO: la sesión de Claude falló; se producen solo formatos sin guion"
  else
    echo "AVISO: 'claude' no está instalado; se producen solo formatos sin guion"
  fi
  echo "=== $(date) produce"
  factory daily --phase produce
  factory status
} >>"$LOG" 2>&1
