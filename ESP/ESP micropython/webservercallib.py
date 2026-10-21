# webserver.py — веб-сервер + страница + калибровка для EC Monitor
# Совместимо с любой MicroPython (без urllib)
import os
import socket

CALIB_PATH = "/sd/calib.txt"
CALIB_DEFAULT = [
    (200000, 100.0),
    (100000, 400.0),
    (50000,  1200.0),
    (10000,  5000.0),
]

# ---- Глобальный кэш калибровки (обновляется save_calib/load_calib) ----
calib_pts = []

# ==================== HTML: главная страница ====================
HTML_HEAD = """<!DOCTYPE html>
<html lang="ru"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>EC Monitor</title>
<style>
  :root{--bg:#0f172a;--card:#1e293b;--fg:#e2e8f0;--mut:#94a3b8;--ac:#22d3ee}
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:system-ui,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--fg);
       min-height:100vh;display:flex;align-items:center;justify-content:center;padding:16px}
  .wrap{width:100%;max-width:760px}
  h1{font-size:1.4rem;font-weight:600;margin-bottom:16px;color:var(--ac);letter-spacing:.5px}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
  .card{background:var(--card);border-radius:14px;padding:16px 18px;
        box-shadow:0 4px 14px rgba(0,0,0,.35);border:1px solid #334155}
  .lbl{font-size:.75rem;color:var(--mut);text-transform:uppercase;letter-spacing:.8px}
  .val{font-size:1.6rem;font-weight:700;margin-top:6px;color:var(--ac);font-variant-numeric:tabular-nums}
  .unit{font-size:.9rem;color:var(--mut);font-weight:400;margin-left:4px}
  .btn{display:inline-block;margin-top:18px;margin-right:8px;padding:10px 18px;background:var(--ac);color:#0f172a;
       border-radius:10px;text-decoration:none;font-weight:600;border:none;cursor:pointer;font-size:1rem}
  .btn:hover{opacity:.85}
  .btn.sec{background:#334155;color:var(--fg)}
  .foot{margin-top:14px;font-size:.75rem;color:var(--mut)}
</style></head><body><div class="wrap">
<h1>EC / TDS Monitor</h1><div class="grid">
"""

HTML_TAIL = """</div>
<a class="btn" href="/calib">Калибровка</a>
<a class="btn sec" href="/data.csv">Скачать data.csv</a>
<div class="foot">Обновление: <span id="ts">—</span></div>
<script>
setTimeout(()=>location.reload(), 1500);
document.getElementById('ts').textContent = new Date().toLocaleTimeString();
</script>
</div></body></html>
"""

# ==================== HTML: страница калибровки ====================
CALIB_HEAD = """<!DOCTYPE html>
<html lang="ru"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Калибровка EC</title>
<style>
  :root{--bg:#0f172a;--card:#1e293b;--fg:#e2e8f0;--mut:#94a3b8;--ac:#22d3ee}
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:system-ui,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--fg);
       min-height:100vh;display:flex;align-items:center;justify-content:center;padding:16px}
  .wrap{width:100%;max-width:760px}
  h1{font-size:1.4rem;font-weight:600;margin-bottom:16px;color:var(--ac)}
  .card{background:var(--card);border-radius:14px;padding:16px 18px;border:1px solid #334155}
  .lbl{font-size:.8rem;color:var(--mut);text-transform:uppercase;letter-spacing:.8px;margin-bottom:10px}
  table{width:100%;border-collapse:collapse}
  th{font-size:.75rem;color:var(--mut);text-align:left;padding:4px}
  td{padding:6px 4px}
  input[type=number]{width:100%;padding:8px 10px;border-radius:8px;border:1px solid #334155;
        background:#0b1220;color:var(--fg);font-size:1rem}
  input:focus{outline:none;border-color:var(--ac)}
  .btn{display:inline-block;margin-top:18px;margin-right:8px;padding:10px 18px;background:var(--ac);color:#0f172a;
       border-radius:10px;text-decoration:none;font-weight:600;border:none;cursor:pointer;font-size:1rem}
  .btn:hover{opacity:.85}
  .btn.sec{background:#334155;color:var(--fg)}
  .hint{font-size:.75rem;color:var(--mut);margin-top:8px}
  .ok{color:#22c55e;margin-top:12px}
  .err{color:#f87171;margin-top:12px}
</style></head><body><div class="wrap">
<h1>Калибровка EC</h1>
"""

# Данные для главной страницы. Основной скрипт обновляет этот словарь.
web_data = {
    "freq": 0, "adc": 0, "temp": 0.0,
    "temp_dht": 0.0, "hum_dht": 0.0,
    "tds": 0.0, "ec": 0.0,
}

def build_page():
    d = web_data
    def card(lbl, val, unit=""):
        return ('<div class="card"><div class="lbl">%s</div>'
                '<div class="val">%s<span class="unit">%s</span></div></div>'
                % (lbl, val, unit))
    return (HTML_HEAD
        + card("Freq", "%.0f" % d["freq"], "Hz")
        + card("ADC", "%.0f" % d["adc"])
        + card("DS18B20", "%.4f" % d["temp"], "°C")
        + card("DHT22 t", "%.2f" % d["temp_dht"], "°C")
        + card("DHT22 h", "%.2f" % d["hum_dht"], "%")
        + card("TDS", "%.2f" % d["tds"], "ppm")
        + card("EC", "%.2f" % d["ec"], "uS")
        + HTML_TAIL)

def build_calib_page(msg="", is_err=False):
    pts = calib_pts if len(calib_pts) >= 2 else load_calib()
    rows = ""
    for i in range(4):
        if i < len(pts):
            fr, us = pts[i]
        else:
            fr, us = 0.0, 0.0
        rows += (
            '<tr>'
            '<td><input type="number" step="any" name="f%d" value="%.6g"></td>'
            '<td><input type="number" step="any" name="u%d" value="%.6g"></td>'
            '</tr>' % (i, fr, i, us)
        )
    if msg:
        cls = "err" if is_err else "ok"
        msg_html = '<div class="%s">%s</div>' % (cls, msg)
    else:
        msg_html = ""
    return (
        CALIB_HEAD
        + '<form method="POST" action="/calib">'
        + '<div class="card"><div class="lbl">Калибровочные точки (freq → мкСм)</div>'
        + '<table><tr><th>freq</th><th>мкСм</th></tr>'
        + rows
        + '</table>'
        + '<div class="hint">Нужно минимум 2 точки. Порядок не важен — программа сортирует по freq. '
          'Между точками — линейная интерполяция. Изменения применяются сразу, без перезагрузки.</div>'
        + msg_html
        + '</div>'
        + '<button class="btn" type="submit">Сохранить</button>'
        + '<a class="btn sec" href="/">Назад</a>'
        + '</form>'
        + '</div></body></html>'
    )

# ==================== КАЛИБРОВКА ====================

def load_calib():
    """Читает /sd/calib.txt и обновляет глобальный кэш calib_pts."""
    global calib_pts
    pts = []
    try:
        with open(CALIB_PATH, "r") as f:
            for line in f:
                line = line.strip().replace(",", ".")
                if not line or line.startswith("#"):
                    continue
                parts = line.replace(";", " ").split()
                if len(parts) < 2:
                    continue
                try:
                    fr = float(parts[0])
                    us = float(parts[1])
                    pts.append((fr, us))
                except ValueError:
                    continue
    except OSError:
        pass

    if len(pts) < 2:
        pts = list(CALIB_DEFAULT)
    pts.sort(key=lambda p: p[0])
    calib_pts = pts
    return pts

def save_calib(pts):
    """Сохраняет точки в /sd/calib.txt И сразу обновляет кэш calib_pts."""
    global calib_pts
    try:
        with open(CALIB_PATH, "w") as f:
            for fr, us in pts:
                f.write("%.6g;%.6g\n" % (fr, us))
        pts_sorted = sorted(pts, key=lambda p: p[0])
        calib_pts = pts_sorted
        return True
    except Exception as e:
        print("save_calib:", e)
        return False

def calibrate(freq, pts=None):
    """Линейная интерполяция freq -> мкСм. По умолчанию берёт глобальный calib_pts (сразу актуальный)."""
    if pts is None:
        pts = calib_pts
        if len(pts) < 2:
            pts = load_calib()
    if len(pts) < 2:
        return 0.0
    x = float(freq)
    if x <= pts[0][0]:
        (x0, y0), (x1, y1) = pts[0], pts[1]
    elif x >= pts[-1][0]:
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
    else:
        (x0, y0), (x1, y1) = pts[0], pts[1]
        for i in range(len(pts) - 1):
            if pts[i][0] <= x <= pts[i + 1][0]:
                (x0, y0), (x1, y1) = pts[i], pts[i + 1]
                break
    if x1 == x0:
        return y0
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)

# ==================== HTTP ====================

def _http_send(conn, status, ctype, body, extra=""):
    try:
        conn.send("HTTP/1.0 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n%s\r\n"
                  % (status, ctype, len(body), extra))
        conn.send(body)
    except Exception as e:
        print("http_send:", e)

def _http_serve_file(conn, path):
    try:
        size = os.stat(path)[6]
        conn.send("HTTP/1.0 200 OK\r\nContent-Type: text/csv\r\n"
                  "Content-Disposition: attachment; filename=\"data.csv\"\r\n"
                  "Content-Length: %d\r\n\r\n" % size)
        with open(path, "rb") as f:
            while True:
                chunk = f.read(1024)
                if not chunk:
                    break
                conn.send(chunk)
    except Exception as e:
        print("http_serve_file:", e)
        _http_send(conn, "404 Not Found", "text/plain", b"no file")

def _parse_calib_post(body):
    """Ручной разбор application/x-www-form-urlencoded (без urllib).
       Поддерживает f0=..&u0=.. и url-encoded значения (числа с точкой/минусом)."""
    data = {}
    for p in body.split("&"):
        if not p or "=" not in p:
            continue
        k, v = p.split("=", 1)
        # декодируем %XX и '+' -> пробел (на случай, если браузер закодировал)
        v_out = ""
        i = 0
        while i < len(v):
            c = v[i]
            if c == "%" and i + 2 < len(v) + 1:
                try:
                    v_out += chr(int(v[i+1:i+3], 16))
                    i += 3
                    continue
                except ValueError:
                    pass
            if c == "+":
                v_out += " "
            else:
                v_out += c
            i += 1
        data[k] = v_out.strip()

    pts = []
    i = 0
    while True:
        fk = "f%d" % i
        uk = "u%d" % i
        if fk not in data and uk not in data:
            break
        try:
            fr = float(data.get(fk, ""))
            us = float(data.get(uk, ""))
            pts.append((fr, us))
        except (ValueError, TypeError):
            pass
        i += 1
    return pts if len(pts) >= 2 else None

# ---- Инициализация сервера ----
srv = None

def start(port=80):
    global srv
    # загружаем калибровку в кэш при старте
    load_calib()
    try:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", port))
        srv.listen(2)
        srv.settimeout(0.05)
        print("HTTP server on :%d" % port)
        return True
    except Exception as e:
        print("HTTP init error:", e)
        srv = None
        return False

def poll(csv_path="/sd/data.csv"):
    """Обрабатывает один HTTP-запрос. Вызывать из основного цикла."""
    if srv is None:
        return
    try:
        conn, addr = srv.accept()
    except OSError:
        return
    try:
        conn.settimeout(0.8)
        req = b""
        while b"\r\n\r\n" not in req and len(req) < 4096:
            chunk = conn.recv(512)
            if not chunk:
                break
            req += chunk

        header, _, body = req.partition(b"\r\n\r\n")
        line = header.split(b"\r\n", 1)[0].decode()
        parts = line.split()
        method = parts[0] if parts else "GET"
        path = parts[1] if len(parts) >= 2 else "/"

        if method == "POST":
            clen = 0
            for h in header.split(b"\r\n"):
                if h.lower().startswith(b"content-length:"):
                    try:
                        clen = int(h.split(b":", 1)[1].strip())
                    except ValueError:
                        clen = 0
                    break
            while len(body) < clen:
                chunk = conn.recv(512)
                if not chunk:
                    break
                body += chunk

        if path.startswith("/data.csv"):
            _http_serve_file(conn, csv_path)

        elif path == "/" or path.startswith("/index"):
            page = build_page().encode()
            _http_send(conn, "200 OK", "text/html; charset=utf-8", page)

        elif path.startswith("/calib"):
            if method == "POST":
                pts = _parse_calib_post(body.decode())
                if pts and save_calib(pts):
                    page = build_calib_page("Сохранено и применено").encode()
                else:
                    page = build_calib_page("Ошибка: нужно минимум 2 корректные точки", True).encode()
                _http_send(conn, "200 OK", "text/html; charset=utf-8", page)
            else:
                page = build_calib_page().encode()
                _http_send(conn, "200 OK", "text/html; charset=utf-8", page)

        else:
            _http_send(conn, "404 Not Found", "text/plain", b"404")

    except Exception as e:
        print("http_poll:", e)
    finally:
        try:
            conn.close()
        except Exception:
            pass