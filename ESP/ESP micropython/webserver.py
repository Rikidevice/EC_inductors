# webserver.py — веб-сервер + страница для EC Monitor
import os
import socket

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
  .wrap{width:100%;max-width:720px}
  h1{font-size:1.4rem;font-weight:600;margin-bottom:16px;color:var(--ac);letter-spacing:.5px}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px}
  .card{background:var(--card);border-radius:14px;padding:16px 18px;
        box-shadow:0 4px 14px rgba(0,0,0,.35);border:1px solid #334155}
  .lbl{font-size:.75rem;color:var(--mut);text-transform:uppercase;letter-spacing:.8px}
  .val{font-size:1.6rem;font-weight:700;margin-top:6px;color:var(--ac);font-variant-numeric:tabular-nums}
  .unit{font-size:.9rem;color:var(--mut);font-weight:400;margin-left:4px}
  .btn{display:inline-block;margin-top:18px;padding:10px 18px;background:var(--ac);color:#0f172a;
       border-radius:10px;text-decoration:none;font-weight:600}
  .btn:hover{opacity:.85}
  .foot{margin-top:14px;font-size:.75rem;color:var(--mut)}
</style></head><body><div class="wrap">
<h1>EC / TDS Monitor</h1><div class="grid">
"""

HTML_TAIL = """</div>
<a class="btn" href="/data.csv">Скачать data.csv</a>
<div class="foot">Обновление: <span id="ts">—</span></div>
<script>
setTimeout(()=>location.reload(), 1500);
document.getElementById('ts').textContent = new Date().toLocaleTimeString();
</script>
</div></body></html>
"""

# Данные для страницы. Основной скрипт обновляет этот словарь.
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

# ---- Инициализация сервера ----
srv = None

def start(port=80):
    global srv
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
        conn.settimeout(0.5)
        req = b""
        while b"\r\n\r\n" not in req and len(req) < 1024:
            chunk = conn.recv(256)
            if not chunk:
                break
            req += chunk
        line = req.split(b"\r\n", 1)[0].decode()
        parts = line.split()
        path = parts[1] if len(parts) >= 2 else "/"

        if path.startswith("/data.csv"):
            _http_serve_file(conn, csv_path)
        elif path == "/" or path.startswith("/index"):
            body = build_page().encode()
            _http_send(conn, "200 OK", "text/html; charset=utf-8", body)
        else:
            _http_send(conn, "404 Not Found", "text/plain", b"404")
    except Exception as e:
        print("http_poll:", e)
    finally:
        try:
            conn.close()
        except Exception:
            pass