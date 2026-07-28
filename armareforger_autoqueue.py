"""
armareforger-autoqueue
======================

Gets you into a full server and through the Deployment Setup screens so you don't get
idle-kicked while you're away. It walks the real flow, from the server browser on:

    click Play  ->  "Queue is full"? Cancel + retry  ->  in queue (wait)
      ->  rules  ->  pick RUSSIA  ->  confirm "join Russia?"  ->  Reserves + Continue
      ->  STOP at the map

It ONLY acts when it actually recognises one of those screens (high-confidence image
match). Anywhere else it does nothing. The queue and Russia are both usually full, so
it just keeps retrying until they aren't. It deliberately STOPS at the map screen and
does NOT press Deploy (so you don't spawn into the open while AFK).

Typical usage (you normally just double-click the .bat files):
    python armareforger_autoqueue.py capture     # play a real join, tap F8 on each screen to save it
    python armareforger_autoqueue.py calibrate    # mark, per screen, what to recognise + what to click
    python armareforger_autoqueue.py test         # check, once, what it recognises right now
    python armareforger_autoqueue.py watch         # run it: auto-advances when those screens appear
"""

import argparse
import ctypes
import json
import os
import time
from datetime import datetime

import cv2
import mss
import numpy as np

# --- paths -----------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
SNAP_DIR = os.path.join(HERE, "snapshots")
TPL_DIR = os.path.join(HERE, "templates")
CONFIG_PATH = os.path.join(HERE, "config.json")
LATEST_SNAP = os.path.join(SNAP_DIR, "latest.png")

DEFAULTS = {
    "monitor": 1,            # 1 = primary monitor (mss numbering)
    "threshold": 0.82,       # how confident a match must be (0-1). Lower = looser.
    "poll_seconds": 0.15,    # how often to check the screen (a scan itself costs ~0.2s)
    "post_action_seconds": 0.15,  # pause after acting, to let the screen change
    "click_settle_seconds": 0.15,  # pause straight after each click
    "states": [],            # filled in by calibrate
}

# A suggested flow to guide calibration (you can change names / add / remove).
# ORDER MATTERS: the first screen in this list that matches is the one that acts, so
# popups that sit on top of another screen must come BEFORE the screen underneath them.
SUGGESTED_FLOW = [
    ("queue_full",     "'Full server / Queue is full' popup -> Cancel (esc), wait, retry"),
    ("in_queue",       "you're in the queue ('position 25...') -> do nothing, just wait"),
    ("server_browser", "server list row -> click Play to join the queue"),
    ("rules",          "rules / Zero-Tolerance text screen -> press Continue"),
    ("pick_russia",    "faction list -> click the RUSSIA row"),
    ("confirm_join",   "'join Russia?' popup -> click YES"),
    ("pick_reserves",  "Russia expanded -> click Reserves, then Continue"),
    ("deployed",       "map with the Deploy button -> STOP (you're safe)"),
]

# The first this many screens are the queue-joining part on its own - a complete, useful
# setup by itself. Everything after them is the deployment/faction flow, which is optional.
QUEUE_ONLY = 3

# Clicking Play takes a few seconds to turn into either the queue or the "full" popup,
# and the dimmed server row underneath can still match in the meantime. A cooldown stops
# that screen re-acting for a while after it fires.
SUGGESTED_COOLDOWN = {"server_browser": 2.0, "queue_full": 0.5}


# --- windows input helpers -------------------------------------------------
def set_dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


user32 = ctypes.windll.user32
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002

# scancodes (set 1) for keys we might need to send to the game
SCAN = {"enter": 0x1C, "space": 0x39, "esc": 0x01, "tab": 0x0F}


def click(x, y):
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.06)
    user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.05)
    user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)


def press_key(name):
    scan = SCAN.get(name.lower())
    if scan is None:
        print(f"            (unknown key '{name}', skipping)")
        return
    user32.keybd_event(0, scan, KEYEVENTF_SCANCODE, 0)
    time.sleep(0.05)
    user32.keybd_event(0, scan, KEYEVENTF_SCANCODE | KEYEVENTF_KEYUP, 0)


def key_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


# --- config ----------------------------------------------------------------
def load_config():
    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


def save_config(cfg):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


# --- screen capture / matching --------------------------------------------
def open_sct():
    factory = getattr(mss, "MSS", None) or mss.mss
    return factory()


def grab(sct, monitor):
    mon = sct.monitors[monitor]
    raw = np.array(sct.grab(mon))      # BGRA
    return raw[:, :, :3], mon          # BGR, monitor dict (has 'left','top')


def find(haystack_bgr, template_bgr):
    """Return (best_match 0-1, (cx, cy) in capture pixels)."""
    if template_bgr.shape[0] > haystack_bgr.shape[0] or template_bgr.shape[1] > haystack_bgr.shape[1]:
        return 0.0, (0, 0)
    res = cv2.matchTemplate(haystack_bgr, template_bgr, cv2.TM_CCOEFF_NORMED)
    _, max_val, _, max_loc = cv2.minMaxLoc(res)
    th, tw = template_bgr.shape[:2]
    return float(max_val), (max_loc[0] + tw // 2, max_loc[1] + th // 2)


def find_in(haystack_bgr, template_bgr, region):
    """Same as find(), but only searches inside region [x, y, w, h] when given.

    Much faster - searching a small box instead of the whole 2560x1440 frame turns a
    ~200ms match into a ~3ms one. Only use it for things that never move (a centred
    popup), never for something like a server row that slides up and down a list.
    Returned coordinates are still full-frame, so click offsets stay correct.
    """
    if not region:
        return find(haystack_bgr, template_bgr)
    H, W = haystack_bgr.shape[:2]
    x, y, w, h = (int(v) for v in region)
    x, y = max(0, min(x, W - 1)), max(0, min(y, H - 1))
    w, h = max(1, min(w, W - x)), max(1, min(h, H - y))
    val, (cx, cy) = find(haystack_bgr[y:y+h, x:x+w], template_bgr)
    return val, (cx + x, cy + y)


def stamp():
    return datetime.now().strftime("%H:%M:%S")


# --- capture ---------------------------------------------------------------
def cmd_capture(args):
    os.makedirs(SNAP_DIR, exist_ok=True)
    set_dpi_aware()
    VK_F8, VK_F10 = 0x77, 0x79
    print("\n  CAPTURE MODE")
    print("  Go play a real join. On EACH screen, tap F8 to save it.")
    print("  Screens to grab, in order:")
    for i, (_, desc) in enumerate(SUGGESTED_FLOW):
        print(f"      F8 #{i+1}: {desc}")
        if i == QUEUE_ONLY - 1:
            print("      ---- the first 3 are all you need to auto-join the queue ----")
    print("  Press F10 here (or in-game) when you're done.\n")
    n = 0
    prev = False
    with open_sct() as sct:
        while True:
            now = key_down(VK_F8)
            if now and not prev:
                img, _ = grab(sct, args.monitor)
                p = os.path.join(SNAP_DIR, f"cap_{n}.png")
                cv2.imwrite(p, img)
                cv2.imwrite(LATEST_SNAP, img)
                print(f"  saved screen #{n+1}: {p}  ({img.shape[1]}x{img.shape[0]})")
                n += 1
            prev = now
            if key_down(VK_F10):
                break
            time.sleep(0.03)
    print(f"\n  Captured {n} screen(s) into snapshots\\. Next: run calibrate (2_calibrate.bat).")


def cmd_snapshot(args):
    """Single screenshot after a countdown (fallback to capture mode)."""
    os.makedirs(SNAP_DIR, exist_ok=True)
    print("\n  Switch to the screen you want to capture...")
    for i in range(args.delay, 0, -1):
        print(f"  capturing in {i} ...", end="\r", flush=True)
        time.sleep(1)
    set_dpi_aware()
    with open_sct() as sct:
        img, _ = grab(sct, args.monitor)
    path = os.path.join(SNAP_DIR, datetime.now().strftime("snap_%Y%m%d_%H%M%S.png"))
    cv2.imwrite(path, img)
    cv2.imwrite(LATEST_SNAP, img)
    print(f"\n  Saved: {path}  ({img.shape[1]}x{img.shape[0]})")


# --- calibrate -------------------------------------------------------------
def _select_roi_scaled(window, img):
    h, w = img.shape[:2]
    scale = min(1.0, 900.0 / h, 1600.0 / w)
    disp = cv2.resize(img, (int(w * scale), int(h * scale))) if scale < 1.0 else img
    r = cv2.selectROI(window, disp, showCrosshair=True, fromCenter=False)
    cv2.destroyWindow(window)
    if r is None or r[2] == 0 or r[3] == 0:
        return None
    return tuple(int(round(v / scale)) for v in r)


def _ask(prompt):
    return input(prompt).strip()


def _resolve_image(raw):
    """Accept a pasted path (maybe quoted), a cap_N name, or a number index."""
    raw = raw.strip().strip('"').strip("'")
    if not raw:
        return None
    if os.path.exists(raw):
        return raw
    cand = os.path.join(SNAP_DIR, raw)
    if os.path.exists(cand):
        return cand
    if raw.isdigit():
        cand = os.path.join(SNAP_DIR, f"cap_{raw}.png")
        if os.path.exists(cand):
            return cand
    return None


def cmd_calibrate(args):
    os.makedirs(TPL_DIR, exist_ok=True)
    cfg = load_config()
    cfg["monitor"] = args.monitor

    caps = sorted([f for f in os.listdir(SNAP_DIR) if f.startswith("cap_")]) if os.path.isdir(SNAP_DIR) else []
    print("\n  CALIBRATION")
    if caps:
        print("  Captured screens available (in snapshots\\):")
        for c in caps:
            print(f"      {c}")
    print("  For each screen in your join sequence you'll: pick the screenshot, draw a box")
    print("  around something UNIQUE that identifies it, then add the action(s) to take.\n")
    print("  Do them in THIS order - popups must come before the screen they cover,")
    print("  because the first screen that matches is the one that acts:")
    for i, (name, desc) in enumerate(SUGGESTED_FLOW):
        print(f"      {i+1}. {name:14s} - {desc}")
        if i == QUEUE_ONLY - 1:
            print("      ---- stop here (just press ENTER) for queue-joining only ----")
    print()

    states = []
    while True:
        raw = _ask("  Screenshot for the NEXT screen (cap number / filename / path), or ENTER to finish: ")
        if not raw:
            break
        img_path = _resolve_image(raw)
        if not img_path:
            print(f"    Couldn't find '{raw}'. Try the cap number (e.g. 0) or full path.")
            continue
        img = cv2.imread(img_path)
        if img is None:
            print("    Couldn't read that image.")
            continue

        default_name = SUGGESTED_FLOW[len(states)][0] if len(states) < len(SUGGESTED_FLOW) else f"screen{len(states)}"
        name = _ask(f"  Short name for this screen [{default_name}]: ") or default_name

        print("  -> Draw a box around something UNIQUE to THIS screen (text/icon not on the others). ENTER to confirm.")
        det = _select_roi_scaled(f"[{name}] mark the UNIQUE marker", img)
        if not det:
            print("    No marker selected, skipping this screen.")
            continue
        x, y, w, h = det
        det_rel = f"templates/{name}_detect.png"
        cv2.imwrite(os.path.join(HERE, det_rel), img[y:y+h, x:x+w])
        det_cx, det_cy = x + w // 2, y + h // 2

        actions = []
        while True:
            print(f"  Actions for '{name}' so far: {len(actions)}")
            ch = _ask("    add - [c]lick button  [o]ffset click  [k]ey  [w]ait  [s]top  [d]one: ").lower()
            if ch == "c":
                print("    -> Draw a box around the button to CLICK. ENTER to confirm.")
                roi = _select_roi_scaled(f"[{name}] mark button to click", img)
                if roi:
                    bx, by, bw, bh = roi
                    rel = f"templates/{name}_click{len([a for a in actions if a['type']=='click'])}.png"
                    cv2.imwrite(os.path.join(HERE, rel), img[by:by+bh, bx:bx+bw])
                    actions.append({"type": "click", "template": rel, "center": [bx+bw//2, by+bh//2]})
                    print(f"      added click on {rel}")
            elif ch == "o":
                print("    -> For small/plain buttons (the Play triangle) that are hard to")
                print("       recognise on their own. Draw a box around the SPOT TO CLICK;")
                print("       it's remembered as an offset from this screen's marker.")
                roi = _select_roi_scaled(f"[{name}] mark spot to click (offset from marker)", img)
                if roi:
                    bx, by, bw, bh = roi
                    dx, dy = (bx + bw // 2) - det_cx, (by + bh // 2) - det_cy
                    actions.append({"type": "click_offset", "offset": [dx, dy]})
                    print(f"      added offset click at marker + ({dx},{dy})")
            elif ch == "k":
                key = _ask("      key name (enter / space / esc / tab): ").lower()
                if key in SCAN:
                    actions.append({"type": "key", "key": key})
                    print(f"      added key press: {key}")
                else:
                    print("      unknown key.")
            elif ch == "w":
                raw_s = _ask("      wait how many seconds [1.5]: ") or "1.5"
                try:
                    actions.append({"type": "wait", "seconds": float(raw_s)})
                    print(f"      added wait: {float(raw_s)}s")
                except ValueError:
                    print("      not a number.")
            elif ch == "s":
                actions.append({"type": "stop"})
                print("      added STOP (safe state).")
            elif ch == "d":
                break

        default_cd = SUGGESTED_COOLDOWN.get(name, 0.0)
        raw_cd = _ask(f"  Don't re-act on '{name}' for how many seconds after it fires [{default_cd}]: ")
        try:
            cooldown = float(raw_cd) if raw_cd else default_cd
        except ValueError:
            cooldown = default_cd

        states.append({"name": name, "detect": det_rel, "actions": actions, "cooldown": cooldown})
        if not actions:
            print(f"  Saved screen '{name}' with NO actions - it will just be recognised and left alone.\n")
        else:
            print(f"  Saved screen '{name}' with {len(actions)} action(s).\n")

    if not states:
        print("  Nothing calibrated.")
        return
    cfg["states"] = states
    save_config(cfg)
    print(f"  Done. {len(states)} screen(s) saved to config.json:")
    for i, st in enumerate(states):
        print(f"      {i+1}. {st['name']:14s} {len(st['actions'])} action(s)")
    print("  Test it with 4_test.bat while one of those screens is up, or run 3_watch.bat.")
    if len(states) <= QUEUE_ONLY:
        print("  (Queue-joining only - it'll park once you're in the queue. Re-run calibrate")
        print("   later, redoing all screens, if you want the faction picking too.)")


# --- watch / test ----------------------------------------------------------
def _load_templates(cfg):
    """Return parallel structures of loaded detect + click templates."""
    detects = []
    clicks = {}  # (state_idx, action_idx) -> template image
    for si, st in enumerate(cfg["states"]):
        dp = os.path.join(HERE, st["detect"])
        d = cv2.imread(dp)
        if d is None:
            raise SystemExit(f"  Missing detect image: {dp}\n  Re-run calibrate.")
        detects.append(d)
        for ai, a in enumerate(st["actions"]):
            if a["type"] == "click":
                cp = os.path.join(HERE, a["template"])
                c = cv2.imread(cp)
                if c is None:
                    raise SystemExit(f"  Missing click image: {cp}\n  Re-run calibrate.")
                clicks[(si, ai)] = c
    return detects, clicks


def cmd_test(args):
    set_dpi_aware()
    cfg = load_config()
    if not cfg["states"]:
        print("  Not calibrated yet. Run calibrate first.")
        return
    detects, _ = _load_templates(cfg)
    with open_sct() as sct:
        img, _ = grab(sct, cfg["monitor"])
    thr = cfg["threshold"]
    print(f"  threshold = {thr}   (listed in priority order - first match wins)")
    winner = None
    for st, d in zip(cfg["states"], detects):
        t0 = time.perf_counter()
        val, _ = find_in(img, d, st.get("region"))
        ms = (time.perf_counter() - t0) * 1000
        hit = "  <== RECOGNISED" if val >= thr else ""
        scope = " (region)" if st.get("region") else ""
        print(f"    {st['name']:14s} match={val:.3f}  {ms:5.0f}ms{scope}{hit}")
        if val >= thr and winner is None:
            winner = st
    if winner is None:
        print("\n  No screen recognised right now (expected unless one of them is showing).")
    elif not winner["actions"]:
        print(f"\n  Right now it sees: '{winner['name']}' -> watch would leave it alone.")
    elif any(a["type"] == "stop" for a in winner["actions"]):
        print(f"\n  Right now it sees: '{winner['name']}' -> watch would park here (safe).")
    else:
        what = ", ".join(a["type"] for a in winner["actions"])
        print(f"\n  Right now it sees: '{winner['name']}' -> watch would act: {what}")


def _describe_action(a):
    t = a["type"]
    if t == "key":
        return f"press '{a['key']}'"
    if t == "wait":
        return f"wait {a.get('seconds', 1.5)}s"
    if t == "click_offset":
        return "click (offset from marker)"
    if t == "click":
        return f"click {os.path.basename(a['template'])}"
    return t


def _run_actions(sct, cfg, st, si, detects, clicks, mon, anchor):
    thr = cfg["threshold"]
    settle = float(cfg.get("click_settle_seconds", 0.4))
    for ai, a in enumerate(st["actions"]):
        if a["type"] == "stop":
            return True  # terminal/safe
        elif a["type"] == "key":
            print(f"            press '{a['key']}'")
            press_key(a["key"])
            time.sleep(0.3)
        elif a["type"] == "wait":
            secs = float(a.get("seconds", 1.5))
            print(f"            wait {secs}s")
            time.sleep(secs)
        elif a["type"] == "click_offset":
            dx, dy = a.get("offset", [0, 0])
            abs_x, abs_y = mon["left"] + anchor[0] + dx, mon["top"] + anchor[1] + dy
            print(f"            click at marker+({dx},{dy}) -> ({abs_x},{abs_y})")
            click(abs_x, abs_y)
            time.sleep(settle)
        elif a["type"] == "click":
            tpl = clicks[(si, ai)]
            cx, cy = a.get("center", [0, 0])
            found = False
            for _ in range(6):
                img, mon = grab(sct, cfg["monitor"])
                val, c = find_in(img, tpl, a.get("region"))
                if val >= thr:
                    cx, cy = c
                    found = True
                    break
                time.sleep(0.25)
            abs_x, abs_y = mon["left"] + cx, mon["top"] + cy
            print(f"            click '{os.path.basename(a['template'])}' at ({abs_x},{abs_y})" + ("" if found else "  [using saved spot]"))
            click(abs_x, abs_y)
            time.sleep(settle)
    return False


def cmd_watch(args):
    set_dpi_aware()
    cfg = load_config()
    if not cfg["states"]:
        print("  Not calibrated yet. Run calibrate first (2_calibrate.bat).")
        return
    detects, clicks = _load_templates(cfg)
    thr, poll = cfg["threshold"], cfg["poll_seconds"]
    post = cfg["post_action_seconds"]

    if not is_admin():
        print("  NOTE: not running as admin. If clicks/keys don't register in-game,")
        print("        right-click 3_watch.bat -> Run as administrator.\n")

    print("=" * 66)
    print("  WATCHING. It only ever touches the screens you calibrated:")
    for st in cfg["states"]:
        if not st["actions"]:
            what = "recognise it and leave it alone"
        elif any(a["type"] == "stop" for a in st["actions"]):
            what = "STOP here (does nothing further)"
        else:
            what = ", ".join(_describe_action(a) for a in st["actions"])
        print(f"      {st['name']:14s} -> {what}")
    print(f"  Checking every {poll}s, confidence >= {thr}. Anything else: ignored.")
    if not any(a["type"] == "stop" for st in cfg["states"] for a in st["actions"]):
        print("  No stop screen calibrated - it just idles once it runs out of screens.")
    print("  Leave this window open. Ctrl+C (or close it) to stop.")
    print("=" * 66)

    quiet = None            # name of the screen we last reported as "nothing to do"
    cooldown_until = {}     # state name -> time before which we won't act on it again
    fired = {}              # state name -> how many times it has acted (retry counter)
    with open_sct() as sct:
        while True:
            try:
                img, mon = grab(sct, cfg["monitor"])
                matched = False
                for si, (st, d) in enumerate(zip(cfg["states"], detects)):
                    val, loc = find_in(img, d, st.get("region"))
                    if val < thr:
                        continue
                    matched = True
                    name = st["name"]

                    # recognised but nothing to do: a stop state, or one with no actions
                    # (e.g. sitting in the queue). Either way, hold and stay quiet.
                    if not st["actions"] or any(a["type"] == "stop" for a in st["actions"]):
                        if quiet != name:
                            if any(a["type"] == "stop" for a in st["actions"]):
                                print(f"\n  [{stamp()}] '{name}' reached - you're in & safe. Idling.")
                            else:
                                print(f"\n  [{stamp()}] '{name}' - nothing to do here, waiting it out.")
                            quiet = name
                        break

                    if time.time() < cooldown_until.get(name, 0.0):
                        print(f"  [{stamp()}] '{name}' seen, cooling down...", end="\r", flush=True)
                        break

                    fired[name] = fired.get(name, 0) + 1
                    tries = f" (try #{fired[name]})" if fired[name] > 1 else ""
                    print(f"\n  [{stamp()}] screen '{name}' (conf {val:.2f}){tries} -> acting")
                    quiet = None
                    _run_actions(sct, cfg, st, si, detects, clicks, mon, loc)
                    cooldown_until[name] = time.time() + float(st.get("cooldown", 0.0))
                    time.sleep(post)
                    break
                if not matched:
                    print(f"  [{stamp()}] watching...", end="\r", flush=True)
                    quiet = None
                time.sleep(poll)
            except KeyboardInterrupt:
                print("\n  Stopped. Bye.")
                return
            except Exception as e:
                print(f"\n  [{stamp()}] error: {e}")
                time.sleep(poll)


def main():
    p = argparse.ArgumentParser(description="Arma Reforger auto faction picker (Russia)")
    sub = p.add_subparsers(dest="cmd", required=True)

    cap = sub.add_parser("capture", help="tap F8 on each screen to save it")
    cap.add_argument("--monitor", type=int, default=1)

    sp = sub.add_parser("snapshot", help="single screenshot after a countdown")
    sp.add_argument("--delay", type=int, default=6)
    sp.add_argument("--monitor", type=int, default=1)

    cp = sub.add_parser("calibrate", help="mark screens + actions")
    cp.add_argument("--monitor", type=int, default=1)

    sub.add_parser("test", help="check once what it recognises")
    sub.add_parser("watch", help="run it")

    args = p.parse_args()
    {"capture": cmd_capture, "snapshot": cmd_snapshot, "calibrate": cmd_calibrate,
     "test": cmd_test, "watch": cmd_watch}[args.cmd](args)


if __name__ == "__main__":
    main()
