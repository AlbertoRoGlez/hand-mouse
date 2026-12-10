"""Synthetic test of the gesture logic: feeds fake hand features, records mouse output."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent))
import hand_mouse as hm

# A multi-monitor desktop whose origin is negative (screens left of / above the primary one).
DESKTOP = (-1412, -1454, 4720, 2654)
CORNERS = hm.corners_from_area((0.25, 0.25, 0.75, 0.75))  # on 640x480: x 160..480, y 120..360
FW, FH = 640, 480


class FakeMouse:
    def __init__(self):
        self.clicks = 0
        self.click_positions = []
        self.wheel_total = 0
        self.moved = [0, 0]
        self.pos = None
        self.moves_to = 0
        self.right_clicks = 0
        self.down = False
        self.events = []

    def screen_width(self):
        return 1920

    def virtual_screen(self):
        return DESKTOP

    def position(self):
        return self.pos

    def move_by(self, dx, dy):
        self.moved[0] += dx
        self.moved[1] += dy

    def move_to(self, x, y):
        self.pos = (x, y)
        self.moves_to += 1

    def wheel(self, d):
        assert d % hm.WHEEL_QUANTUM == 0
        self.wheel_total += d

    def click(self):
        self.clicks += 1
        self.click_positions.append(self.pos)
        self.events.append(("click", self.pos))

    def left_down(self):
        self.down = True
        self.events.append(("down", self.pos))

    def left_up(self):
        self.down = False
        self.events.append(("up", self.pos))

    def right_click(self):
        self.right_clicks += 1
        self.events.append(("right", self.pos))

    def double_click_time(self):
        return 0.5


OPEN = dict(pinch=0.9, index=0.97, middle=0.97, ring=0.96, pinky=0.95)
POINT = dict(pinch=0.9, index=0.97, middle=0.45, ring=0.45, pinky=0.5)
PINCH = dict(pinch=0.12, index=0.72, middle=0.9, ring=0.9, pinky=0.9)
FIST = dict(pinch=0.18, index=0.38, middle=0.38, ring=0.38, pinky=0.4)
RELAX = dict(pinch=0.9, index=0.7, middle=0.7, ring=0.7, pinky=0.7)  # loose hand: not open, not pointing, not pinching
GONE = None  # no hand in view


def feat(x, y, pose, tip=None):
    tx, ty = tip if tip else (x, y)
    return hm.Features(palm_x=x, palm_y=y, tip_x=tx, tip_y=ty, scale=100.0, **pose)


def run(steps, start=(320.0, 240.0), mouse=None, tip_offset=(0.0, 0.0), **kw):
    """steps: list of (pose, seconds, dx_px_per_s, dy_px_per_s). The fingertip is
    the palm position plus tip_offset. Returns (mouse, states, engine)."""
    m = mouse or FakeMouse()
    kw.setdefault("corners", CORNERS)
    e = hm.GestureEngine(m, (FW, FH), **kw)
    t, (x, y), states = 0.0, start, []
    for pose, secs, vx, vy in steps:
        for _ in range(int(round(secs * 30))):
            t += 1 / 30
            x += vx / 30
            y += vy / 30
            if pose is GONE:
                states.append(e.no_hand(t))
            else:
                states.append(e.update(feat(x, y, pose, (x + tip_offset[0], y + tip_offset[1])), t))
    return m, states, e


def check(name, cond, detail=""):
    print(("PASS" if cond else "FAIL"), name, detail)
    return cond


def near(a, b, tol):
    return a is not None and abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


ok = True
L, T, W, H = DESKTOP
CENTRE = (L + (W - 1) // 2, T + (H - 1) // 2)

# ---------------- scrolling / clicking ----------------
m, s, _ = run([(OPEN, 1, 60, 60)])
ok &= check("open hand moving does nothing", m.clicks == 0 and m.wheel_total == 0 and m.pos is None and m.moved == [0, 0])

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.2, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("quick pinch = one click, no scroll", m.clicks == 1 and m.wheel_total == 0, f"clicks={m.clicks}")

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 1.2, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("pinch held still 1.2 s = one right click, no left click, no scroll", m.right_clicks == 1 and m.clicks == 0 and m.wheel_total == 0, f"right={m.right_clicks}")

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 1.0, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("pinch + hand up = scroll down, no click", m.wheel_total < -300 and m.clicks == 0 and m.pos is None, f"wheel={m.wheel_total}")
down = m.wheel_total

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.3, 0, 200), (PINCH, 1.0, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("pinch + hand down = scroll up (symmetric)", m.wheel_total > 300 and abs(m.wheel_total + down) <= 2 * hm.WHEEL_QUANTUM, f"wheel={m.wheel_total}")

m, s, _ = run([(PINCH, 0.3, 0, 200), (PINCH, 1.0, 0, 0)], invert=True)
ok &= check("--invert flips direction", m.wheel_total < -300, f"wheel={m.wheel_total}")

m, s, _ = run([(PINCH, 0.3, 0, 200), (PINCH, 0.3, 0, -200), (PINCH, 0.6, 0, 0)])
m2, _, _ = run([(PINCH, 0.3, 0, 200), (PINCH, 0.3, 0, -200), (PINCH, 2.0, 0, 0)])
ok &= check("returning to pinch point stops scrolling", abs(m2.wheel_total - m.wheel_total) <= hm.WHEEL_QUANTUM)

m, s, _ = run([(PINCH, 0.2, 0, 0), (PINCH, 0.5, 0, 10)])
ok &= check("small drift inside deadzone does not scroll", m.wheel_total == 0)

m, s, _ = run([(OPEN, 0.3, 0, 0), (FIST, 1.0, 0, 200), (OPEN, 0.3, 0, 0)])
ok &= check("fist is not a pinch", m.clicks == 0 and m.wheel_total == 0)

m, s, _ = run([(PINCH, 0.1, 0, 0), (PINCH, 0.1, 0, 680), (PINCH, 1.0, 0, 0)])
ok &= check("scroll speed as tuned (~1200/s at this offset)", 1050 <= abs(m.wheel_total) <= 1350, f"wheel/s={m.wheel_total}")

# ---------------- pointer: fingertip, calibrated corners -> all screens ----------------
centre_f = (L + (W - 1) / 2, T + (H - 1) / 2)
m, s, _ = run([(POINT, 1.0, 0, 0)])
ok &= check("fingertip at centre of the corners -> centre of the whole desktop", near(m.pos, centre_f, 2), f"{m.pos}")
ok &= check("a still finger does not keep re-sending the pointer", m.moves_to == 1, f"moves={m.moves_to}")

m, s, _ = run([(POINT, 1.0, 0, 0)], start=(160.0, 120.0))
ok &= check("top-left corner -> top-left of desktop (negative coords)", near(m.pos, (L, T), 2), f"{m.pos}")
m, s, _ = run([(POINT, 1.0, 0, 0)], start=(480.0, 120.0))
ok &= check("top-right corner -> top-right of desktop", near(m.pos, (L + W - 1, T), 2), f"{m.pos}")
m, s, _ = run([(POINT, 1.0, 0, 0)], start=(480.0, 360.0))
ok &= check("bottom-right corner -> bottom-right of desktop", near(m.pos, (L + W - 1, T + H - 1), 2), f"{m.pos}")
m, s, _ = run([(POINT, 1.0, 0, 0)], start=(160.0, 360.0))
ok &= check("bottom-left corner -> bottom-left of desktop", near(m.pos, (L, T + H - 1), 2), f"{m.pos}")

m, s, _ = run([(POINT, 1.0, 0, 0)], start=(20.0, 470.0))
ok &= check("finger outside the corners is clamped to the desktop edge", m.pos == (L, T + H - 1), f"{m.pos}")

# pointer follows the fingertip, not the palm: palm at centre, tip 80px right / 60px up
m, s, _ = run([(POINT, 1.0, 0, 0)], tip_offset=(80.0, -60.0))
want = (L + (400 / 640 - 0.25) / 0.5 * (W - 1), T + (180 / 480 - 0.25) / 0.5 * (H - 1))
ok &= check("pointer follows the index fingertip, not the palm", near(m.pos, want, 3), f"{m.pos} vs {want}")

m, s, _ = run([(POINT, 0.5, 0, 0), (POINT, 1.0, 80, 0), (POINT, 1.5, 0, 0)])
expect_x = L + (400 / 640 - 0.25) / 0.5 * (W - 1)
ok &= check("moving right moves the pointer right, proportionally", near(m.pos, (expect_x, centre_f[1]), 12), f"{m.pos}")

# skewed (non-rectangular) corners: each corner still lands on its screen corner
skew = {"tl": (0.20, 0.25), "tr": (0.80, 0.15), "br": (0.85, 0.80), "bl": (0.15, 0.70)}
ok &= check("skewed corners are accepted", hm.check_corners(skew) == "", hm.check_corners(skew))
for key, want in (("tl", (L, T)), ("tr", (L + W - 1, T)), ("br", (L + W - 1, T + H - 1)), ("bl", (L, T + H - 1))):
    m, s, _ = run([(POINT, 0.5, 0, 0)], start=(skew[key][0] * FW, skew[key][1] * FH), corners=skew)
    ok &= check(f"skewed corners: {key} -> its screen corner", near(m.pos, want, 2), f"{m.pos}")

# clicking: bending the finger drags the tip; the click must land where it pointed before
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t = 0.0
for i in range(20):                      # point, still, at the centre
    t += 1 / 30
    e.update(feat(320, 240, POINT), t)
aimed = m.pos
for i in range(3):                       # finger starts bending: tip slides 45px down, still "pointing"
    t += 1 / 30
    e.update(feat(320, 240, POINT, tip=(320, 240 + 15 * (i + 1))), t)
drifted = m.pos
for i in range(6):                       # pinched
    t += 1 / 30
    e.update(feat(320, 240, PINCH, tip=(320, 300)), t)
for i in range(3):                       # released
    t += 1 / 30
    e.update(feat(320, 240, OPEN), t)
full = 60 * (H - 1) / (0.5 * FH)  # how far an un-averaged pointer would have been dragged (60 camera px)
off = abs(m.click_positions[0][1] - aimed[1]) if m.clicks == 1 else None
ok &= check("click lands close to where the finger pointed (bend is averaged down)", m.clicks == 1 and off < 0.4 * full, f"off by {off} px, un-averaged would be {full:.0f}")

# double click: both clicks on exactly the same spot even if the finger wobbles between them
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t = 0.0
for pose, frames, tip in ((POINT, 20, (320, 240)), (PINCH, 5, (320, 290)), (POINT, 5, (326, 236)), (PINCH, 5, (322, 290)), (OPEN, 4, (320, 240))):
    for i in range(frames):
        t += 1 / 30
        e.update(feat(320, 240, pose, tip=tip), t)
ok &= check("double pinch = two clicks on the same spot", m.clicks == 2 and m.click_positions[0] == m.click_positions[1], f"{m.click_positions}")

m, s, _ = run([(POINT, 1.0, 100, 50)], scroll_only=True)
ok &= check("scroll-only: pointing does not move pointer", m.pos is None and m.moved == [0, 0])
m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.2, 0, 0), (OPEN, 0.3, 0, 0)], scroll_only=True)
ok &= check("scroll-only: quick pinch does not click", m.clicks == 0)

m, s, _ = run([(POINT, 1.0, 100, 0)], relative=True)
ok &= check("--relative still works trackpad-style", m.moved[0] > 400 and abs(m.moved[1]) < 5 and m.pos is None, f"{m.moved}")

# ---------------- no hand -> back to the centre ----------------
R = hm.RECENTER_SECONDS
m, s, _ = run([(POINT, 1.0, 0, 0), (GONE, R - 0.5, 0, 0)], start=(200.0, 150.0))
left_at = m.pos
ok &= check("no hand, not long enough yet: pointer stays", left_at != CENTRE and m.moves_to == 1, f"{m.pos}")

m, s, _ = run([(POINT, 1.0, 0, 0), (GONE, R + 0.5, 0, 0)], start=(200.0, 150.0))
ok &= check("no hand for a while: pointer returns to the centre", m.pos == CENTRE and m.moves_to == 2, f"{m.pos} moves={m.moves_to}")

m, s, _ = run([(POINT, 1.0, 0, 0), (GONE, R + 0.5, 0, 0), (GONE, 5, 0, 0)], start=(200.0, 150.0))
ok &= check("recentres once, not repeatedly", m.moves_to == 2, f"moves={m.moves_to}")

m, s, _ = run([(POINT, 1.0, 0, 0), (GONE, 1.0, 0, 0), (OPEN, 0.5, 0, 0), (GONE, R - 1.0, 0, 0)], start=(200.0, 150.0))
ok &= check("hand coming back restarts the wait", m.pos == left_at, f"{m.pos}")

# the real mouse moved the pointer while the hand was away -> leave it alone
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t = 0.0
for i in range(30):
    t += 1 / 30
    e.update(feat(200, 150, POINT), t)
for i in range(int((R + 1) * 30)):
    t += 1 / 30
    if i == 20:
        m.pos = (1234, 567)  # user grabbed the real mouse
    e.no_hand(t)
ok &= check("real mouse used meanwhile: pointer is NOT recentred", m.pos == (1234, 567) and m.moves_to == 1, f"{m.pos}")

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 1.0, 0, 0), (GONE, R + 1, 0, 0)])
ok &= check("only scrolled (finger never moved the pointer): no recentring", m.pos is None and m.moves_to == 0)

m, s, _ = run([(POINT, 1.0, 0, 0), (OPEN, R + 1, 0, 0)], start=(200.0, 150.0))
ok &= check("hand still in view (open): no recentring", m.pos == left_at)

# ---------------- noise / loss ----------------
m, s, _ = run([(OPEN, 0.5, 0, 0)])
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH))
t = 0.0
for i in range(30):
    t += 1 / 30
    e.update(feat(320, 240, PINCH if i == 15 else OPEN), t)
ok &= check("single noisy pinch frame is ignored", m.clicks == 0 and m.wheel_total == 0)

m, s, _ = run([(PINCH, 0.2, 0, 0), (GONE, 1.0, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("hand lost during pinch does not click", m.clicks == 0)

# ---------------- four-corner calibration ----------------
def calibrate(visits, move_time=0.6, start_wait=None):
    """visits: list of ((x, y) fractions, seconds held). Finger glides between them."""
    t = 100.0
    c = hm.CornerCalibration(t)
    steps_seen = []
    wait = hm.CALIB_READY_SECONDS + 0.2 if start_wait is None else start_wait
    pos = (0.5, 0.5)

    def frame(p, pose=POINT):
        nonlocal t
        t += 1 / 30
        before = c.step
        label = c.update(feat(p[0] * FW, p[1] * FH, pose) if p else None, FW, FH, t)
        if c.step != before:
            steps_seen.append(before)
        return label

    labels = []
    for _ in range(int(wait * 30)):
        labels.append(frame(pos))
    for target, hold in visits:
        n = int(move_time * 30)
        for i in range(n):
            f = (i + 1) / n
            frame((pos[0] + (target[0] - pos[0]) * f, pos[1] + (target[1] - pos[1]) * f))
        pos = target
        for _ in range(int(hold * 30)):
            frame(pos)
            if c.done:
                break
        if c.done:
            break
    return c, labels, frame


TR, TL, BR, BL = (0.85, 0.15), (0.15, 0.15), (0.85, 0.80), (0.15, 0.80)

c, labels, _ = calibrate([(TR, 1.4), (TL, 1.4), (BR, 1.4), (BL, 1.4)])
ok &= check("calibration counts down first", labels[0].startswith("GET READY") and labels[-1] == "CALIBRATING", f"{labels[0]} .. {labels[-1]}")
good = c.done and c.result is not None and not c.error
ok &= check("calibration: four held corners -> done", good, f"done={c.done} err={c.error!r}")
if good:
    raw = {"tr": TR, "tl": TL, "br": BR, "bl": BL}
    close = all(near(c.result[k], hm.inset_corners(raw, hm.CALIB_INSET)[k], 0.01) for k in raw)
    ok &= check("calibration: result is those corners (slightly inset), asked in the order TR, TL, BR, BL", close, f"{c.result}")
    m, s, _ = run([(POINT, 0.5, 0, 0)], start=(c.result["tr"][0] * FW, c.result["tr"][1] * FH), corners=c.result)
    ok &= check("calibrated top-right -> top-right pixel of the desktop", near(m.pos, (L + W - 1, T), 2), f"{m.pos}")

c, _, _ = calibrate([(TR, 0.5), (TL, 0.5), (BR, 0.5), (BL, 0.5)])
ok &= check("calibration: passing through corners without holding takes nothing", not c.done and c.step == 0, f"step={c.step}")

c, _, _ = calibrate([(TR, 6.0)])
ok &= check("calibration: staying on one corner only takes it once", c.step == 1 and not c.done, f"step={c.step}")

c, _, _ = calibrate([(TL, 1.4), (TR, 1.4), (BR, 1.4), (BL, 1.4)])  # first two swapped
ok &= check("calibration: swapped corners rejected with a reason", c.done and c.result is None and "swapped" in c.error, c.error)

c, _, frame = calibrate([(TR, 1.4)])
for _ in range(int((hm.CALIB_STEP_TIMEOUT + 1) * 30)):
    frame(None)
ok &= check("calibration: gives up if a corner never comes", c.done and c.result is None and "TOP LEFT" in c.error, c.error)

c, _, frame = calibrate([], start_wait=hm.CALIB_READY_SECONDS + 0.2)
for _ in range(60):
    frame(TR, pose=FIST)
ok &= check("calibration: a fist (no index finger) is not taken as a corner", c.step == 0 and c.hint == "show your index finger", c.hint)

with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "calibration.json"
    ok &= check("calibration file: missing -> None", hm.load_corners(f) is None)
    hm.save_corners(skew, f)
    back = hm.load_corners(f)
    ok &= check("calibration file: save + load round-trips", back is not None and all(near(back[k], skew[k], 1e-3) for k in skew), f"{back}")
    f.write_text('{"corners": {"tl": [0.8, 0.2], "tr": [0.2, 0.2], "br": [0.2, 0.8], "bl": [0.8, 0.8]}}')
    ok &= check("calibration file: nonsense corners ignored", hm.load_corners(f) is None)
    f.write_text("not json")
    ok &= check("calibration file: corrupt file ignored", hm.load_corners(f) is None)

# ---------------- steadier clicks / smaller scroll dead zone ----------------
# the pointer is an average: after a sudden finger move it glides there and arrives
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t = 0.0
for i in range(20):
    t += 1 / 30
    e.update(feat(320, 240, POINT, tip=(300, 240)), t)
x_from = m.pos[0]
trail = []
for i in range(20):
    t += 1 / 30
    e.update(feat(320, 240, POINT, tip=(340, 240)), t)
    trail.append(m.pos[0])
x_to = L + (340 / FW - 0.25) / 0.5 * (W - 1)
n_avg = round(hm.POINTER_AVERAGE_SECONDS * 30)
ok &= check("average: pointer glides (no jump) after a sudden finger move", x_from < trail[0] < trail[2] < trail[4] < x_to, f"{x_from} -> {trail[:5]} -> {x_to:.0f}")
ok &= check("average: pointer arrives once the averaging time has passed", abs(trail[n_avg + 1] - x_to) <= hm.POINTER_SLACK + 1, f"{trail[n_avg + 1]} vs {x_to:.0f}")
ok &= check("average: first step is about 1/N of the jump", abs((trail[0] - x_from) - (x_to - x_from) / n_avg) < 0.15 * (x_to - x_from), f"step={trail[0] - x_from} of {x_to - x_from:.0f}, N={n_avg}")

# tremor: fingertip jitters +-0.4 camera px around a point -> pointer does not move at all
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t = 0.0
for i in range(90):
    t += 1 / 30
    j = 0.4 * (1 if i % 2 else -1)
    e.update(feat(320, 240, POINT, tip=(300 + j, 200 - j)), t)
    if i == 15:
        settled, spots = m.pos, []  # the first moments, while the average fills up, do not count
    elif i > 15:
        spots.append(m.pos)
wobble = max(max(abs(q[0] - settled[0]), abs(q[1] - settled[1])) for q in spots)
raw = 0.8 * (W - 1) / (0.5 * FW)  # what the un-averaged tremor would be, in screen pixels
ok &= check("finger tremor barely moves the pointer", wobble <= 1, f"pointer wobble {wobble} px (finger tremor = {raw:.0f} px on screen)")

# screen edges are still reachable with the rope smoothing
m, s, _ = run([(POINT, 0.5, 0, 0), (POINT, 1.0, 200, 0), (POINT, 0.5, 0, 0)], start=(300.0, 240.0))
ok &= check("right edge of the desktop is reachable", m.pos[0] == L + W - 1, f"{m.pos}")

# scrolling starts after a small movement and at a useful speed
m, s, _ = run([(PINCH, 0.2, 0, 0), (PINCH, 0.1, 0, -150), (PINCH, 1.0, 0, 0)])
ok &= check("scroll starts after moving 0.15 hand lengths, at >= 1 notch/s", m.wheel_total <= -120, f"wheel={m.wheel_total}")
m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.1, 0, 50), (PINCH, 0.1, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("quick pinch with a little hand wobble is still a click, not a scroll", m.clicks == 1 and m.wheel_total == 0, f"clicks={m.clicks} wheel={m.wheel_total}")

# ---------------- right click ----------------
m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.6, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("pinch held 0.6 s (too long for a click, too short for right click) = nothing", m.clicks == 0 and m.right_clicks == 0 and m.wheel_total == 0)

m, s, e = run([(POINT, 0.7, 0, 0), (PINCH, 1.0, 0, 0)])
ok &= check("right click happens at the pointer, while still holding", m.right_clicks == 1 and m.events[-1][0] == "right" and near(m.events[-1][1], centre_f, 2), f"{m.events}")

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 1.0, 0, 0), (PINCH, 0.3, 0, -300), (PINCH, 0.5, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("after a right click, moving the same pinch does not scroll or click", m.right_clicks == 1 and m.wheel_total == 0 and m.clicks == 0, f"wheel={m.wheel_total}")

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 2.0, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("a scroll held for a long time never right-clicks", m.right_clicks == 0 and m.wheel_total < -300)

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 0.3, 0, 200), (PINCH, 2.0, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("scroll, come back to the start and rest there: still no right click", m.right_clicks == 0)

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 1.2, 0, 0), (OPEN, 0.3, 0, 0)], scroll_only=True)
ok &= check("scroll-only: long pinch does not right-click", m.right_clicks == 0 and m.clicks == 0)

prog = []
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t = 0.0
for i in range(18):
    t += 1 / 30
    e.update(feat(320, 240, PINCH), t)
    prog.append(e.hold_progress)
ok &= check("preview ring fills up while the pinch is held", 0 < prog[5] < prog[10] < prog[15] <= 1.0, f"{[round(p, 2) for p in prog[5::5]]}")

# ---------------- drag: quick pinch, then pinch again and hold ----------------
def drag_run(gap=0.15, hold=0.6, move=(120, 60), move_time=0.5, end="open", **kw):
    """point -> tap -> gap -> pinch and hold -> move -> hold -> (release)."""
    steps = [(POINT, 0.7, 0, 0), (PINCH, 0.15, 0, 0), (RELAX, gap, 0, 0), (PINCH, hold, 0, 0),
             (PINCH, move_time, move[0] / move_time, move[1] / move_time), (PINCH, 0.6, 0, 0)]
    if end != "none":
        steps.append((OPEN if end == "open" else GONE, 0.5, 0, 0))
    return run(steps, **kw)

m, s, _ = drag_run()
kinds = [k for k, _ in m.events]
ok &= check("drag: click, then button down ... up (and nothing else)", kinds == ["click", "down", "up"] and m.wheel_total == 0 and m.right_clicks == 0, f"{kinds}")
if kinds == ["click", "down", "up"]:
    (_, p_click), (_, p_down), (_, p_up) = m.events
    ok &= check("drag: button goes down exactly where the click was", p_down == p_click, f"{p_click} {p_down}")
    want = (p_down[0] + 120 / FW / 0.5 * (W - 1), p_down[1] + 60 / FH / 0.5 * (H - 1))
    ok &= check("drag: pointer moved by as much as the hand, then dropped there", near(p_up, want, 8), f"{p_up} vs {want}")
    ok &= check("drag: button is up afterwards", m.down is False)

# the button must not go down within Windows' double-click time of the first click
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t, times = 0.0, {}
for pose, frames in ((POINT, 20), (PINCH, 4), (OPEN, 3), (PINCH, 40)):
    for i in range(frames):
        t += 1 / 30
        before = len(m.events)
        e.update(feat(320, 240, pose), t)
        for k, _ in m.events[before:]:
            times[k] = t
ok &= check("drag: button down comes later than the double-click time after the click",
            "down" in times and times["down"] - times["click"] > 0.5, f"{times.get('down', 0) - times.get('click', 0):.2f}s")

m, s, _ = run([(POINT, 0.7, 0, 0), (PINCH, 0.15, 0, 0), (OPEN, 0.15, 0, 0), (PINCH, 0.15, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("two quick pinches = two clicks, never a drag", [k for k, _ in m.events] == ["click", "click"], f"{m.events}")

m, s, _ = drag_run(gap=1.0, hold=1.0, move=(0, 0))
ok &= check("second pinch that comes late is a normal pinch (right click), not a drag", [k for k, _ in m.events] == ["click", "right"], f"{[k for k, _ in m.events]}")

m, s, _ = run([(POINT, 0.7, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 0.6, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("plain pinch + move is still a scroll, not a drag", m.wheel_total < -100 and m.events == [], f"{m.events}")

m, s, _ = drag_run(end="gone")
ok &= check("hand disappears during a drag: button is released", m.down is False and [k for k, _ in m.events] == ["click", "down", "up"], f"{[k for k, _ in m.events]}")

m, s, e = drag_run(end="none")
held_down = m.down
e.reset()
ok &= check("pause / quit during a drag: button is released", held_down is True and m.down is False)

m, s, _ = drag_run(scroll_only=True)
ok &= check("scroll-only: no click, no drag", m.events == [] , f"{m.events}")

# ---------------- open hand parks the pointer ----------------
m, s, _ = run([(POINT, 1.0, 0, 0), (OPEN, 0.5, 0, 0), (GONE, R + 2, 0, 0)], start=(200.0, 150.0))
ok &= check("open hand, then hand away: pointer stays (no recentring)", m.pos == left_at and m.moves_to == 1, f"{m.pos}")

m, s, _ = run([(POINT, 1.0, 0, 0), (OPEN, 0.5, 0, 0), (POINT, 0.5, 100, 0), (GONE, R + 2, 0, 0)], start=(200.0, 150.0))
ok &= check("pointing again after an open hand re-arms the recentring", m.pos == CENTRE, f"{m.pos}")

m, s, _ = run([(POINT, 1.0, 0, 0), (FIST, 0.5, 0, 0), (GONE, R + 2, 0, 0)], start=(200.0, 150.0))
ok &= check("closed hand, then hand away: pointer still recentres", m.pos == CENTRE, f"{m.pos}")

m, s, _ = run([(POINT, 1.0, 0, 0), (OPEN, 0.5, 0, 0)], start=(200.0, 150.0))
ok &= check("open hand is shown as its own state", s[-1] == "OPEN HAND", s[-1])

# ---------------- open hand switches gestures off and on ----------------
HOLD = hm.OPEN_HAND_HOLD_SECONDS
PAUSE = [(OPEN, HOLD + 0.4, 0, 0)]            # open hand long enough to switch
CLOSE = [(RELAX, 0.3, 0, 0)]                  # stop showing the open hand

m, s, e = run([(POINT, 0.5, 0, 0), (OPEN, HOLD - 0.2, 0, 0), (POINT, 0.3, 0, 0)])
ok &= check("a brief open hand does not switch gestures off", e.gestures_paused is False and "GESTURES PAUSED" not in s)

m, s, e = run([(POINT, 0.5, 0, 0)] + PAUSE)
ok &= check("open hand held: gestures are off and the state says so", e.gestures_paused is True and s[-1] == "GESTURES PAUSED", s[-1])
ok &= check("the message is the one asked for", hm.PAUSED_MESSAGE == "Gestures paused (open hand to resume)")

m, s, e = run([(POINT, 0.5, 0, 0)] + PAUSE + [(PINCH, 0.15, 0, 0), (RELAX, 0.3, 0, 0),     # click attempt
                                               (PINCH, 0.3, 0, -200), (PINCH, 0.8, 0, 0), (RELAX, 0.3, 0, 0),  # scroll attempt
                                               (PINCH, 1.2, 0, 0), (RELAX, 0.3, 0, 0),        # right-click attempt
                                               (PINCH, 0.15, 0, 0), (RELAX, 0.15, 0, 0), (PINCH, 1.0, 0, 0), (RELAX, 0.3, 0, 0),  # drag attempt
                                               (POINT, 1.0, 150, 80)])                        # pointer attempt
ok &= check("while off: no click, scroll, right click, drag or pointer movement",
            m.events == [] and m.wheel_total == 0 and m.moves_to == 1 and set(s[-90:]) == {"GESTURES PAUSED"}, f"events={m.events} wheel={m.wheel_total} moves={m.moves_to}")

m, s, e = run([(POINT, 0.5, 0, 0)] + PAUSE + CLOSE + PAUSE + CLOSE + [(PINCH, 0.15, 0, 0), (RELAX, 0.3, 0, 0)])
ok &= check("open hand again: gestures are back on and a pinch clicks", e.gestures_paused is False and m.clicks == 1, f"paused={e.gestures_paused} clicks={m.clicks}")

m, s, e = run([(OPEN, 6.0, 0, 0)])
ok &= check("keeping the hand open switches only once (does not flip back)", e.gestures_paused is True)

m, s, e = run(PAUSE + [(GONE, 3.0, 0, 0), (POINT, 1.0, 100, 0), (PINCH, 0.15, 0, 0), (RELAX, 0.3, 0, 0)])
ok &= check("hand goes away and comes back: still off, and the message stays while away",
            e.gestures_paused is True and m.events == [] and m.pos is None and s[int((HOLD + 0.4) * 30) + 30] == "GESTURES PAUSED", f"{m.events}")

m, s, e = run(PAUSE + [(GONE, 2.0, 0, 0)] + PAUSE)
ok &= check("hand away, then open hand shown again: back on", e.gestures_paused is False)

m, s, e = run([(POINT, 1.0, 0, 0)] + PAUSE + [(GONE, R + 2, 0, 0)], start=(200.0, 150.0))
ok &= check("switched off: pointer stays where it was, no recentring", m.pos == left_at and m.moves_to == 1, f"{m.pos}")

prog = []
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t = 0.0
for i in range(14):
    t += 1 / 30
    e.update(feat(320, 240, OPEN), t)
    prog.append(e.hold_progress)
ok &= check("ring fills while the open hand is held", prog[2] == 0 and 0 < prog[6] < prog[10] < prog[13] < 1, f"{[round(p, 2) for p in prog[2::4]]}")

m, s, e = run([(PINCH, 0.3, 0, -200), (PINCH, 0.5, 0, 0), (OPEN, HOLD + 0.4, 0, 0)])
ok &= check("opening the hand right after scrolling also works as the switch", e.gestures_paused is True and m.wheel_total < 0)

# the same gestures DO act when gestures are on (so the "while off" test above means something)
m, s, e = run([(POINT, 0.5, 0, 0), (PINCH, 0.15, 0, 0), (RELAX, 1.0, 0, 0),
               (PINCH, 0.3, 0, -200), (PINCH, 0.8, 0, 0), (RELAX, 1.0, 0, 0),
               (PINCH, 1.2, 0, 0), (RELAX, 0.3, 0, 0)])
ok &= check("control: with gestures on, those same movements click, scroll and right-click",
            m.clicks == 1 and m.wheel_total < 0 and m.right_clicks == 1, f"clicks={m.clicks} wheel={m.wheel_total} right={m.right_clicks}")

# the switch happens one second after the hand opens
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t, t_open, when = 0.0, None, None
for i in range(15):
    t += 1 / 30
    e.update(feat(320, 240, RELAX), t)
for i in range(60):
    t += 1 / 30
    if t_open is None:
        t_open = t
    e.update(feat(320, 240, OPEN), t)
    if e.gestures_paused and when is None:
        when = t - t_open
ok &= check("gestures switch off 1 second after the hand opens", hm.OPEN_HAND_HOLD_SECONDS == 1.0 and when is not None and abs(when - 1.0) <= 0.04, f"after {when:.2f} s")

sys.exit(0 if ok else 1)
