"""Refresh the two independent catalogs; publish only validated, attributable data."""
import concurrent.futures
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import re
import time
import urllib.parse
import urllib.request

CST = dt.timezone(dt.timedelta(hours=8))
START = dt.datetime(2016, 1, 1, tzinfo=CST)
CEIC_URL = 'https://www.ceic.ac.cn/data/data.json'
DOMESTIC = tuple('北京 天津 河北 山西 内蒙古 辽宁 吉林 黑龙江 上海 江苏 浙江 安徽 福建 江西 山东 河南 湖北 湖南 广东 广西 海南 重庆 四川 贵州 云南 西藏 陕西 甘肃 青海 宁夏 新疆 台湾 香港 澳门 南海 东海 黄海 渤海'.split())
SCIENCE = ('time', 'magnitude', 'mag_type', 'latitude', 'longitude', 'depth_km', 'place', 'url')


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def read_embedded(html):
    return json.loads(re.search(r'const DATA=(.*?),LAND=', html).group(1))


def fetch(url):
    for attempt in range(3):
        try:
            request = urllib.request.Request(url, headers={'User-Agent': 'EarthquakeMapDaily/1.0 (public scientific catalog)', 'Cache-Control': 'no-cache'})
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read()
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def decode_json(raw):
    # Reject corrupt Chinese text instead of silently importing replacement characters.
    text = raw.decode('utf-8-sig')
    if '\ufffd' in text:
        raise ValueError('Replacement characters in upstream JSON')
    return json.loads(text)


def checked_event(event, cutoff, regional=False):
    stamp = dt.datetime.fromisoformat(event['time'])
    if stamp.tzinfo is None or not START <= stamp <= cutoff:
        raise ValueError('Event outside requested time window')
    for key in ('magnitude', 'latitude', 'longitude', 'depth_km'):
        if not isinstance(event[key], (int, float)) or not math.isfinite(event[key]):
            raise ValueError('Invalid numeric field: ' + key)
    if not (5 <= event['magnitude'] <= 10 and -90 <= event['latitude'] <= 90 and -180 <= event['longitude'] <= 180 and -10 <= event['depth_km'] <= 800):
        raise ValueError('Out-of-range scientific field')
    if regional and not (70 <= event['longitude'] <= 145 and 0 <= event['latitude'] <= 55):
        raise ValueError('Event outside USGS regional window')
    if not event['url'].startswith('https://') or not event['place'] or '\ufffd' in event['place']:
        raise ValueError('Missing source or invalid location')
    if event['year'] != stamp.astimezone(CST).year:
        raise ValueError('Year does not match Beijing time')
    return event


def domestic_event(row, stamp, source, url, raw_path, **extra):
    return dict(id='CEA-' + stamp.strftime('%Y%m%d%H%M%S'), source=source,
                time=stamp.isoformat(), date=stamp.strftime('%Y-%m-%d %H:%M:%S'), year=stamp.year,
                magnitude=float(row['magnitude']), mag_type='M（原站未说明标度）',
                latitude=float(row['latitude']), longitude=float(row['longitude']),
                depth_km=float(row['depth']), place=row['location'], url=url,
                source_file=raw_path, source_page='', source_row='', **extra)


def get_annual(year, cutoff, get):
    events = []
    page = pages = 1
    expected = None
    while page <= pages:
        url = f'https://www.cea.gov.cn/eportal/ui?struts.portlet.mode=view&struts.portlet.action=/portlet/chinaEarthquake!toView.action&pageId=366513&year={year}&currentPage={page}'
        raw_path = f'cea_{year}_p{page}.html'
        text = get(url, raw_path).decode('utf-8-sig')
        match = re.search(r'var\s+earthList\s*=\s*(\[.*?\]);', text, re.S)
        total = re.search(r'id="totalCount"[^>]*value="(\d+)"', text)
        if not match or not total:
            raise ValueError('Missing annual catalog or total count')
        count = int(total.group(1))
        if expected is not None and count != expected:
            raise ValueError('Annual pagination changed during download')
        expected = count
        rows = json.loads(match.group(1))
        events.extend((row, url, raw_path, page, i) for i, row in enumerate(rows, 1))
        pages = max([pages] + [int(n) for n in re.findall(r'currentPage=(\d+)', text)])
        if pages > 100:
            raise ValueError('Unexpected annual pagination')
        page += 1
    if len(events) != expected:
        raise ValueError('Incomplete annual pagination')
    normalized = []
    for row, url, path, page, position in events:
        stamp = dt.datetime.fromisoformat(row['orig_time'].removesuffix('.0')).replace(tzinfo=CST)
        if stamp > cutoff or float(row['num_mag']) < 5:
            continue
        e = domestic_event(dict(magnitude=row['num_mag'], latitude=row['latitude'], longitude=row['longitude'], depth=row['depth'], location=row['epicenter']), stamp, '中国地震局年度栏目', url, path)
        e.update(source_page=page, source_row=position)
        normalized.append(checked_event(e, cutoff))
    return normalized


def get_bulletins(cutoff, get):
    rows = decode_json(get(CEIC_URL, 'ceic.json'))
    if not isinstance(rows, list) or not rows:
        raise ValueError('Empty official bulletin feed')
    stamps = [dt.datetime.fromisoformat(row['time']).replace(tzinfo=CST) for row in rows]
    if max(stamps) < cutoff - dt.timedelta(days=7):
        raise ValueError('Official bulletin feed is stale')
    events = []
    for row, stamp in zip(rows, stamps):
        if not START <= stamp <= cutoff or float(row['magnitude']) < 5 or not row['location'].startswith(DOMESTIC):
            continue
        event = domestic_event(row, stamp, '中国地震台网官方地震目录', 'https://www.ceic.ac.cn/', 'ceic.json',
                               upstream_id=row['id'], additional_source_url=CEIC_URL,
                               catalog_status='supplemented_from_official_bulletin')
        events.append(checked_event(event, cutoff))
    return events


def get_usgs(cutoff, get):
    params = dict(format='geojson', starttime='2015-12-31T16:00:00', endtime=cutoff.astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S'), minmagnitude=5, minlatitude=0, maxlatitude=55, minlongitude=70, maxlongitude=145, eventtype='earthquake', orderby='time-asc', limit=20000)
    url = 'https://earthquake.usgs.gov/fdsnws/event/1/query?' + urllib.parse.urlencode(params)
    payload = decode_json(get(url, 'usgs.geojson'))
    count_url = 'https://earthquake.usgs.gov/fdsnws/event/1/count?' + urllib.parse.urlencode({k: v for k, v in params.items() if k not in ('format', 'orderby', 'limit')})
    count = int(get(count_url, 'usgs_count.txt'))
    if count != len(payload['features']) or count != payload.get('metadata', {}).get('count', count):
        raise ValueError('USGS count and query disagree; retry next run')
    if not count or count >= 20000:
        raise ValueError('Empty or truncated USGS query')
    events = []
    for f in payload['features']:
        p = f['properties']
        lon, lat, depth = f['geometry']['coordinates']
        stamp = dt.datetime.fromtimestamp(p['time'] / 1000, CST)
        e = dict(id=f['id'], source='USGS ComCat', time=stamp.isoformat(), date=stamp.strftime('%Y-%m-%d %H:%M:%S'), year=stamp.year, magnitude=p['mag'], mag_type=p['magType'], latitude=lat, longitude=lon, depth_km=depth, place=p['place'], url=p['url'], source_file='usgs.geojson', source_page='', source_row='')
        events.append(checked_event(e, cutoff, regional=True))
    return events


def merge_domestic(old, annual, bulletins):
    merged = {e['id']: dict(e) for e in old}
    for e in annual:
        merged[e['id']] = e
    for e in bulletins:
        if e['id'] not in merged or merged[e['id']].get('source') == '中国地震台网官方地震目录':
            merged[e['id']] = e
    return list(merged.values())


def differences(before, after):
    a, b = ({e['id']: e for e in rows} for rows in (before, after))
    return dict(added=[b[i] for i in sorted(b.keys() - a.keys())], removed=[a[i] for i in sorted(a.keys() - b.keys())],
                revised=[dict(id=i, fields={k: dict(old=a[i].get(k), new=b[i].get(k)) for k in SCIENCE if a[i].get(k) != b[i].get(k)}) for i in sorted(a.keys() & b.keys()) if any(a[i].get(k) != b[i].get(k) for k in SCIENCE)])


def refresh(root, cutoff=None, fetcher=fetch):
    root = Path(root)
    cutoff = (cutoff or dt.datetime.now(CST)).astimezone(CST).replace(microsecond=0)
    stamp = cutoff.isoformat()
    html_path = root / 'index.html'
    html = html_path.read_text(encoding='utf-8')
    old = read_embedded(html)
    status_path = root / 'data/update-status.json'
    meta = json.loads(status_path.read_text(encoding='utf-8'))
    previous = json.loads(json.dumps(meta))
    meta.update(checked_at=stamp, schedule='每天北京时间08:15（GitHub排队可能稍延迟）')
    raw_dir = root / 'work/update-raw'
    manifest = []

    def get(url, name):
        raw = fetcher(url)
        path = raw_dir / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        manifest.append(dict(url=url, path=name, sha256=hashlib.sha256(raw).hexdigest(), retrieved_at=stamp))
        return raw

    # Refresh the previous year too around New Year so late annual records are retained.
    years = [cutoff.year] + ([cutoff.year - 1] if cutoff.month <= 2 else [])
    jobs = {'annual': lambda: [e for y in years for e in get_annual(y, cutoff, get)],
            'bulletins': lambda: get_bulletins(cutoff, get), 'usgs': lambda: get_usgs(cutoff, get)}
    results, errors = {}, {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(job): name for name, job in jobs.items()}
        for future in concurrent.futures.as_completed(futures):
            name = futures[future]
            try:
                results[name] = future.result()
            except Exception as exc:
                errors[name] = f'{type(exc).__name__}: {exc}'[:500]

    data = dict(cea=merge_domestic(old['cea'], results.get('annual', []), results.get('bulletins', [])), usgs=results.get('usgs', old['usgs']))
    if 'usgs' in results and len(data['usgs']) < len(old['usgs']) * .98:
        errors['usgs'] = 'USGS catalog unexpectedly shrank by more than 2%; previous data retained'
        data['usgs'] = old['usgs']
        del results['usgs']
    for name, entries in data.items():
        entries.sort(key=lambda e: e['time'])
        if len({e['id'] for e in entries}) != len(entries):
            raise ValueError('Duplicate earthquake IDs')
        for e in entries:
            checked_event(e, cutoff, regional=name == 'usgs')
        info = meta['sources'][name]
        if name == 'usgs':
            success = 'usgs' in results
            warning = '' if success else '本次获取失败，保留上次数据'
        else:
            success = 'annual' in results and 'bulletins' in results
            if 'annual' in results:
                info['annual_checked_at'] = stamp
            if 'bulletins' in results:
                info['bulletin_checked_at'] = stamp
            warning = '；'.join(f'{label}获取失败，保留已有记录' for key, label in [('annual', '年度目录'), ('bulletins', '最新速报')] if key in errors)
        info.update(status='ok' if success else 'partial' if name == 'cea' and ('annual' in results or 'bulletins' in results) else 'error', warning=warning, count=len(entries))
        if success:
            info['updated_at'] = stamp
        info['latest_event'] = max(e['time'] for e in entries)
    report = dict(checked_at=stamp, counts={k: len(v) for k, v in data.items()}, errors=errors,
                  changes={k: differences(old[k], data[k]) for k in data}, sources=meta['sources'])
    match = re.search(r'const DATA=(.*?),LAND=', html)
    html = html[:match.start(1)] + json.dumps(data, ensure_ascii=False, separators=(',', ':')) + html[match.end(1):]
    html, n = re.subn(r'const UPDATE_META=.*?;\n', lambda _: 'const UPDATE_META=' + json.dumps(meta, ensure_ascii=False, separators=(',', ':')) + ';\n', html)
    if n != 1:
        raise ValueError('Missing webpage update metadata')
    # All checks complete before replacing the published snapshot.
    html_path.write_text(html, encoding='utf-8')
    dump(status_path, meta)
    dump(root / 'data/latest-update.json', report)
    dump(raw_dir / 'manifest.json', sorted(manifest, key=lambda e: e['path']))
    dump(raw_dir / 'previous-status.json', previous)
    print(json.dumps(dict(checked_at=stamp, counts=report['counts'], errors=errors), ensure_ascii=True))
    for name, error in errors.items():
        print(f'::warning title={name} catalog update::{error}')
    return report


if __name__ == '__main__':
    refresh(Path(__file__).resolve().parents[1])
