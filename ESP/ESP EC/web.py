# web.py — простой HTTP-сервер: live-значения, калибровка, настройки, потоковое скачивание data.csv
import socket
import json
import os
from hw_setup import ip_addr
from calib import load_calib, save_calib
from settings import load_settings, save_settings

PORT = 8080
HOST = "0.0.0.0"
LOG_FILE = "/sd/data.csv"

STATE = {
    "temp_ds": None, "temp_dht": None, "hum_dht": None,
    "ph_adc": None, "ph_v": None, "ph": None,
    "res": None, "ec": None, "tds": None,
    "ip": ip_addr, "uptime": 0, "ts": 0,
}


def _fmt(v, spec="%.3f"):
    try:
        return spec % v if v is not None else "-"
    except Exception:
        return "-"


def _url_decode(s):
    """Декодирует %XX и + в строке (без urllib)."""
    out = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == '+':
            out.append(' ')
            i += 1
        elif c == '%' and i + 2 < n:
            try:
                out.append(chr(int(s[i+1:i+3], 16)))
                i += 3
            except ValueError:
                out.append(c)
                i += 1
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def _html(data, state, cfg):
    s = state or {}

    h = []
    h.append("<!DOCTYPE html><html><head>")
    h.append("<meta charset='utf-8'>")
    h.append("<meta name='viewport' content='width=device-width,initial-scale=1'>")
    h.append("<meta http-equiv='refresh' content='30'>")
    h.append("<title>EC / pH monitor</title>")
    h.append(
        "<style>"
        "*{box-sizing:border-box}"
        "body{margin:0;padding:16px;background:#0f0f14;color:#e8e8ee;"
        "font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}"
        "h1{margin:0 0 4px 0;font-size:1.4em;color:#7fd1c1}"
        ".sub{color:#889;margin:0 0 16px 0;font-size:.85em}"
        "h2{font-size:1.1em;color:#f0b86e;margin:24px 0 10px 0}"
        "h3{font-size:.95em;color:#f0b86e;margin:14px 0 6px 0;"
        "text-transform:uppercase;letter-spacing:.05em}"
        ".grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));"
        "gap:10px}"
        ".card{background:#1a1a24;border:1px solid #2a2a38;border-radius:10px;"
        "padding:10px 12px}"
        ".card .k{font-size:.75em;color:#889;text-transform:uppercase;"
        "letter-spacing:.04em}"
        ".card .v{font-size:1.35em;color:#7fd1c1;margin-top:2px;"
        "font-variant-numeric:tabular-nums}"
        ".card .u{font-size:.75em;color:#889;margin-left:2px}"
        ".form{background:#16161f;border:1px solid #2a2a38;border-radius:10px;"
        "padding:14px 16px;max-width:680px}"
        ".pairs{display:flex;flex-direction:column;gap:8px;margin:6px 0 10px 0}"
        ".pair{display:flex;align-items:center;gap:10px;flex-wrap:wrap}"
        ".pair label{display:flex;align-items:center;gap:6px;font-size:.9em;"
        "color:#ccc}"
        ".pair input{width:150px;padding:5px 8px;background:#0f0f14;color:#e8e8ee;"
        "border:1px solid #33334a;border-radius:6px;font:inherit}"
        ".pair input:focus{outline:none;border-color:#4a9}"
        ".arrow{color:#f0b86e;font-weight:600}"
        ".row{display:flex;flex-wrap:wrap;gap:10px 16px;margin:8px 0}"
        ".row label{display:flex;align-items:center;gap:6px;font-size:.9em;"
        "color:#ccc}"
        ".row input{width:150px;padding:5px 8px;background:#0f0f14;color:#e8e8ee;"
        "border:1px solid #33334a;border-radius:6px;font:inherit}"
        ".row input:focus{outline:none;border-color:#4a9}"
        "button{margin-top:14px;padding:9px 22px;font:inherit;font-weight:600;"
        "color:#001a12;background:#2bd68f;border:0;border-radius:8px;"
        "cursor:pointer}"
        "button:hover{background:#3fe6a0}"
        ".foot{margin-top:24px;font-size:.8em;color:#666}"
        ".foot a{color:#7af;text-decoration:none;margin-right:12px}"
        ".foot a:hover{text-decoration:underline}"
        "</style></head><body>"
    )

    h.append("<h1>EC / pH monitor</h1>")
    h.append("<p class='sub'>live values &middot; auto-refresh 30 s</p>")

    # ---- живые значения ----
    h.append("<div class='grid'>")

    def card(key, title, unit, spec):
        val = _fmt(s.get(key), spec)
        h.append(
            "<div class='card'><div class='k'>%s</div>"
            "<div class='v'>%s<span class='u'>%s</span></div></div>"
            % (title, val, unit)
        )

    card("temp_ds",  "T ds18b20", "C",   "%.2f")
    card("temp_dht", "T DHT22",   "C",   "%.2f")
    card("hum_dht",  "Hum DHT22", "%",   "%.1f")
    card("res",      "ADC Rx",    "",    "%.0f")
    card("ph_adc",   "pH ADC",    "",    "%.0f")
    card("ph_v",     "pH V",      "",    "%.4f")
    card("ph",       "pH",        "",    "%.3f")
    card("ec",       "EC",        "uS",  "%.1f")
    card("tds",      "TDS",       "ppm", "%.1f")
    card("uptime",   "Uptime",    "s",   "%.0f")

    h.append("</div>")

    # ---- форма калибровки ----
    h.append("<h2>Calibration</h2>")
    h.append("<form class='form' method='POST' action='/'>")

    h.append("<h3>EC</h3>")
    h.append("<div class='pairs'>")
    for i in range(5):
        rk = "rt%d" % i
        vk = "rv%d" % i
        rv = data["ec"].get(rk, "")
        vv = data["ec"].get(vk, "")
        h.append(
            "<div class='pair'>"
            "<label>Точка %d — R <input name='ec.%s' value='%s'></label>"
            "<span class='arrow'>→</span>"
            "<label>Точка %d — EC <input name='ec.%s' value='%s'></label>"
            "</div>"
            % (i + 1, rk, rv, i + 1, vk, vv)
        )
    h.append("</div>")
    if "air" in data["ec"]:
        h.append("<div class='row'>")
        h.append("<label>Поправка (air) "
                 "<input name='ec.air' value='%s'></label>"
                 % data["ec"]["air"])
        h.append("</div>")

    h.append("<h3>pH</h3>")
    h.append("<div class='pairs'>")
    for i in range(2):
        ak = "pt%d" % i
        vk = "pv%d" % i
        av = data["ph"].get(ak, "")
        vv = data["ph"].get(vk, "")
        h.append(
            "<div class='pair'>"
            "<label>Точка %d — ADC <input name='ph.%s' value='%s'></label>"
            "<span class='arrow'>→</span>"
            "<label>Точка %d — pH <input name='ph.%s' value='%s'></label>"
            "</div>"
            % (i + 1, ak, av, i + 1, vk, vv)
        )
    h.append("</div>")

    h.append("<button type='submit'>Save calibration</button>")
    h.append("</form>")

    # ---- настройки сети / MQTT ----
    h.append("<h2>Network / MQTT</h2>")
    h.append("<form class='form' method='POST' action='/settings'>")

    h.append("<h3>Wi-Fi</h3>")
    h.append("<div class='pairs'>")
    h.append("<div class='pair'><label>SSID <input name='wifi.ssid' value='%s'></label></div>"
             % cfg["wifi"]["ssid"])
    h.append("<div class='pair'><label>Пароль <input name='wifi.pass' value='%s'></label></div>"
             % cfg["wifi"]["pass"])
    h.append("</div>")

    h.append("<h3>MQTT</h3>")
    h.append("<div class='pairs'>")
    h.append("<div class='pair'><label>Host <input name='mqtt.host' value='%s'></label></div>"
             % cfg["mqtt"]["host"])
    h.append("<div class='pair'><label>Port <input name='mqtt.port' value='%s'></label></div>"
             % cfg["mqtt"]["port"])
    h.append("<div class='pair'><label>User <input name='mqtt.user' value='%s'></label></div>"
             % cfg["mqtt"]["user"])
    h.append("<div class='pair'><label>Password <input name='mqtt.pass' value='%s'></label></div>"
             % cfg["mqtt"]["pass"])
    h.append("<div class='pair'><label>Client ID <input name='mqtt.client_id' value='%s'></label></div>"
             % cfg["mqtt"]["client_id"])
    h.append("<div class='pair'><label>Topic prefix <input name='mqtt.topic_prefix' value='%s'></label></div>"
             % cfg["mqtt"]["topic_prefix"])
    h.append("</div>")

    h.append("<button type='submit'>Save network settings</button>")
    h.append("</form>")

    # ---- ссылки ----
    h.append("<div class='foot'>")
    h.append("<a href='/'>refresh</a>")
    h.append("<a href='/raw'>calib json</a>")
    h.append("<a href='/state'>state json</a>")
    h.append("<a href='/settings.json'>settings json</a>")
    h.append("<a href='/data.csv'>download data.csv</a>")
    h.append("<span>IP: %s</span>" % (s.get("ip") or "-"))
    h.append("</div>")

    h.append("</body></html>")
    return "".join(h)


def _parse_form(body):
    """Для чисел (calibration)."""
    data = {}
    for pair in body.split("&"):
        if "=" not in pair:
            continue
        k, _, v = pair.partition("=")
        k = _url_decode(k)
        v = _url_decode(v)
        if "." not in k:
            continue
        section, _, key = k.partition(".")
        try:
            data.setdefault(section, {})[key] = float(v)
        except ValueError:
            pass
    return data


def _parse_form_str(body):
    """Для строк (settings)."""
    data = {}
    for pair in body.split("&"):
        if "=" not in pair:
            continue
        k, _, v = pair.partition("=")
        k = _url_decode(k)
        v = _url_decode(v)
        if "." not in k:
            continue
        section, _, key = k.partition(".")
        data.setdefault(section, {})[key] = v
    return data


def _send(cl, status, ctype, payload, extra_headers=None):
    if isinstance(payload, str):
        payload = payload.encode()
    hdr = "HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: close\r\n" % (status, ctype, len(payload))
    if extra_headers:
        for k, v in extra_headers.items():
            hdr += "%s: %s\r\n" % (k, v)
    hdr += "\r\n"
    try:
        cl.send(hdr.encode())
        cl.send(payload)
    except Exception:
        pass


def _serve_data_csv(cl):
    """Отдаёт /sd/data.csv как вложение потоково (по 4 КБ), без загрузки всего файла в RAM."""
    try:
        f = open(LOG_FILE, "rb")
    except OSError as e:
        try:
            entries = os.listdir("/sd")
            msg = "data.csv not found on SD. Files on /sd: %s" % (
                ", ".join(entries) if entries else "(empty)")
        except Exception as e2:
            msg = "SD card not mounted or not accessible: %s" % e2
        print("[web]", msg)
        _send(cl, "404 Not Found", "text/plain; charset=utf-8", msg)
        return
    except Exception as e:
        print("[web] data.csv error:", e)
        _send(cl, "500 Error", "text/plain; charset=utf-8", str(e))
        return

    try:
        # узнаём размер файла
        f.seek(0, 2)          # в конец
        size = f.tell()
        f.seek(0)

        hdr = (
            "HTTP/1.1 200 OK\r\n"
            "Content-Type: text/csv; charset=utf-8\r\n"
            "Content-Length: %d\r\n"
            "Content-Disposition: attachment; filename=\"data.csv\"\r\n"
            "Cache-Control: no-store\r\n"
            "Connection: close\r\n"
            "\r\n" % size
        )
        cl.send(hdr.encode())

        sent = 0
        CHUNK = 4096
        while True:
            buf = f.read(CHUNK)
            if not buf:
                break
            cl.send(buf)
            sent += len(buf)
        print("[web] sent data.csv, %d bytes (streamed)" % sent)
    except Exception as e:
        print("[web] data.csv stream error:", e)
    finally:
        try:
            f.close()
        except Exception:
            pass


def serve(port=PORT):
    addr = socket.getaddrinfo(HOST, port)[0][-1]
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(addr)
        s.listen(2)
    except Exception as e:
        print("[web] bind error:", e)
        return
    print("[web] listening on http://%s:%d/" % (ip_addr, port))

    while True:
        cl = None
        try:
            cl, remote = s.accept()

            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = cl.recv(512)
                if not chunk:
                    break
                buf += chunk

            if b"\r\n\r\n" not in buf:
                continue

            head, _, body = buf.partition(b"\r\n\r\n")
            text = head.decode()

            first = text.partition("\r\n")[0]
            parts = first.split(" ")
            if len(parts) < 2:
                continue
            method = parts[0]
            path = parts[1]

            clen = 0
            for line in text.split("\r\n"):
                low = line.lower()
                if low.startswith("content-length:"):
                    val = line.partition(":")[2].strip()
                    try:
                        clen = int(val)
                    except ValueError:
                        clen = 0
                    break

            while len(body) < clen:
                chunk = cl.recv(512)
                if not chunk:
                    break
                body += chunk
            body = body[:clen]

            if method == "POST":
                # --- settings ---
                if path == "/settings":
                    try:
                        newdata = _parse_form_str(body.decode())
                        cur = load_settings()
                        for section in ("wifi", "mqtt"):
                            if section in newdata:
                                cur[section].update(newdata[section])
                        try:
                            cur["mqtt"]["port"] = int(cur["mqtt"]["port"])
                        except (ValueError, TypeError):
                            pass
                        saved = save_settings(cur)
                        _send(cl, "200 OK", "text/html; charset=utf-8",
                              _html(load_calib(), STATE, saved))
                        print("[web] settings saved")
                    except Exception as e:
                        print("[web] settings save error:", e)
                        _send(cl, "500 Error", "text/plain", str(e))
                    continue

                # --- calibration ---
                try:
                    newdata = _parse_form(body.decode())
                    cur = load_calib()
                    for section in ("ec", "ph"):
                        if section in newdata:
                            cur[section].update(newdata[section])
                    saved = save_calib(cur)
                    _send(cl, "200 OK", "text/html; charset=utf-8",
                          _html(saved, STATE, load_settings()))
                    print("[web] saved")
                except Exception as e:
                    print("[web] save error:", e)
                    _send(cl, "500 Error", "text/plain", str(e))
                continue

            # --- GET ---
            if path == "/raw":
                _send(cl, "200 OK", "application/json", json.dumps(load_calib()))
            elif path == "/state":
                _send(cl, "200 OK", "application/json", json.dumps(STATE))
            elif path == "/settings.json":
                _send(cl, "200 OK", "application/json", json.dumps(load_settings()))
            elif path == "/data.csv":
                _serve_data_csv(cl)
            else:
                _send(cl, "200 OK", "text/html; charset=utf-8",
                      _html(load_calib(), STATE, load_settings()))

        except Exception as e:
            print("[web] req error:", e)
        finally:
            if cl:
                try:
                    cl.close()
                except Exception:
                    pass


def start_in_thread(port=PORT):
    import _thread
    def _run():
        try:
            serve(port)
        except Exception as e:
            print("[web] thread crashed:", e)
    try:
        _thread.start_new_thread(_run, ())
        print("[web] started in background thread, port %d" % port)
        return True
    except Exception as e:
        print("[web] thread start error:", e)
        return False