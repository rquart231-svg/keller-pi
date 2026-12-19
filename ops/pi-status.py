#!/usr/bin/env python3
"""Zustand des Keller-Pi fuer den Dashboard-Reiter "Pi".

Laeuft als Teil des Watchdogs (jede Minute, root, auf dem Host) und schreibt EINE kleine Datei
in den Arbeitsspeicher (/run ist tmpfs): nichts landet auf der SSD, nichts in der Datenbank.
Nach einem Neustart beginnt die Tagesstatistik von vorn, das ist so gewollt.

Jede Minute (billig, nur /proc, /sys, vcgencmd): Temperatur, CPU, RAM, Swap, Platten, Drosselung,
Netzteilspannung, Luefter. Alle 5 Minuten: Container (Zustand, Neustarts, RAM/CPU),
Fehler aus dem Systemprotokoll (24 h) und Eingriffe der Selbstheilung (7 Tage).
Aus den Minutenwerten: Min/Max/Mittel fuer heute und gestern, Stundenmittel der letzten 24 h.
"""
import glob
import json
import os
import shutil
import subprocess
import time

OUT_DIR = os.environ.get("PISTATUS_DIR", "/run/keller-pi")
OUT = os.path.join(OUT_DIR, "status.json")
DISKS = {"ssd": "/", "medien": "/mnt/medien"}
STAT_KEYS = ("temp", "cpu", "mem", "load")   # Kennzahlen mit Tagesstatistik


def sh(*cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.stdout.strip() if p.returncode == 0 else ""
    except Exception:
        return ""


def read(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return ""


def cpu_times():
    v = [int(x) for x in read("/proc/stat").splitlines()[0].split()[1:]]
    idle = v[3] + v[4]                       # idle + iowait
    return sum(v[:8]), idle                  # ohne guest (steckt schon in user)


def meminfo():
    m = {}
    for line in read("/proc/meminfo").splitlines():
        k, v = line.split(":", 1)
        m[k] = int(v.split()[0]) * 1024
    return m


def throttled():
    """vcgencmd get_throttled -> Klartext jetzt / seit dem Start."""
    out = sh("vcgencmd", "get_throttled")
    if "=" not in out:
        return None
    v = int(out.split("=")[1], 16)
    names = {0: "Unterspannung", 1: "Takt begrenzt", 2: "gedrosselt", 3: "Temperaturgrenze"}
    return {"raw": hex(v),
            "now": [n for b, n in names.items() if v & (1 << b)],
            "since_boot": [n for b, n in names.items() if v & (1 << (b + 16))]}


def fan():
    for f in glob.glob("/sys/devices/platform/cooling_fan/hwmon/*/fan1_input"):
        try:
            return int(read(f))
        except ValueError:
            pass
    return None   # kein Luefter angeschlossen


def ext5v():
    out = sh("vcgencmd", "pmic_read_adc", "EXT5V_V")   # Pi 5: Spannung am USB-C-Eingang
    try:
        return round(float(out.split("=")[1].rstrip("V")), 2)
    except Exception:
        return None


def disks():
    r = {}
    for k, p in DISKS.items():
        if k != "ssd" and not os.path.ismount(p):
            continue
        try:
            du = shutil.disk_usage(p)
            r[k] = {"pct": round(du.used * 100 / du.total, 1), "free_gb": round(du.free / 1e9, 1),
                    "total_gb": round(du.total / 1e9)}
        except OSError:
            pass
    return r


def containers():
    ids = sh("docker", "ps", "-aq").split()
    if not ids:
        return []
    fmt = ("{{.Name}}|{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}"
           "|{{.RestartCount}}|{{.State.StartedAt}}")
    res = {}
    for line in sh("docker", "inspect", "-f", fmt, *ids).splitlines():
        n, st, hl, rc, started = (line.split("|") + [""] * 5)[:5]
        res[n.lstrip("/")] = {"name": n.lstrip("/"), "state": st, "health": hl or None,
                              "restarts": int(rc or 0), "started": started[:19] + "Z" if started else None}
    for line in sh("docker", "stats", "--no-stream", "--format",
                   "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}", timeout=30).splitlines():
        n, cpu, mem = (line.split("|") + ["", ""])[:3]
        if n in res:
            try:
                res[n]["cpu"] = float(cpu.rstrip("%"))
            except ValueError:
                pass
            res[n]["mem"] = mem.split("/")[0].strip()
    return sorted(res.values(), key=lambda c: c["name"])


def _msg(e):
    m = e.get("MESSAGE", "")
    if isinstance(m, list):                       # Binaertext kommt als Byte-Liste
        m = bytes(m).decode("utf-8", "replace")
    return " ".join(str(m).split())[:220]


def journal_errors():
    """Fehler (Prioritaet 0-3) der letzten 24 h, nach Quelle zusammengefasst."""
    out = sh("journalctl", "-p", "0..3", "--since", "-24h", "-o", "json", "-n", "500", "--no-pager", timeout=30)
    groups = {}
    for line in out.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        src = e.get("SYSLOG_IDENTIFIER") or e.get("_SYSTEMD_UNIT") or e.get("_COMM") or "?"
        g = groups.setdefault(src, {"source": src, "count": 0})
        g["count"] += 1
        g["last"] = int(int(e.get("__REALTIME_TIMESTAMP", 0)) / 1e6)
        g["msg"] = _msg(e)
    return sorted(groups.values(), key=lambda g: -g["last"])[:15]


def watchdog_actions():
    """Was die Selbstheilung in den letzten 7 Tagen getan hat (nur Eingriffe, keine Routine)."""
    out = sh("journalctl", "-u", "keller-watchdog", "--since", "-7d", "-o", "json", "-n", "3000",
             "--no-pager", timeout=30)
    keys = ("->", "Push gesendet", "fehlgeschlagen", "Neustart")
    acts = []
    for line in out.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        m = _msg(e)
        if any(k in m for k in keys) and "warte noch" not in m:
            acts.append({"ts": int(int(e.get("__REALTIME_TIMESTAMP", 0)) / 1e6), "msg": m})
    return acts[-12:][::-1]


def update_stats(st, now, cur):
    """Min/Max/Mittel je Tag (heute + gestern) und Stundenmittel der letzten 24 h."""
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    days = st.setdefault("days", {})
    d = days.setdefault(day, {})
    for k in STAT_KEYS:
        v = cur.get(k)
        if v is None:
            continue
        s = d.setdefault(k, {"min": v, "min_ts": now, "max": v, "max_ts": now, "sum": 0.0, "n": 0})
        if v < s["min"]:
            s["min"], s["min_ts"] = v, now
        if v > s["max"]:
            s["max"], s["max_ts"] = v, now
        s["sum"] += v
        s["n"] += 1
    for old in sorted(days)[:-2]:
        del days[old]
    hour = int(now // 3600) * 3600
    hours = st.setdefault("hours", [])
    if not hours or hours[-1]["t"] != hour:
        hours.append({"t": hour})
    h = hours[-1]
    for k in STAT_KEYS:                       # je Kennzahl [Summe, Anzahl], fehlende Werte zaehlen nicht
        if cur.get(k) is not None:
            sn = h.setdefault(k, [0.0, 0])
            sn[0] += cur[k]
            sn[1] += 1
    st["hours"] = [x for x in hours if x["t"] > now - 24 * 3600]


def collect(now=None):
    now = now or time.time()
    try:
        with open(OUT) as f:
            st = json.load(f)
    except Exception:
        st = {}
    total, idle = cpu_times()
    prev = st.get("_cpu")
    cpu = None
    if prev and total > prev[0]:
        cpu = round(100 * (1 - (idle - prev[1]) / (total - prev[0])), 1)
    st["_cpu"] = [total, idle]

    m = meminfo()
    temp = read("/sys/class/thermal/thermal_zone0/temp")
    freq = read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq")
    model = read("/proc/device-tree/model").rstrip("\x00")
    cur = {
        "temp": round(int(temp) / 1000, 1) if temp else None,
        "cpu": cpu,
        "load": float(read("/proc/loadavg").split()[0]),
        "mem": round(100 * (1 - m.get("MemAvailable", 0) / m["MemTotal"]), 1),
    }
    st["now"] = {
        **cur,
        "ts": int(now),
        "model": model,
        "cores": os.cpu_count(),
        "freq_mhz": int(freq) // 1000 if freq else None,
        "mem_total_gb": round(m["MemTotal"] / 2**30, 1),
        "mem_avail_gb": round(m.get("MemAvailable", 0) / 2**30, 2),
        "swap_used_mb": round((m.get("SwapTotal", 0) - m.get("SwapFree", 0)) / 2**20),
        "uptime_s": int(float(read("/proc/uptime").split()[0])),
        "throttled": throttled(),
        "volt": ext5v(),
        "fan_rpm": fan(),
        "disks": disks(),
        "reboot_required": os.path.exists("/run/reboot-required"),
        "kernel": os.uname().release,
    }
    update_stats(st, now, cur)
    if now - st.get("_slow", 0) >= 290:          # Teures nur alle 5 min
        st["containers"] = containers()
        st["errors"] = journal_errors()
        st["watchdog"] = watchdog_actions()
        st["_slow"] = now
    os.makedirs(OUT_DIR, exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, OUT)
    return st


if __name__ == "__main__":
    print(json.dumps(collect()["now"], indent=1))
