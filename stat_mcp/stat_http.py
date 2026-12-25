"""縣市平台唯讀查詢共用設定。只對可重送的讀取操作重試。"""
import json
import re
import time

import requests

READ_TIMEOUT = 180
FORM_TIMEOUT = 120
ATTEMPTS = 4


def session():
    client = requests.Session()
    client.headers["User-Agent"] = "Mozilla/5.0"
    return client


def read(client, url, data=None, timeout=READ_TIMEOUT, **kwargs):
    for attempt in range(ATTEMPTS):
        try:
            if data is None:
                response = client.get(url, timeout=timeout, **kwargs)
            else:
                response = client.post(url, data=data, timeout=timeout, **kwargs)
            response.raise_for_status()
            return response
        except requests.exceptions.SSLError:
            raise
        except requests.RequestException as exc:
            if exc.response is not None and exc.response.status_code not in (408, 429, 500, 502, 503, 504):
                raise
            if attempt + 1 == ATTEMPTS:
                raise
            time.sleep(5 * (attempt + 1))


def get_json(client, url):
    try:
        return json.loads(read(client, url).content.decode("utf-8-sig"))
    except ValueError as exc:
        raise RuntimeError(f"平台未回傳有效 JSON：{url.split('?')[0]}") from exc


def year_matches(label, year):
    match = re.search(r"(?<!\d)\d{2,4}(?!\d)", label or "")
    if not match:
        return False
    value = int(match.group())
    return (value - 1911 if value >= 1912 else value) == (int(year) - 1911 if int(year) >= 1912 else int(year))


def table_rows(doc, source):
    candidates = []
    for table in doc.xpath("//table[not(.//table)]"):
        rows = [[" ".join(c.text_content().split()) for c in tr.xpath("./td|./th")]
                for tr in table.xpath(".//tr")]
        if len(rows) < 2 or not any(len(r) >= 2 for r in rows):
            continue
        if not any(re.search(r"[一-鿿A-Za-z]", x) for r in rows[:3] for x in r):
            continue
        count = sum(bool(re.fullmatch(r"[-－—…]|[-+]?\d[\d,.]*%?", x)) for r in rows[1:] for x in r[1:])
        if count:
            candidates.append((count, rows))
    if not candidates:
        raise ValueError(f"{source} 查無可辨識的表頭與資料列，請確認條件及平台版型")
    return max(candidates, key=lambda pair: pair[0])[1]
