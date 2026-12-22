#!/usr/bin/env python3
"""Разбор падения показов 14–20.12.2026: разовая выгрузка, только чтение.

Вебмастер: показы и клики по дням отдельно для компьютеров и телефонов, история показов,
история числа страниц в поиске. Метрика: визиты из поиска по дням.
"""
import datetime as dt, json, os, sys, urllib.error, urllib.parse, urllib.request

TOKEN, OUT = os.environ['YANDEX_TOKEN'], sys.argv[1]
os.makedirs(OUT, exist_ok=True)


def call(url, params=None, body=None):
    if params:
        url += '?' + urllib.parse.urlencode(params, doseq=True)
    data = json.dumps(body).encode() if body is not None else None
    h = {'Authorization': f'OAuth {TOKEN}', 'Content-Type': 'application/json'}
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=60) as r:
        return json.loads(r.read().decode())


def step(name, fn):
    try:
        res = fn()
        with open(os.path.join(OUT, name + '.json'), 'w', encoding='utf-8') as f:
            json.dump(res, f, ensure_ascii=False)
        print(name, 'ок', len(res))
    except Exception as ex:
        print(name, 'ОШИБКА', ex, ex.read().decode()[:300] if isinstance(ex, urllib.error.HTTPError) else '')


uid = call('https://api.webmaster.yandex.net/v4/user')['user_id']
hosts = call(f'https://api.webmaster.yandex.net/v4/user/{uid}/hosts')['hosts']
hid = next(h['host_id'] for h in hosts if h['ascii_host_url'].rstrip('/') in ('https://agregatory.pro', 'https://agregatory.pro:443'))
base = f'https://api.webmaster.yandex.net/v4/user/{uid}/hosts/{hid}'


def analytics(kind, device):
    def f():
        rows, off = [], 0
        while off < 10000:
            t = call(base + '/query-analytics/list', body={'offset': off, 'limit': 500, 'device_type_indicator': device,
                                                           'text_indicator': kind}).get('text_indicator_to_statistics') or []
            rows += t
            if len(t) < 500:
                break
            off += 500
        return rows
    return f


for dev in ('DESKTOP', 'MOBILE', 'TABLET'):
    step(f'url_{dev.lower()}', analytics('URL', dev))
for dev in ('ALL', 'DESKTOP', 'MOBILE'):
    step(f'query_{dev.lower()}', analytics('QUERY', dev))
span = {'date_from': '2026-10-15', 'date_to': '2026-12-21'}
step('shows_history', lambda: call(base + '/search-queries/all/history', {**span, 'query_indicator': ['TOTAL_SHOWS', 'TOTAL_CLICKS']}))
step('insearch_history', lambda: call(base + '/search-urls/in-search/history', span))
step('events_history', lambda: call(base + '/search-urls/events/history', span))
step('sqi_history', lambda: call(base + '/sqi-history', span))
step('summary', lambda: call(base + '/summary'))
step('diagnostics', lambda: call(base + '/diagnostics'))


def metrika(dims, filters):
    return lambda: call('https://api-metrika.yandex.net/stat/v1/data', {
        'ids': '112965538', 'metrics': 'ym:s:visits,ym:s:users', 'dimensions': dims, 'date1': '2026-11-01',
        'date2': '2026-12-21', 'limit': 5000, 'accuracy': 'full', 'lang': 'ru', 'sort': 'ym:s:date',
        'filters': f"{filters} AND ym:s:isRobot=='No'"})


step('mk_days', metrika('ym:s:date,ym:s:lastSearchEngineRoot', "ym:s:lastTrafficSource=='organic'"))
step('mk_pages_days', metrika('ym:s:date,ym:s:lastSearchEngineRoot,ym:s:startURLPath', "ym:s:lastTrafficSource=='organic'"))
