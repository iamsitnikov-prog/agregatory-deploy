#!/usr/bin/env python3
"""Еженедельные позиции сайта в Яндексе по данным Вебмастера, без Claude.

Запуск:  python3 positions.py <папка состояния> <сообщение.txt>

Последние 7 доступных дней сравниваются с 7 предыдущими. Позиция запроса это
средняя по показам. Считаются все запросы с показами, отдельно ключевые из
positions-queries.txt. Полная таблица: positions-<дата>.csv и positions-history.csv.
"""
import csv, datetime as dt, json, os, sys, urllib.parse, urllib.request

TOKEN, OUT, MSG = os.environ['YANDEX_TOKEN'], sys.argv[1], sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
today = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()


def call(url, body=None):
    h = {'Authorization': f'OAuth {TOKEN}', 'Content-Type': 'application/json'}
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=60) as r:
        return json.loads(r.read().decode())


uid = call('https://api.webmaster.yandex.net/v4/user')['user_id']
hosts = call(f'https://api.webmaster.yandex.net/v4/user/{uid}/hosts')['hosts']
hid = next(h['host_id'] for h in hosts if h['ascii_host_url'].rstrip('/') in ('https://agregatory.pro', 'https://agregatory.pro:443'))
rows, off = [], 0
while off < 10000:
    r = call(f'https://api.webmaster.yandex.net/v4/user/{uid}/hosts/{hid}/query-analytics/list',
             {'offset': off, 'limit': 500, 'device_type_indicator': 'ALL', 'text_indicator': 'QUERY'})
    t = r.get('text_indicator_to_statistics') or []
    rows += t
    if len(t) < 500:
        break
    off += 500

data, dates = {}, set()
for x in rows:
    by = {}
    for s in x['statistics']:
        by.setdefault(s['date'], {})[s['field']] = s['value']
    dates |= set(by)
    data[x['text_indicator']['value'].lower()] = (by, (x.get('popular_complementary_indicator') or {}).get('value', ''))
if len(dates) < 8:
    print(f'::error::Вебмастер отдал данные только за {len(dates)} дней'); sys.exit(1)
last = dt.date.fromisoformat(max(dates))
week = {(last - dt.timedelta(days=i)).isoformat() for i in range(7)}
prev = {(last - dt.timedelta(days=i)).isoformat() for i in range(7, 14)}


def agg(by, days):
    imp = sum(by[d].get('IMPRESSIONS', 0) for d in by if d in days)
    clk = sum(by[d].get('CLICKS', 0) for d in by if d in days)
    pos = sum(by[d].get('IMPRESSIONS', 0) * by[d].get('POSITION', 0) for d in by if d in days)
    return imp, clk, (pos / imp if imp else None)


table = []
for q, (by, url) in data.items():
    a, b = agg(by, week), agg(by, prev)
    if a[0] or b[0]:
        table.append((q, url, *a, *b))
table.sort(key=lambda r: -r[2])
ncol = lambda v: '' if v is None else round(v, 1)
with open(os.path.join(OUT, f'positions-{today}.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f, delimiter=';')
    w.writerow(['запрос', 'страница', 'показы', 'клики', 'место', 'показы неделей раньше', 'клики неделей раньше', 'место неделей раньше'])
    w.writerows([[r[0], r[1], int(r[2]), int(r[3]), ncol(r[4]), int(r[5]), int(r[6]), ncol(r[7])] for r in table])

keys = [l.strip().lower() for l in open(os.path.join(HERE, 'positions-queries.txt'), encoding='utf-8') if l.strip() and not l.startswith('#')]
T = {r[0]: r for r in table}


def split(rs, i):
    p = [r[i] for r in rs if r[i] is not None]
    return [sum(x < 3.5 for x in p), sum(3.5 <= x < 10.5 for x in p), sum(x >= 10.5 for x in p)]


seen = [T[k] for k in keys if k in T and T[k][4] is not None]
# сравниваем только запросы, которые показывались в обе недели: иначе запрос без показов выглядит как потеря места
kr = [r for r in seen if r[7] is not None]
now, was = split(kr, 4), split(kr, 7)
si = lambda i: int(sum(r[i] for r in table))
moves = [r for r in table if r[4] is not None and r[7] is not None and min(r[2], r[5]) >= 5 and min(r[4], r[7]) <= 15 and abs(r[4] - r[7]) >= 1.5]
up = sorted([r for r in moves if r[4] < r[7]], key=lambda r: -r[2])[:5]
down = sorted([r for r in moves if r[4] > r[7]], key=lambda r: -r[2])[:5]
ru = lambda v: f'{v:.1f}'.replace('.', ',').replace(',0', '')
line = lambda r: f'• {r[0]}: было {ru(r[7])}, стало {ru(r[4])}'
d = lambda s: dt.date.fromisoformat(s).strftime('%d.%m')
text = [f'📈 Позиции сайта в Яндексе за {d(min(week))}–{d(max(week))}', '',
        f'Показы: {si(2)} (неделей раньше {si(5)})', f'Клики: {si(3)} (неделей раньше {si(6)})', '',
        f'Ключевые запросы: за неделю показывались {len(seen)} из {len(keys)}, сравнить можно {len(kr)}:',
        f'места 1–3: {now[0]} (было {was[0]})', f'места 4–10: {now[1]} (было {was[1]})', f'ниже 10: {now[2]} (было {was[2]})']
if up:
    text += ['', 'Выросли:'] + [line(r) for r in up]
if down:
    text += ['', 'Просели:'] + [line(r) for r in down]
open(MSG, 'w', encoding='utf-8').write('\n'.join(text))
hp = os.path.join(OUT, 'positions-history.csv')
new = not os.path.exists(hp)
with open(hp, 'a', encoding='utf-8', newline='') as f:
    w = csv.writer(f)
    if new:
        w.writerow(['date', 'from', 'to', 'shows', 'clicks', 'key_seen', 'key_top3', 'key_4_10', 'key_below10'])
    w.writerow([today, min(week), max(week), si(2), si(3), len(seen), *split(seen, 4)])
print('\n'.join(text))
