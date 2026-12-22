#!/usr/bin/env python3
"""Караул слияний: видит новый коммит в main сайта и сразу запускает выкладку (deploy.yml).

Ключи от чужого репозитория не нужны: код сайта открыт, а выкладку запускает токен этого репозитория.
Если версия через 20 минут так и не выложена (сбой), запускает выкладку ещё один раз.
"""
import json, os, subprocess, time, urllib.error, urllib.parse, urllib.request

SITE = 'https://github.com/iamsitnikov-prog/food-delivery-site-10'
API = f'https://api.github.com/repos/{os.environ["GITHUB_REPOSITORY"]}'
POLL, SETTLE, RECHECK = 30, 20, 20 * 60
END = time.time() + float(os.environ.get('WATCH_SECONDS', 5 * 3600 + 40 * 60))


def api(path, body=None):
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': f'Bearer {os.environ["GH_TOKEN"]}', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or 'null')


def head():
    out = subprocess.run(['git', 'ls-remote', SITE, 'refs/heads/main'], capture_output=True, text=True, timeout=60, check=True).stdout
    return out.split()[0]


def deployed(sha):   # отметка deployed-<коммит>-… ставится только после успешной выкладки
    return api('/actions/caches?' + urllib.parse.urlencode({'key': f'deployed-{sha}', 'per_page': 1}))['total_count'] > 0


def busy():
    return any(api(f'/actions/workflows/deploy.yml/runs?status={s}&per_page=1')['total_count'] for s in ('in_progress', 'queued', 'pending'))


def start(sha, why):
    api('/actions/workflows/deploy.yml/dispatches', {'ref': 'main'})
    print(f'::notice::{why}: запускаю выкладку {sha[:7]}', flush=True)


seen, retried, check_at = None, set(), 0
while time.time() < END:
    try:
        sha = head()
        if seen is None:
            # после перезапуска караула: слияние могло случиться в промежутке
            if not deployed(sha) and not busy():
                start(sha, 'не выложенная версия')
            seen, check_at = sha, time.time() + RECHECK
        elif sha != seen:
            time.sleep(SETTLE)   # несколько слияний подряд собираем одной выкладкой
            sha = head()
            start(sha, 'новое слияние')
            seen, check_at = sha, time.time() + RECHECK
        elif time.time() > check_at:
            check_at = time.time() + RECHECK
            if sha not in retried and not deployed(sha) and not busy():
                retried.add(sha)
                start(sha, 'прошлая выкладка не удалась, повтор')
    except Exception as ex:
        print('сбой опроса, повторю:', repr(ex), flush=True)
    time.sleep(POLL)
