"""Gọi HTTP bằng thư viện chuẩn, có nhớ tạm theo URL để nhiều chỉ số dùng chung một lần tải."""
import json
import ssl
import threading
import time
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
_CTX = ssl.create_default_context()
_CACHE = {}
_LOCKS = {}
_MASTER = threading.Lock()
CALLS = {"n": 0, "seconds": 0.0}


class FetchError(Exception):
    pass


def http(url, method="GET", body=None, headers=None, timeout=25, retries=1):
    """Trả bytes khi HTTP 200; lỗi thì ném FetchError (thông báo ngắn, tiếng Việt)."""
    data = None
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "vi,en;q=0.8"}
    if headers:
        h.update(headers)
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        else:
            data = body.encode() if isinstance(body, str) else body
    key = (url, method, data)
    with _MASTER:
        lock = _LOCKS.setdefault(key, threading.Lock())
    with lock:  # cùng một URL thì chỉ một luồng gọi, luồng sau dùng kết quả nhớ
        if key not in _CACHE:
            try:
                _CACHE[key] = _fetch(url, method, data, h, timeout, retries)
            except FetchError as e:
                _CACHE[key] = e
        r = _CACHE[key]
    if isinstance(r, FetchError):
        raise r
    return r


def _fetch(url, method, data, h, timeout, retries):
    last = None
    for attempt in range(retries + 1):
        t0 = time.time()
        try:
            req = urllib.request.Request(url, data=data, headers=h, method=method)
            with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
                raw = r.read()
            CALLS["n"] += 1
            CALLS["seconds"] += time.time() - t0
            return raw
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code}"
            if e.code in (400, 401, 403, 404):
                break
        except Exception as e:  # timeout, reset, SSL...
            last = type(e).__name__ + ": " + str(e)[:120]
        CALLS["n"] += 1
        if attempt < retries:
            time.sleep(2)
    raise FetchError(last or "lỗi không rõ")


def get_json(url, **kw):
    raw = http(url, **kw)
    try:
        return json.loads(raw)
    except ValueError:
        raise FetchError("trả về không phải JSON")


def get_text(url, **kw):
    return http(url, **kw).decode("utf-8", errors="ignore")
