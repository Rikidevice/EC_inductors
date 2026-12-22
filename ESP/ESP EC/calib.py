# calib.py
import json
import os

CALIB_FILE = "calib.json"

DEFAULTS = {
    "ec": {
        "rt0": 876500, "rt1": 687785, "rt2": 668309, "rt3": 657363, "rt4": 651277,
        "rv0": 70,     "rv1": 838,    "rv2": 2422,   "rv3": 5060,   "rv4": 6906,
        "air": 44
    },
    "ph": {
        "pt0": 654746, "pt1": 2844913,
        "pv0": 3.85,   "pv1": 9.7
    }
}


def _defaults_copy():
    return json.loads(json.dumps(DEFAULTS))


def _ensure_complete(data):
    if not isinstance(data, dict):
        return _defaults_copy()
    out = _defaults_copy()
    for section in ("ec", "ph"):
        if section in data and isinstance(data[section], dict):
            for k, v in data[section].items():
                if k in out[section]:
                    try:
                        out[section][k] = float(v)
                    except (TypeError, ValueError):
                        pass
    return out


def save_calib(data):
    data = _ensure_complete(data)
    tmp = CALIB_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
        f.flush()
    try:
        os.remove(CALIB_FILE)
    except OSError:
        pass
    os.rename(tmp, CALIB_FILE)
    return data


def load_calib():
    if CALIB_FILE not in os.listdir():
        print("[calib] %s not found -> creating with defaults" % CALIB_FILE)
        return save_calib(_defaults_copy())
    try:
        with open(CALIB_FILE) as f:
            raw = json.load(f)
        data = _ensure_complete(raw)
        if data != raw:
            save_calib(data)
        return data
    except Exception as e:
        print("[calib] read error (%s) -> recreating with defaults" % e)
        return save_calib(_defaults_copy())