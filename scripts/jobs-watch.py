#!/usr/bin/env python3
"""Сторож задач: сообщает Юрию, если регулярная задача не отработала вовремя.

Запуск:  GH_TOKEN=... python3 jobs-watch.py <папка ветки seo-log> <сообщение.txt>

Задачи на GitHub: смотрим последний успешный запуск. Задачи Claude (им нужен браузер на маке)
после каждого успешного прогона пишут отметку в heartbeat.json ветки seo-log: {"имя": "ГГГГ-ММ-ДДTЧЧ:ММ:ССZ"}.
Нет свежей отметки, значит задача выключена, упала или мак был недоступен: сообщаем каждый день, пока не починят.
"""
import datetime as dt, json, os, sys, urllib.request

LOG, MSG = sys.argv[1], sys.argv[2]
REPO = os.environ.get('GITHUB_REPOSITORY', 'iamsitnikov-prog/agregatory-deploy')
now = dt.datetime.now(dt.timezone.utc)

# (файл, как называем в сообщении, через сколько часов тишины поднимать тревогу)
GITHUB = [
    ('deploy.yml', 'выкладка сайта', 30),
    ('deploy-watch.yml', 'запуск выкладки после слияния', 14),
    ('morning-report.yml', 'утренний отчёт', 30),
    ('site-backup.yml', 'копия данных сайта', 30),
    ('lead-queries.yml', 'запросы для отчёта «Откуда заявки»', 30),
    ('reindex.yml', 'отправка страниц в Яндекс', 30),
    ('positions.yml', 'позиции в Яндексе', 24 * 8),
    ('report.yml', 'выгрузка заявок', 24 * 8),
]
# START: с какого момента считать, если отметки ещё не было (задачи включены заново 22.12.2026)
START = dt.datetime(2026, 12, 18, 9, 13, tzinfo=dt.timezone.utc)
CLAUDE = [
    ('google-index', 'отправка страниц в Google (задача Claude)', 50),
    ('yandex-business', 'публикация в Яндекс Бизнесе (задача Claude)', 24 * 7 + 6),
]


def last_ok(wf):
    req = urllib.request.Request(f'https://api.github.com/repos/{REPO}/actions/workflows/{wf}/runs?status=success&per_page=1',
                                 headers={'Authorization': f'Bearer {os.environ["GH_TOKEN"]}', 'Accept': 'application/vnd.github+json'})
    runs = json.loads(urllib.request.urlopen(req, timeout=30).read())['workflow_runs']
    return dt.datetime.fromisoformat(runs[0]['created_at'].replace('Z', '+00:00')) if runs else None


hb_path = os.path.join(LOG, 'heartbeat.json')
hb = json.load(open(hb_path, encoding='utf-8')) if os.path.exists(hb_path) else {}
bad = []


def check(name, t, limit):
    age = None if t is None else (now - t).total_seconds() / 3600
    print(f'{name}: ' + ('ни разу' if age is None else f'{age:.0f} ч назад') + f', допустимо {limit} ч')
    if age is None:
        bad.append(f'• {name}: успешных запусков не видно')
    elif age > limit:
        when = (t + dt.timedelta(hours=3)).strftime('%d.%m в %H:%M')
        bad.append(f'• {name}: последний раз сработала {when}')


for wf, name, limit in GITHUB:
    try:
        check(name, last_ok(wf), limit)
    except Exception as ex:
        bad.append(f'• {name}: не смог проверить ({ex})')
for key, name, limit in CLAUDE:
    t = hb.get(key)
    check(name, dt.datetime.fromisoformat(t.replace('Z', '+00:00')) if t else START, limit)

if bad:
    text = '⚠️ Не отработали задачи по сайту agregatory.pro:\n' + '\n'.join(bad) + '\n\nПерешлите это Claude в проект «САЙТ», он починит.'
    open(MSG, 'w', encoding='utf-8').write(text)
    print('::warning::' + ' '.join(bad))
else:
    print('::notice::все задачи отработали вовремя')
