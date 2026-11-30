"""Slow Leaf - plant state engine (growth, wilting, breaks)."""
import copy
import datetime
import json
import math
import os
import random
import re
import threading
import time

STRESS_UP = 1.0 / 600              # wilted look builds over ~10 min of idling
STRESS_DOWN = 1.0 / 120            # and recovers in ~2 min
MIN_GROWTH = 0.02                  # a plant never disappears completely
SPECIES = ("monstera", "staghorn", "caladium", "bluestar", "jadevine", "welwitschia")
RARE_CHANCE = 0.10                 # rolled once, when a pot reaches 100 %
BONUS_SECONDS = 30 * 60            # "golden chance": 30 more active minutes -> guaranteed rare
VARIANTS = {"monstera": ("aurea", "albo"), "staghorn": ("spore", "silver"),
            "caladium": ("muffet", "strawberry"), "bluestar": ("mandaianum", "goldsori"),
            "jadevine": ("flame", "lilac"), "welwitschia": ("bluecone", "trileaf")}
PHASES = ("growing", "complete", "bonus")
FACTORS = ("keyboard", "mouse", "fullscreen", "media")

DEFAULT_SETTINGS = {
    "species": "monstera",
    "factors": {"keyboard": False, "mouse": True, "fullscreen": True, "media": False},
    "grace_min": 2,
    "break_min": 15,
    "sound": True,
    "grow_hours": 4.0,             # hours of activity to grow a full plant (any positive value)
}

GROW_HOURS_MIN = 0.01              # guards against a zero/negative rate; the UI allows anything positive
GROW_HOURS_MAX = 10000.0


def clean_grow_hours(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
        return min(GROW_HOURS_MAX, max(GROW_HOURS_MIN, float(v)))
    return None


def fresh_pot():
    return {"growth": MIN_GROWTH, "stress": 0.0, "seed": random.randint(1, 2 ** 31 - 2),
            "phase": "growing", "rare": False, "variant": None, "bonus": 0.0,
            "active": 0.0, "started": time.time()}


def clean_pot(sp, p):
    """Merge a saved pot over defaults and validate every field."""
    out = fresh_pot()
    if not isinstance(p, dict):
        return out
    num = lambda k, lo, hi: min(hi, max(lo, float(p[k]))) if isinstance(p.get(k), (int, float)) else None
    for k, lo, hi in (("growth", MIN_GROWTH, 1.0), ("stress", 0.0, 1.0), ("bonus", 0.0, BONUS_SECONDS),
                      ("active", 0.0, 1e9), ("started", 0.0, 1e11)):
        v = num(k, lo, hi)
        if v is not None:
            out[k] = v
    if isinstance(p.get("seed"), int) and p["seed"] > 0:
        out["seed"] = p["seed"]
    if p.get("phase") in PHASES:
        out["phase"] = p["phase"]
    out["rare"] = bool(p.get("rare"))
    if p.get("variant") in VARIANTS[sp]:
        out["variant"] = p["variant"]
    if (out["rare"] or out["phase"] == "bonus") and not out["variant"]:
        out["variant"] = random.choice(VARIANTS[sp])
    if out["phase"] != "growing":
        out["growth"] = 1.0
    return out


def clean_item(c):
    try:
        sp = c["species"] if c.get("species") in SPECIES else None
        if not sp:
            return None
        v = c.get("variant") if c.get("variant") in VARIANTS[sp] else None
        return {"id": int(c["id"]), "species": sp, "seed": int(c["seed"]), "rare": bool(c.get("rare")) and bool(v),
                "variant": v if c.get("rare") else None, "finishedAt": float(c.get("finishedAt", 0)),
                "hours": round(float(c.get("hours", 0)), 2)}
    except (KeyError, TypeError, ValueError):
        return None


FOCUS_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _is_valid_seconds(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v) and v >= 0)


def clean_focus(raw):
    """Keep only valid {YYYY-MM-DD: seconds} entries from a raw saved value."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not FOCUS_DATE_RE.match(key):
            continue
        try:
            datetime.date.fromisoformat(key)
        except ValueError:
            continue
        if _is_valid_seconds(value):
            out[key] = float(value)
    return out


def format_focus(seconds):
    """Format seconds as 'H h M min', rounding down to whole minutes."""
    if not _is_valid_seconds(seconds):
        seconds = 0.0
    minutes = math.floor(seconds / 60)
    hours, rem = divmod(minutes, 60)
    return f"{hours} h {rem} min"


def data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~/.config")
    path = os.path.join(base, "SlowLeaf")
    os.makedirs(path, exist_ok=True)
    return path


class Engine:
    def __init__(self, detector, speed=1.0, path=None):
        self.det = detector
        self.speed = float(speed)
        self.path = path or os.path.join(data_dir(), "state.json")
        self.lock = threading.RLock()
        self.settings = copy.deepcopy(DEFAULT_SETTINGS)
        self.plants = {s: fresh_pot() for s in SPECIES}
        self.collection = []
        self.display = None              # collection id shown in the desktop window, or None
        self.next_id = 1                 # numbers are never reused, even after deleting
        self.pots_done = 0
        self.focus = {}                  # local date (YYYY-MM-DD) -> real Growing_Mode seconds
        self.brk = None
        self.reminder = False
        self.anchor = time.time()
        self.mode = "growing"
        self.idle = 0.0
        self.view = "main"
        self.shell = "browser"
        self.on_reminder = None
        self._stop = threading.Event()
        self._last_save = 0.0
        self.load()

    # ---------- persistence ----------
    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except OSError:
            return
        except ValueError:
            # Unreadable file: move it aside so no later save can overwrite the original data.
            stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
            try:
                os.replace(self.path, f"{self.path}.bad-{stamp}")
            except OSError:
                pass
            return
        self.focus = clean_focus(data.get("focus"))
        s = data.get("settings", {})
        if s.get("species") in SPECIES:
            self.settings["species"] = s["species"]
        for k in FACTORS:
            if isinstance(s.get("factors", {}).get(k), bool):
                self.settings["factors"][k] = s["factors"][k]
        for k in ("grace_min", "break_min"):
            if isinstance(s.get(k), (int, float)):
                self.settings[k] = int(s[k])
        if isinstance(s.get("sound"), bool):
            self.settings["sound"] = s["sound"]
        gh = clean_grow_hours(s.get("grow_hours"))
        if gh is not None:
            self.settings["grow_hours"] = gh
        for sp in SPECIES:
            self.plants[sp] = clean_pot(sp, data.get("plants", {}).get(sp))
        coll = data.get("collection")
        if isinstance(coll, list):
            self.collection = [c for c in (clean_item(x) for x in coll) if c]
        ids = {c["id"] for c in self.collection}
        self.display = data.get("display") if data.get("display") in ids else None
        self.pots_done = max(int(data.get("pots_done", 0) or 0), len(self.collection))
        top = max([c["id"] for c in self.collection] + [0]) + 1
        self.next_id = max(top, int(data.get("next_id", 1) or 1))

    def save(self):
        with self.lock:
            data = {"settings": self.settings, "plants": self.plants, "pots_done": self.pots_done,
                    "collection": self.collection, "display": self.display, "next_id": self.next_id,
                    "focus": dict(self.focus)}
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=1)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _rates(self):
        """Growth per second while working (1.5x) and during breaks / while wilting (1x)."""
        g = 1.0 / (self.settings["grow_hours"] * 3600.0)
        return g, g / 1.5

    def _add_focus(self, seconds, now):
        """Add real Focus_Time to the local date that `now` falls on (the end of the step)."""
        if not _is_valid_seconds(seconds) or seconds <= 0 or not math.isfinite(now):
            return
        key = datetime.date.fromtimestamp(now).isoformat()
        with self.lock:
            self.focus[key] = self.focus.get(key, 0.0) + float(seconds)

    # ---------- main loop ----------
    def run(self):
        last = time.time()
        while not self._stop.wait(1.0):
            now = time.time()
            dt = min(5.0, max(0.0, now - last))   # cap: PC sleep must not count as idle
            last = now
            self.tick(dt, now)
            self._maybe_save(now)

    def _maybe_save(self, now):
        """Save at most once per 20 seconds."""
        if now - self._last_save > 20:
            self._last_save = now
            self.save()

    def stop(self):
        self._stop.set()
        self.save()

    def _last_activity(self):
        last = self.anchor
        for k in FACTORS:
            if self.settings["factors"].get(k) and self.det.available.get(k):
                last = max(last, self.det.last.get(k, 0.0))
        return last

    def tick(self, dt, now=None):
        now = now or time.time()
        fire = False
        with self.lock:
            p = self.plants[self.settings["species"]]
            if self.brk and now >= self.brk["ends"]:
                self.brk = None
                self.reminder = True
                self.anchor = now           # grace period starts when the break ends
                fire = True
            self.idle = max(0.0, now - self._last_activity())
            grace = self.settings["grace_min"] * 60
            g = dt * self.speed
            grow_rate, base_rate = self._rates()
            if self.brk:
                self.mode = "sleeping"
                p["growth"] += base_rate * g
                p["stress"] -= STRESS_DOWN * dt
            elif self.idle <= grace:
                self.mode = "growing"
                p["growth"] += grow_rate * g
                p["stress"] -= STRESS_DOWN * dt
                p["active"] += g
                self._add_focus(dt, now)            # real seconds, not speed-multiplied
                if p["phase"] == "bonus":           # golden chance only counts active time
                    p["bonus"] = min(BONUS_SECONDS, p["bonus"] + g)
                    if p["bonus"] >= BONUS_SECONDS:
                        p["phase"], p["rare"] = "complete", True
                        self._last_save = 0.0
            else:
                self.mode = "wilting"
                p["growth"] -= base_rate * g
                p["stress"] += STRESS_UP * g
            p["growth"] = min(1.0, max(MIN_GROWTH, p["growth"]))
            p["stress"] = min(1.0, max(0.0, p["stress"]))
            if p["phase"] == "growing" and p["growth"] >= 0.999:
                # roll once and store it, so restarting the app cannot re-roll
                p["phase"] = "complete"
                if random.random() < RARE_CHANCE:
                    p["rare"], p["variant"] = True, random.choice(VARIANTS[self.settings["species"]])
                self._last_save = 0.0
            if p["phase"] != "growing":
                p["growth"] = 1.0                   # a finished plant never shrinks
        if fire and self.on_reminder:
            try:
                self.on_reminder()
            except Exception:
                pass

    # ---------- actions ----------
    def update_settings(self, d):
        with self.lock:
            s = self.settings
            if d.get("species") in SPECIES:
                s["species"] = d["species"]
            if isinstance(d.get("factors"), dict):
                merged = dict(s["factors"])
                for k, v in d["factors"].items():
                    if k in FACTORS:
                        merged[k] = bool(v)
                if any(merged.values()):
                    s["factors"] = merged
            if d.get("grace_min") in (1, 2, 5, 10):
                s["grace_min"] = d["grace_min"]
            if isinstance(d.get("break_min"), (int, float)):
                s["break_min"] = int(min(180, max(1, d["break_min"])))
            if isinstance(d.get("sound"), bool):
                s["sound"] = d["sound"]
            gh = clean_grow_hours(d.get("grow_hours"))
            if gh is not None:
                s["grow_hours"] = gh
        self.save()

    def start_break(self, minutes=None):
        with self.lock:
            m = int(min(180, max(1, minutes or self.settings["break_min"])))
            now = time.time()
            self.brk = {"ends": now + m * 60, "total": m * 60}
            self.reminder = False
            self.mode = "sleeping"

    def stop_break(self):
        with self.lock:
            self.brk = None
            self.anchor = time.time()

    def dismiss(self):
        with self.lock:
            self.reminder = False
            self.anchor = time.time()

    def new_pot(self):
        """Finished pot -> greenhouse. Unfinished pot -> start over with a new seed."""
        with self.lock:
            sp = self.settings["species"]
            if self.plants[sp]["phase"] != "growing":
                return self.harvest()
            self.plants[sp] = fresh_pot()
        self.save()

    def start_bonus(self):
        with self.lock:
            sp = self.settings["species"]
            p = self.plants[sp]
            if p["phase"] == "complete" and not p["rare"]:
                p["phase"], p["bonus"] = "bonus", 0.0
                p["variant"] = random.choice(VARIANTS[sp])
        self.save()

    def harvest(self):
        with self.lock:
            sp = self.settings["species"]
            p = self.plants[sp]
            if p["phase"] == "growing":
                return None
            rare = p["phase"] == "complete" and p["rare"]
            item = {"id": self.next_id, "species": sp, "seed": p["seed"],
                    "rare": rare, "variant": p["variant"] if rare else None,
                    "finishedAt": time.time(), "hours": round(p["active"] / 3600.0, 2)}
            self.collection.append(item)
            self.next_id += 1
            self.pots_done += 1
            self.plants[sp] = fresh_pot()
        self.save()
        return item

    def discard(self):
        """Throw the current pot away (finished or not) and start a new seed."""
        with self.lock:
            self.plants[self.settings["species"]] = fresh_pot()
        self.save()

    def delete_items(self, ids):
        ids = {i for i in ids if isinstance(i, int)}
        with self.lock:
            self.collection = [c for c in self.collection if c["id"] not in ids]
            if self.display in ids:
                self.display = None
        self.save()

    def set_display(self, cid):
        with self.lock:
            self.display = cid if any(c["id"] == cid for c in self.collection) else None
        self.save()

    def get_collection(self):
        with self.lock:
            return copy.deepcopy(self.collection)

    def set_view(self, v):
        with self.lock:
            self.view = v

    def focus_summary(self, now):
        """Focus_Time for the 7 local dates ending on the date of `now`, oldest first, zero filled."""
        today = datetime.date.fromtimestamp(now)
        with self.lock:
            focus = dict(self.focus)
        days = []
        for offset in range(6, -1, -1):
            key = (today - datetime.timedelta(days=offset)).isoformat()
            seconds = focus.get(key, 0.0)
            days.append({"date": key, "seconds": seconds, "label": format_focus(seconds)})
        latest = days[-1]
        return {"today": {"seconds": latest["seconds"], "label": latest["label"]}, "days": days}

    def snapshot(self):
        now = time.time()
        with self.lock:
            sp = self.settings["species"]
            p = self.plants[sp]
            grace = self.settings["grace_min"] * 60
            signals = {}
            for k in FACTORS:
                ago = now - self.det.last.get(k, 0.0) if self.det.last.get(k) else None
                signals[k] = {
                    "available": bool(self.det.available.get(k)),
                    "enabled": bool(self.settings["factors"].get(k)),
                    "ago": ago,
                    "on": ago is not None and ago <= grace,
                }
            return {
                "mode": self.mode,
                "species": sp,
                "growth": p["growth"],
                "stress": p["stress"],
                "full": p["growth"] >= 0.999,
                "eta": (1.0 - p["growth"]) / self._rates()[0] / self.speed,
                "idle": self.idle,
                "grace": grace,
                "settings": copy.deepcopy(self.settings),
                "brk": ({"active": True, "remaining": max(0.0, self.brk["ends"] - now),
                         "total": self.brk["total"]} if self.brk else None),
                "reminder": self.reminder,
                "pots_done": self.pots_done,
                "signals": signals,
                "view": self.view,
                "shell": self.shell,
                "plants": {k: round(v["growth"], 4) for k, v in self.plants.items()},
                "pot": self._pot_info(p),
                "collection_n": len(self.collection),
                "gold_n": sum(1 for c in self.collection if c["rare"]),
                "display": next((copy.deepcopy(c) for c in self.collection if c["id"] == self.display), None),
                "focus": self.focus_summary(now),
            }

    def _pot_info(self, p):
        vk = 1.0 if p["rare"] else (p["bonus"] / BONUS_SECONDS if p["phase"] == "bonus" else 0.0)
        return {"seed": p["seed"], "phase": p["phase"], "rare": p["rare"], "variant": p["variant"],
                "vk": round(vk, 4), "bonus": p["bonus"], "bonus_total": BONUS_SECONDS,
                "bonus_eta": (BONUS_SECONDS - p["bonus"]) / self.speed, "active": p["active"],
                "next_id": self.next_id}
