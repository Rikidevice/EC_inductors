# settings.py
import json
import os

SETTINGS_FILE = "settings.json"

DEFAULTS = {
    "wifi": {
        "ssid": "admin",
        "pass": "12345678",
    },
    "mqtt": {
        "host": "0.0.0.0",
        "port": 1883,
        "user": "user",
        "pass": "12345678",
        "client_id": "esp32s3_ec",
        "topic_prefix": "ec/data",
    },
}


def _defaults_copy():
    return json.loads(json.dumps(DEFAULTS))


def _ensure_complete(data):
    if not isinstance(data, dict):
        return _defaults_copy()
    out = _defaults_copy()
    for section in ("wifi", "mqtt"):
        if section in data and isinstance(data[section], dict):
            for k, v in data[section].items():
                if k in out[section]:
                    out[section][k] = v
    try:
        out["mqtt"]["port"] = int(out["mqtt"]["port"])
    except (TypeError, ValueError):
        out["mqtt"]["port"] = DEFAULTS["mqtt"]["port"]
    return out


def save_settings(data):
    data = _ensure_complete(data)
    tmp = SETTINGS_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f)
        f.flush()
    try:
        os.remove(SETTINGS_FILE)
    except OSError:
        pass
    os.rename(tmp, SETTINGS_FILE)
    return data


def load_settings():
    if SETTINGS_FILE not in os.listdir():
        print("[settings] not found -> creating defaults")
        return save_settings(_defaults_copy())
    try:
        with open(SETTINGS_FILE) as f:
            raw = json.load(f)
        data = _ensure_complete(raw)
        if data != raw:
            save_settings(data)
        print("[settings] loaded")
        return data
    except Exception as e:
        print("[settings] read error (%s) -> defaults" % e)
        return save_settings(_defaults_copy())