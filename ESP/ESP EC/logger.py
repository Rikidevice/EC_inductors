# logger.py
import os
import time

LOG_DIR = "/sd"
LOG_FILE = LOG_DIR + "/data.csv"
META_FILE = LOG_DIR + "/data.meta"
HEADER = "ts;uptime_s;temp_ds;temp_dht;hum_dht;ph_adc;ph_v;ph;res;ec;tds;freq;ip\n"
MAX_ROWS = 10000

_log_ok = False
_last_flush = 0
_row_count = 0


def _load_meta():
    try:
        with open(META_FILE) as f:
            return int(f.read().strip())
    except Exception:
        return -1


def _save_meta():
    try:
        with open(META_FILE, "w") as f:
            f.write(str(_row_count))
            f.flush()
    except Exception as e:
        print("[log] meta save error:", e)


def _count_rows():
    try:
        n = 0
        with open(LOG_FILE) as f:
            first = True
            for line in f:
                if first:
                    first = False
                    continue
                if line.strip():
                    n += 1
        return n
    except Exception as e:
        print("[log] count error:", e)
        return 0


def _rotate():
    global _row_count
    try:
        with open(LOG_FILE) as f:
            lines = f.readlines()
    except Exception as e:
        print("[log] rotate read error:", e)
        return
    if not lines:
        return
    header = lines[0]
    data = [ln for ln in lines[1:] if ln.strip()]
    keep = data[-(MAX_ROWS - 1):] if len(data) >= MAX_ROWS else data
    tmp = LOG_FILE + ".tmp"
    try:
        with open(tmp, "w") as f:
            f.write(header)
            for ln in keep:
                f.write(ln)
            f.flush()
        try:
            os.remove(LOG_FILE)
        except OSError:
            pass
        os.rename(tmp, LOG_FILE)
        _row_count = len(keep)
        _save_meta()
        print("[log] rotated, rows now:", _row_count)
    except Exception as e:
        print("[log] rotate write error:", e)


def _init():
    global _log_ok, _last_flush, _row_count
    try:
        os.listdir(LOG_DIR)
    except Exception as e:
        print("[log] SD not mounted:", e)
        _log_ok = False
        return

    try:
        exists = LOG_FILE in os.listdir(LOG_DIR)
    except Exception:
        exists = False

    if not exists:
        try:
            with open(LOG_FILE, "w") as f:
                f.write(HEADER)
                f.flush()
            _row_count = 0
            _save_meta()
            print("[log] created:", LOG_FILE)
        except Exception as e:
            print("[log] create error:", e)
            _log_ok = False
            return
    else:
        try:
            with open(LOG_FILE, "r") as f:
                first = f.readline()
            if not first.startswith("ts;"):
                with open(LOG_FILE, "w") as f:
                    f.write(HEADER)
                    f.flush()
                _row_count = 0
                _save_meta()
                print("[log] repaired (bad header):", LOG_FILE)
            else:
                _row_count = _load_meta()
                if _row_count < 0:
                    _row_count = _count_rows()
                    _save_meta()
                print("[log] opened existing, rows:", _row_count)
        except Exception as e:
            print("[log] open error:", e)
            _log_ok = False
            return

    _log_ok = True
    _last_flush = time.ticks_ms()
    print("[log] ready:", LOG_FILE, "max_rows:", MAX_ROWS)


def _fmt(v, nd=3):
    if v is None:
        return ""
    try:
        return ("%." + str(nd) + "f") % float(v)
    except Exception:
        return ""


def log_row(uptime_s, temp_ds, temp_dht, hum_dht,
            ph_adc, ph_v, ph, res, ec, tds, freq, ip,
            ts=None):
    global _last_flush, _row_count
    if not _log_ok:
        return
    if ts is None:
        try:
            ts = time.time()
        except Exception:
            ts = 0
    if _row_count >= MAX_ROWS:
        _rotate()
    row = ";".join([
        _fmt(ts, 0),
        _fmt(uptime_s, 1),
        _fmt(temp_ds, 2),
        _fmt(temp_dht, 2),
        _fmt(hum_dht, 2),
        _fmt(ph_adc, 0),
        _fmt(ph_v, 4),
        _fmt(ph, 4),
        _fmt(res, 0),
        _fmt(ec, 3),
        _fmt(tds, 3),
        _fmt(freq, 0),
        ip if ip else "",
    ]) + "\n"
    try:
        with open(LOG_FILE, "a") as f:
            f.write(row)
            now = time.ticks_ms()
            if time.ticks_diff(now, _last_flush) > 30000:
                f.flush()
                _last_flush = now
        _row_count += 1
        _save_meta()
    except Exception as e:
        print("[log] write error:", e)


def init():
    _init()