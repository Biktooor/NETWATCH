#!/usr/bin/env python3
"""
WiFi Logger Web App
En enda Flask-app som:
  - Serverar dashboarden på /
  - Erbjuder API på /api/*
  - Kör speedtest-loggern i en bakgrundstråd
Funkar på Mac/Win/Linux/Raspberry Pi.
"""

import sqlite3
import subprocess
import time
import json
import sys
import platform
import threading
from datetime import datetime
from pathlib import Path
from flask import Flask, jsonify, render_template, request

# Valfritt: GPIO för Pi-LEDs
try:
    import RPi.GPIO as GPIO
    HAS_GPIO = True
except (ImportError, RuntimeError):
    HAS_GPIO = False

# ─── Konfig ────────────────────────────────────────────────────────────────
DB_PATH = Path(__file__).parent / "wifi_data.db"
DEFAULT_INTERVAL = 900  # sekunder mellan automatiska tester
LED_GREEN, LED_YELLOW, LED_RED = 17, 27, 22
THRESHOLD_GOOD, THRESHOLD_OK = 50, 10

app = Flask(__name__)

# Global state för bakgrundsloggning
state = {
    "running": False,
    "interval": DEFAULT_INTERVAL,
    "last_run": None,
    "next_run": None,
    "thread": None,
    "stop_flag": threading.Event(),
    "currently_testing": False,
}
state_lock = threading.Lock()


# ─── Databas ───────────────────────────────────────────────────────────────
def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS measurements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            download_mbps REAL,
            upload_mbps REAL,
            ping_ms REAL,
            signal_dbm INTEGER,
            ssid TEXT,
            server_name TEXT,
            error TEXT
        )
    """)
    conn.commit()
    conn.close()


def db_query(sql, params=(), one=False):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return ([dict(r) for r in rows][0] if rows else None) if one else [dict(r) for r in rows]


# ─── WiFi-info ─────────────────────────────────────────────────────────────
def get_wifi_info():
    """Returnera (ssid, signal_dbm) för aktuellt OS."""
    system = platform.system()
    ssid, signal = None, None
    try:
        if system == "Linux":
            result = subprocess.run(["iwconfig"], capture_output=True, text=True, timeout=5)
            for line in result.stdout.split("\n"):
                if "ESSID:" in line:
                    parts = line.split('ESSID:"')
                    if len(parts) > 1:
                        ssid = parts[1].split('"')[0]
                if "Signal level=" in line:
                    sig = line.split("Signal level=")[1].split(" ")[0].replace("dBm", "")
                    try:
                        signal = int(sig)
                    except ValueError:
                        pass
        elif system == "Darwin":
            airport = "/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport"
            result = subprocess.run([airport, "-I"], capture_output=True, text=True, timeout=5)
            for line in result.stdout.split("\n"):
                line = line.strip()
                if line.startswith("SSID:"):
                    ssid = line.split(":", 1)[1].strip()
                elif line.startswith("agrCtlRSSI:"):
                    try:
                        signal = int(line.split(":", 1)[1].strip())
                    except ValueError:
                        pass
        elif system == "Windows":
            result = subprocess.run(["netsh", "wlan", "show", "interfaces"],
                                    capture_output=True, text=True, timeout=5)
            for line in result.stdout.split("\n"):
                line = line.strip()
                if line.startswith("SSID") and not line.startswith("BSSID"):
                    ssid = line.split(":", 1)[1].strip()
                if line.startswith("Signal"):
                    pct = line.split(":", 1)[1].strip().replace("%", "")
                    try:
                        signal = (int(pct) / 2) - 100
                    except ValueError:
                        pass
    except Exception as e:
        print(f"WiFi-info fel: {e}", file=sys.stderr)
    return ssid, signal


# ─── Speedtest ─────────────────────────────────────────────────────────────
def run_speedtest():
    try:
        result = subprocess.run(["speedtest-cli", "--json"],
                                capture_output=True, text=True, timeout=120)
        if result.returncode != 0:
            return None, result.stderr.strip() or "speedtest fel"
        data = json.loads(result.stdout)
        return {
            "download_mbps": data["download"] / 1_000_000,
            "upload_mbps": data["upload"] / 1_000_000,
            "ping_ms": data["ping"],
            "server_name": f"{data['server']['name']} ({data['server']['country']})"
        }, None
    except FileNotFoundError:
        return None, "speedtest-cli saknas. Kör: pip install speedtest-cli"
    except subprocess.TimeoutExpired:
        return None, "Speedtest timeout (>120s)"
    except Exception as e:
        return None, str(e)


# ─── LED ───────────────────────────────────────────────────────────────────
def setup_leds():
    if not HAS_GPIO:
        return False
    try:
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)
        for pin in (LED_GREEN, LED_YELLOW, LED_RED):
            GPIO.setup(pin, GPIO.OUT)
            GPIO.output(pin, GPIO.LOW)
        return True
    except Exception as e:
        print(f"GPIO-fel: {e}", file=sys.stderr)
        return False


def set_led(download_mbps, error=False):
    if not HAS_GPIO:
        return
    try:
        for pin in (LED_GREEN, LED_YELLOW, LED_RED):
            GPIO.output(pin, GPIO.LOW)
        if error or download_mbps is None:
            GPIO.output(LED_RED, GPIO.HIGH)
        elif download_mbps >= THRESHOLD_GOOD:
            GPIO.output(LED_GREEN, GPIO.HIGH)
        elif download_mbps >= THRESHOLD_OK:
            GPIO.output(LED_YELLOW, GPIO.HIGH)
        else:
            GPIO.output(LED_RED, GPIO.HIGH)
    except Exception:
        pass


# ─── Mätning ───────────────────────────────────────────────────────────────
def perform_measurement():
    """Kör en mätning och spara i DB. Returnerar (dict, error_str)."""
    with state_lock:
        state["currently_testing"] = True
    try:
        ts = datetime.now().isoformat()
        ssid, signal = get_wifi_info()
        speed, error = run_speedtest()

        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        if speed:
            c.execute("""INSERT INTO measurements
                (timestamp, download_mbps, upload_mbps, ping_ms, signal_dbm, ssid, server_name, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (ts, speed["download_mbps"], speed["upload_mbps"], speed["ping_ms"],
                 signal, ssid, speed["server_name"], None))
            set_led(speed["download_mbps"])
            result = {
                "timestamp": ts,
                "download_mbps": speed["download_mbps"],
                "upload_mbps": speed["upload_mbps"],
                "ping_ms": speed["ping_ms"],
                "signal_dbm": signal,
                "ssid": ssid,
                "server_name": speed["server_name"],
                "error": None,
            }
        else:
            c.execute("""INSERT INTO measurements
                (timestamp, signal_dbm, ssid, error) VALUES (?, ?, ?, ?)""",
                (ts, signal, ssid, error))
            set_led(None, error=True)
            result = {"timestamp": ts, "ssid": ssid, "signal_dbm": signal, "error": error}
        conn.commit()
        conn.close()

        with state_lock:
            state["last_run"] = ts
        return result, error
    finally:
        with state_lock:
            state["currently_testing"] = False


# ─── Bakgrundsloop ─────────────────────────────────────────────────────────
def background_loop():
    while not state["stop_flag"].is_set():
        try:
            perform_measurement()
        except Exception as e:
            print(f"Loop-fel: {e}", file=sys.stderr)
        with state_lock:
            state["next_run"] = (datetime.now().timestamp() + state["interval"])
        # Vänta i små steg så stop reagerar snabbt
        for _ in range(state["interval"]):
            if state["stop_flag"].is_set():
                return
            time.sleep(1)


def start_background():
    with state_lock:
        if state["running"]:
            return False
        state["stop_flag"].clear()
        t = threading.Thread(target=background_loop, daemon=True)
        state["thread"] = t
        state["running"] = True
        t.start()
        return True


def stop_background():
    with state_lock:
        if not state["running"]:
            return False
        state["stop_flag"].set()
        state["running"] = False
        return True


# ─── API ───────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/measurements")
def api_measurements():
    limit = request.args.get("limit", type=int)
    hours = request.args.get("hours", type=int)
    sql = "SELECT * FROM measurements"
    params = []
    if hours:
        sql += " WHERE datetime(timestamp) >= datetime('now', ?)"
        params.append(f"-{hours} hours")
    sql += " ORDER BY timestamp DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    return jsonify(db_query(sql, params))


@app.route("/api/stats")
def api_stats():
    """Aggregerad statistik för dashboardkort."""
    rows = db_query("""SELECT download_mbps, upload_mbps, ping_ms, signal_dbm, error
                       FROM measurements""")
    total = len(rows)
    ok = [r for r in rows if r["error"] is None and r["download_mbps"] is not None]
    errors = total - len(ok)

    stats = {
        "total_measurements": total,
        "error_count": errors,
        "error_rate": (errors / total * 100) if total else 0,
        "avg_download": sum(r["download_mbps"] for r in ok) / len(ok) if ok else None,
        "avg_upload": sum(r["upload_mbps"] for r in ok) / len(ok) if ok else None,
        "avg_ping": sum(r["ping_ms"] for r in ok) / len(ok) if ok else None,
        "min_download": min((r["download_mbps"] for r in ok), default=None),
        "max_download": max((r["download_mbps"] for r in ok), default=None),
        "latest": rows[0] if rows else None,
    }
    return jsonify(stats)


@app.route("/api/heatmap")
def api_heatmap():
    """Returnera medel-download per (veckodag, timme)."""
    rows = db_query("""SELECT timestamp, download_mbps FROM measurements
                       WHERE download_mbps IS NOT NULL""")
    buckets = {}  # (dow, hour) -> [values]
    for r in rows:
        dt = datetime.fromisoformat(r["timestamp"])
        key = (dt.weekday(), dt.hour)
        buckets.setdefault(key, []).append(r["download_mbps"])
    data = [{"dow": k[0], "hour": k[1], "avg": sum(v) / len(v), "count": len(v)}
            for k, v in buckets.items()]
    return jsonify(data)


@app.route("/api/test", methods=["POST"])
def api_test():
    """Kör en manuell mätning nu."""
    with state_lock:
        if state["currently_testing"]:
            return jsonify({"error": "Mätning pågår redan"}), 409
    result, error = perform_measurement()
    return jsonify(result), (500 if error else 200)


@app.route("/api/control/start", methods=["POST"])
def api_start():
    interval = request.json.get("interval", DEFAULT_INTERVAL) if request.is_json else DEFAULT_INTERVAL
    with state_lock:
        state["interval"] = max(60, int(interval))  # min 1 min
    started = start_background()
    return jsonify({"running": True, "interval": state["interval"], "started": started})


@app.route("/api/control/stop", methods=["POST"])
def api_stop():
    stopped = stop_background()
    return jsonify({"running": False, "stopped": stopped})


@app.route("/api/control/status")
def api_status():
    with state_lock:
        return jsonify({
            "running": state["running"],
            "interval": state["interval"],
            "last_run": state["last_run"],
            "currently_testing": state["currently_testing"],
            "platform": platform.system(),
            "has_gpio": HAS_GPIO,
        })


@app.route("/api/clear", methods=["POST"])
def api_clear():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("DELETE FROM measurements")
    conn.commit()
    conn.close()
    return jsonify({"cleared": True})


# ─── Start ─────────────────────────────────────────────────────────────────
def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--autostart", action="store_true",
                        help="Starta bakgrundsloggning direkt")
    parser.add_argument("--interval", type=int, default=DEFAULT_INTERVAL)
    args = parser.parse_args()

    init_db()
    if HAS_GPIO:
        if setup_leds():
            print("✓ GPIO/LEDs aktiverade")
    state["interval"] = args.interval

    if args.autostart:
        start_background()
        print(f"✓ Bakgrundsloggning igång ({args.interval}s intervall)")

    print(f"\n  WiFi Logger Web → http://{args.host}:{args.port}\n")
    try:
        app.run(host=args.host, port=args.port, debug=False, threaded=True)
    finally:
        stop_background()
        if HAS_GPIO:
            try:
                GPIO.cleanup()
            except Exception:
                pass


if __name__ == "__main__":
    main()
