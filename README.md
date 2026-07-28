# armareforger-autoqueue

Grinds your way into a **full Arma Reforger server** while you're away:

```
click Play  ->  "Queue is full"? Cancel, wait, click Play again  ->  in queue  ->  stop
```

- It **only acts when it actually recognises one of those screens** (high-confidence
  image match). Anywhere else it does nothing — it can't misfire.
- **The queue is usually full**, so it hits Cancel and re-clicks Play every ~2s until it
  gets a slot. Once you're actually in the queue it leaves the screen alone and idles.
- It does **nothing at all** past that point — the deployment screens are yours.

There's an **optional** second half (auto-picking RUSSIA / Reserves through the Deployment
Setup screens) that's fully built but not set up by default — see
[Optional: the faction picker](#optional-the-faction-picker) at the bottom if you want it later.

> Use **borderless / windowed fullscreen** in Arma's video settings. True "exclusive
> fullscreen" can't be screenshotted and the tool would see a black screen.

## Install

Windows only. You need [Python 3.9+](https://www.python.org/downloads/) with **"Add
python.exe to PATH"** ticked during install.

```
git clone https://github.com/tolgakayis/armareforger-autoqueue.git
cd armareforger-autoqueue
```

Then double-click **`0_setup.bat`** once. It builds the virtualenv and installs OpenCV.

> Everyone has to do their own calibration — the reference images and pixel offsets are
> specific to your resolution, your UI scale and your server's position in your list, so
> they aren't (and can't be) shipped in the repo.

## One-time setup (do this once, while you're at the PC)

### 1. Capture the screens — `1_capture.bat`
Double-click it, then **go do a normal join attempt**. On each screen, **tap `F8`** to save
a screenshot (saved at your real 2560×1440). You need three:

1. the **"Full server / Queue is full"** popup
2. the screen showing **you're in the queue** ("position 25…")
3. the **server browser** with your server row + the ▶ Play button

Press **`F10`** when you're done. (No rush — you're just collecting pictures. If you can't
catch the queue-full popup in time, just hit Play again; it comes back.)

Getting #2 is the awkward one, since you have to actually get into the queue to see it. If
the server is jammed, try at a quieter hour — it's worth having, because recognising "I'm
in the queue" is what tells the tool to stop clicking Play.

### 2. Mark each screen — `2_calibrate.bat`
For each screen it walks you through:
- pick the screenshot (just type its number, e.g. `0`, `1`, `2`…),
- **draw a box around something UNIQUE to that screen** (text/icon that isn't on the
  others) so it can recognise it, press **Enter**,
- then add the action(s).

> **Do them in the order below.** The first screen that matches is the one that acts, so
> the popups have to be calibrated *before* the screen they sit on top of. (The popup only
> dims the server browser behind it — the tool can still see it through the dimming, so
> the order is what stops it clicking Play while the popup is up.)

|  | screen | marker to box | actions |
|--|--------|---------------|---------|
| 1 | `queue_full` | the red **"Full server"** / **"Queue is full"** text | **key** `esc` (Cancel), then **wait** `1.5` |
| 2 | `in_queue` | the queue-position text | *none* — just press `d` for done |
| 3 | `server_browser` | your **server name row** text | **offset click** → box the **▶ Play** button |

Then just press **ENTER** at the next prompt to finish. Calibrate will keep offering more
screens (that's the optional faction picker) — you don't want them yet.

Two things to know about that table:

- **`server_browser` uses an *offset* click, not a normal one.** The ▶ Play button is a
  tiny plain triangle — matched on its own it would happily click the wrong thing. So you
  box the *server name row* as the marker, and the Play button is remembered as an offset
  from it. Pick `[o]` in the action menu.
- **`in_queue` gets no actions on purpose.** Recognising it is the whole point: it means
  "we're in, stop clicking Play". A screen with no actions is recognised and left alone.

After the actions, calibrate asks for a **cooldown** per screen — how long to not re-act on
it. Just accept the defaults (`2s` for `server_browser`, `0.5s` for `queue_full`, `0`
elsewhere). The one on `server_browser` is what paces the queue retries, and it needs to
stay at least as long as Arma takes to respond to a Play click — otherwise it'll click Play
twice on a single attempt. Raise it if you see that happen.

### 3. (optional) Sanity check — `4_test.bat`
Run it while one of those screens is showing — it lists every screen in priority order with
its match confidence, and tells you which one would win and what it would do. Numbers
comfortably above `0.82` = good.

## Every time you go AFK — `3_watch.bat`
Double-click it, leave the black window open, and sit on the **server browser** with your
server row visible. It clicks Play and grinds through the full queue for you. On start it
prints exactly which screens it will touch, so you can see what it's going to do.

Once you're in the queue it stops and idles — when the queue pops you'll land on the rules
screen and it will just sit there watching. That's expected with only these three screens
calibrated. Close the window / Ctrl+C to stop.

## If clicks or keys don't register in-game
Arma may run with higher privileges than the tool, which blocks the input.
**Right-click `3_watch.bat` → Run as administrator.**

## Tuning (`config.json`, created by calibrate)
- `threshold` (default `0.82`): lower (e.g. `0.78`) if it fails to recognise a screen;
  raise it if it ever acts on the wrong one.
- `poll_seconds`: how often it checks the screen. Going below ~0.15 is pointless — a scan
  costs more than that on its own.
- `post_action_seconds`: pause after finishing a screen's actions.
- `click_settle_seconds`: pause straight after each individual click.
- `monitor`: `1` = primary screen. Use `2` if Arma is on your second monitor.
- `cooldown` (per screen): seconds before that screen may act again. This is the knob that
  paces the queue retries — `server_browser`'s cooldown must stay at least as long as Arma
  takes to respond to a Play click, or it'll click Play twice on one attempt.
- `region` (optional, per screen **and** per click action): `[x, y, w, h]` — only look for
  that image inside this box instead of the whole screen. Turns a ~200ms match into ~10ms,
  and makes false matches less likely too. **Only for things that never move**, like a
  centred popup. Never put one on something like `server_browser`, whose marker slides up
  and down as the server list changes.
- Screens are checked **top to bottom** and the first match wins, so the order of `states`
  in the file is the priority order. You can reorder them by hand.
- The flow is fully editable — you can add/rename/remove screens by re-running calibrate.
  Re-running calibrate overwrites the saved flow, so just redo all screens at once.

## Optional: the faction picker

The engine isn't queue-specific — it's a generic "recognise screen → do these actions" loop,
so the rest of the join sequence works the same way. It's built and ready, just not set up.
If you later want it to take you all the way to the map, re-run capture + calibrate and add
these **after** the three queue screens (redo all of them in one go — calibrate overwrites):

|  | screen | marker to box | actions |
|--|--------|---------------|---------|
| 4 | `rules` | the red Zero-Tolerance text | **key** `enter` (Continue) |
| 5 | `pick_russia` | something only on the faction list | **click** → box the **RUSSIA row** |
| 6 | `confirm_join` | the "join Russia?" text | **click** → box the **YES** button |
| 7 | `pick_reserves` | something only on expanded Russia | **click** on **Fasad-24 (Reserves)**, then **key** `enter` |
| 8 | `deployed` | something only on the map screen | **stop** (you're safe; it idles here) |

Russia is usually full too, and it retries that click the same way it retries the queue. The
`deployed` screen gets a **stop** so it parks at the map and never presses Deploy — you don't
want to spawn into the open while you're away.

## How it works
Python + OpenCV template-matching (`mss` for fast screen capture). Each "screen" has a
little reference image (the unique marker you cropped); when the live screen matches it,
the tool runs that screen's actions — moving the mouse and clicking, or sending a key,
exactly like you would. Nothing is injected into the game and no game files are touched.

The queue retry isn't special-cased anywhere: it just falls out of the loop. `queue_full`
presses Cancel, which puts you back on the browser, which matches `server_browser`, which
clicks Play again — around and around until either the popup stops appearing (you're in the
queue) or you close the window.
