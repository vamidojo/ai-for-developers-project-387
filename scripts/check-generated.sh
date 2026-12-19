#!/usr/bin/env bash
# Проверяет, что закоммиченные сгенерированные файлы совпадают с результатом `mise run gen`.
# Снимок хешей до и после генерации: ручная правка или устаревший контракт меняют результат.
set -euo pipefail

cd "$(dirname "$0")/.."

GENERATED_DIRS=(
  "api/generated"
  "frontend/src/api/generated"
)

snapshot() {
  for dir in "${GENERATED_DIRS[@]}"; do
    if [ -d "$dir" ]; then
      find "$dir" -type f -print0 | sort -z | xargs -0 shasum
    fi
  done
}

before="$(snapshot)"
mise run gen
after="$(snapshot)"

if [ "$before" != "$after" ]; then
  echo "Сгенерированные файлы расходятся с контрактом TypeSpec." >&2
  echo "Не правьте их вручную: измените api/main.tsp, запустите 'mise run gen' и закоммитьте результат." >&2
  diff <(echo "$before") <(echo "$after") >&2 || true
  exit 1
fi
