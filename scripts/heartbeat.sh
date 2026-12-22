#!/usr/bin/env bash
# Отметка «задача Claude отработала» для сторожа задач (jobs-watch.yml).
# Запуск из клона этого репозитория:  bash scripts/heartbeat.sh google-index | yandex-business
set -euo pipefail
name="${1:?имя задачи: google-index или yandex-business}"
case "$name" in google-index|yandex-business) ;; *) echo "неизвестная задача: $name" >&2; exit 1 ;; esac
cd "$(dirname "$0")/.."
tmp=$(mktemp -d); trap 'git worktree remove --force "$tmp/log" 2>/dev/null || true; rm -rf "$tmp"' EXIT
for i in 1 2 3; do
  git worktree remove --force "$tmp/log" 2>/dev/null || true
  git fetch -q --depth 1 origin seo-log
  git worktree add -q --detach "$tmp/log" FETCH_HEAD
  python3 - "$tmp/log/heartbeat.json" "$name" <<'P'
import datetime, json, os, sys
p, name = sys.argv[1:]
d = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
d[name] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
json.dump(d, open(p, 'w', encoding='utf-8'), indent=1)
P
  git -C "$tmp/log" add heartbeat.json
  git -C "$tmp/log" commit -qm "Отметка: $name"
  if git -C "$tmp/log" push -q origin HEAD:refs/heads/seo-log; then echo "отметка $name поставлена"; exit 0; fi
  sleep 5
done
echo "не удалось поставить отметку" >&2; exit 1
