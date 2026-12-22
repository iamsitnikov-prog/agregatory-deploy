#!/usr/bin/env python3
"""Ежедневная отправка страниц на переобход в Яндекс Вебмастер по API, без Claude и без мака.

Запуск:  python3 reindex.py <папка состояния> [--dry]

Берёт карту сайта с живого сайта и отправляет по дневному лимиту Яндекса:
  1) страницы, которых нет в поиске Яндекса (не чаще раза в 14 дней);
  2) страницы, у которых в карте сайта новая дата изменения с прошлой отправки.
Помнит отправленное в reindex-state.json, пишет журнал reindex-log.csv.
Google здесь нет: у него нет API для запроса индексирования обычных страниц.
"""
import csv, datetime as dt, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

TOKEN = os.environ['YANDEX_TOKEN']
OUT = sys.argv[1]
DRY = '--dry' in sys.argv
SITE = 'https://agregatory.pro'
BASELINE = '2026-11-21'   # последняя ручная отправка перед остановкой: всё, что менялось с этой даты, отправляем
REPEAT_DAYS = 14
RESERVE = 10              # немного лимита оставляем для отправки руками
MSK = dt.timezone(dt.timedelta(hours=3))
today = dt.datetime.now(MSK).date()
os.makedirs(OUT, exist_ok=True)


def call(url, params=None, body=None):
    if params:
        url += '?' + urllib.parse.urlencode(params, doseq=True)
    h = {'Authorization': f'OAuth {TOKEN}'}
    data = None
    if body is not None:
        data, h['Content-Type'] = json.dumps(body).encode(), 'application/json'
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=60) as r:
        return json.loads(r.read().decode() or '{}')


def note(s, kind='notice'):
    print(f'::{kind}::{s}')


uid = call('https://api.webmaster.yandex.net/v4/user')['user_id']
hosts = call(f'https://api.webmaster.yandex.net/v4/user/{uid}/hosts')['hosts']
hid = next(h['host_id'] for h in hosts if h['ascii_host_url'].rstrip('/') in (SITE, SITE + ':443'))
base = f'https://api.webmaster.yandex.net/v4/user/{uid}/hosts/{hid}'

req = urllib.request.Request(f'{SITE}/sitemap.xml?t={int(time.time())}', headers={'User-Agent': 'Mozilla/5.0 agregatory-reindex'})
sm = urllib.request.urlopen(req, timeout=60).read().decode()
pages = {}
for block in re.findall(r'<url>.*?</url>', sm, re.S):
    lm = re.search(r'<lastmod>([^<]+)</lastmod>', block)
    pages[re.search(r'<loc>([^<]+)</loc>', block).group(1).strip()] = lm.group(1)[:10] if lm else ''
if len(pages) < 200:
    note(f'в карте сайта только {len(pages)} адресов, что-то не так', 'error'); sys.exit(1)

in_search, off = set(), 0
while off < 5000:
    items = call(base + '/search-urls/in-search/samples', {'offset': off, 'limit': 100}).get('samples', [])
    in_search |= {x['url'] for x in items}
    if len(items) < 100:
        break
    off += 100
norm = lambda u: u.rstrip('/')
found = {norm(u) for u in in_search}
missing = [u for u in pages if norm(u) not in found]

quota = call(base + '/recrawl/quota')
left = max(0, int(quota.get('quota_remainder', 0)) - RESERVE)

sp = os.path.join(OUT, 'reindex-state.json')
state = json.load(open(sp, encoding='utf-8')) if os.path.exists(sp) else {}


def recent(u):
    s = state.get(u, {}).get('sent')
    return bool(s) and (today - dt.date.fromisoformat(s)).days < REPEAT_DAYS


def changed(u):
    return pages[u] > (state[u]['lastmod'] if u in state else BASELINE)


queue = [u for u in missing if not recent(u) or changed(u)]
queue += [u for u in pages if changed(u) and u not in queue]
note(f'в карте сайта {len(pages)}, нет в поиске Яндекса {len(missing)}, к отправке {len(queue)}, '
     f'лимит {quota.get("daily_quota")}, осталось {quota.get("quota_remainder")}')

sent = errors = 0
rows = []
for u in queue[:left]:
    if DRY:
        print('отправил бы', u); continue
    try:
        call(base + '/recrawl/queue', body={'url': u})
        res = 'requested'; sent += 1
    except urllib.error.HTTPError as ex:
        text = ex.read().decode()[:200]
        if ex.code == 409:
            res = 'already'      # уже стоит в очереди Яндекса
        elif ex.code == 429:
            note('лимит на сегодня кончился, остальное завтра'); break
        else:
            errors += 1; res = 'error'
            note(f'{u}: {ex.code} {text}', 'warning')
            if errors >= 5:
                break
    except Exception as ex:   # обрыв связи: этот адрес уйдёт завтра
        errors += 1; res = 'error'
        note(f'{u}: {ex!r}', 'warning')
        if errors >= 5:
            break
    if res != 'error':
        state[u] = {'lastmod': pages[u], 'sent': today.isoformat()}
    rows.append([today.isoformat(), u, 'yandex', res])
    time.sleep(0.4)

if not DRY:
    json.dump(state, open(sp, 'w', encoding='utf-8'), ensure_ascii=False, indent=0, sort_keys=True)
    lp = os.path.join(OUT, 'reindex-log.csv')
    first = not os.path.exists(lp)
    with open(lp, 'a', encoding='utf-8', newline='') as f:
        w = csv.writer(f)
        if first:
            w.writerow(['date', 'url', 'engine', 'result'])
        w.writerows(rows)
    json.dump({'date': today.isoformat(), 'pages': len(pages), 'in_yandex': len(pages) - len(missing),
               'missing': missing, 'queue': len(queue), 'sent': sent, 'errors': errors},
              open(os.path.join(OUT, 'reindex-last.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
note(f'отправлено {sent}, ошибок {errors}')
sys.exit(1 if errors and not sent else 0)
