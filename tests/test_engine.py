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
PINCH = dict(pinch=0.12, pinch2=0.9, index=0.72, middle=0.9, ring=0.9, pinky=0.9)     # thumb + index: click / scroll
GRAB = dict(pinch=0.12, pinch2=0.12, index=0.72, middle=0.72, ring=0.85, pinky=0.9)   # thumb + index + middle finger: drag
MIDDLE = dict(pinch=0.9, pinch2=0.12, index=0.92, middle=0.72, ring=0.85, pinky=0.9)  # thumb + middle finger only: nothing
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
# The pointer trails the finger by at most the steady zone (it is on a short
# leash), so positions are compared with that much tolerance.
STEADY = hm.GestureEngine(FakeMouse(), (FW, FH), corners=CORNERS)._steady_zone(
    hm.Features(palm_x=320, palm_y=240, tip_x=320, tip_y=240, scale=100.0, pinch=0.9, index=0.97, middle=0.45, ring=0.45, pinky=0.5))
CENTRE = (L + (W - 1) // 2, T + (H - 1) // 2)

# ---------------- scrolling / clicking ----------------
m, s, _ = run([(OPEN, 1, 60, 60)])
ok &= check("open hand moving does nothing", m.clicks == 0 and m.wheel_total == 0 and m.pos is None and m.moved == [0, 0])

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.2, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("quick pinch = one click, no scroll", m.clicks == 1 and m.wheel_total == 0, f"clicks={m.clicks}")

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 1.2, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("pinch held still 1.2 s = one right click, no left click, no scroll", m.right_clicks == 1 and m.clicks == 0 and m.wheel_total == 0, f"right={m.right_clicks}")

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 1.0, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("pinch + hand up = scroll down, no click, no drag", m.wheel_total < -300 and m.events == [] and m.pos is None, f"wheel={m.wheel_total} {m.events}")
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

m, s, _ = run([(OPEN, 0.3, 0, 0), (MIDDLE, 0.2, 0, 0), (OPEN, 0.3, 0, 0), (MIDDLE, 0.5, 0, -200), (MIDDLE, 1.0, 150, 0), (OPEN, 0.3, 0, 0)])
ok &= check("thumb + middle finger only (index open) does nothing: quick, held or moved", m.events == [] and m.wheel_total == 0, f"{m.events} wheel={m.wheel_total}")

# pointing does not care about the middle finger: it may wait next to the index, ready to pinch
TWO = dict(POINT, middle=0.95)
m, s, _ = run([(TWO, 0.5, 0, 0), (TWO, 1.0, 100, 50)])
m2, s2, _ = run([(POINT, 0.5, 0, 0), (POINT, 1.0, 100, 50)])
ok &= check("index and middle finger out, ring and little finger curled: the pointer moves, same as with the index alone",
            s[-1] == "MOVE" and "IDLE" not in s[5:] and m.pos is not None and m.pos == m2.pos, f"{s[-1]} {m.pos} vs {m2.pos}")
m, s, _ = run([(POINT, 0.5, 60, 0), (TWO, 0.5, 60, 0), (dict(POINT, middle=0.7), 0.5, 60, 0), (POINT, 0.5, 60, 0)])
ok &= check("middle finger straightening and curling while pointing never interrupts it", set(s[5:]) == {"MOVE"}, f"{set(s[5:])}")
m, s, _ = run([(OPEN, 0.3, 0, 0), (TWO, 0.5, 0, 0), (dict(PINCH, middle=0.95), 0.2, 0, 0), (TWO, 0.4, 0, 0)])
ok &= check("...and a pinch from that pose is still one click", [k for k, _ in m.events] == ["click"], f"{m.events}")
# no pose is needed at all: the pointer follows the hand whenever it is in view
for name, pose in (("a relaxed hand", RELAX), ("three fingers out", dict(OPEN, pinky=0.6)),
                   ("all fingers half curled", dict(RELAX, index=0.55, middle=0.55, ring=0.55, pinky=0.55))):
    m, s, _ = run([(pose, 0.5, 0, 0), (pose, 1.0, 100, 50)])
    ok &= check(f"{name}: the pointer follows, exactly as when pointing", set(s) == {"MOVE"} and m.pos is not None and m.pos == m2.pos, f"{set(s)} {m.pos} vs {m2.pos}")
m, s, _ = run([(RELAX, 0.4, 60, 0), (POINT, 0.4, 60, 0), (TWO, 0.4, 60, 0), (dict(OPEN, pinky=0.6), 0.4, 60, 0), (RELAX, 0.4, 60, 0)])
ok &= check("changing the shape of the hand while moving never interrupts the pointer", set(s) == {"MOVE"}, f"{set(s)}")
m, s, _ = run([(POINT, 0.5, 0, 0), (FIST, 1.0, 100, 50)])
held = run([(POINT, 0.5, 0, 0)])[0].pos
ok &= check("a fist (thumb on the fingers) holds the pointer where it is, and does nothing else", m.pos == held and m.events == [] and m.wheel_total == 0, f"{m.pos} {m.events}")
states = set()
for steps in ([(RELAX, 0.5, 50, 0), (PINCH, 0.15, 0, 0), (RELAX, 0.5, 0, 0), (FIST, 0.5, 0, 0), (GONE, 0.2, 0, 0), (RELAX, 0.3, 0, 0)],
              [(POINT, 0.5, 0, 0), (GRAB, 0.5, 100, 0), (RELAX, 0.5, 0, 0), (PINCH, 0.4, 0, -200), (RELAX, 0.5, 0, 0)]):
    states |= set(run(steps)[1])
ok &= check("there is no IDLE any more: not shown, not known to the status bar",
            not states & {"IDLE", "READY"} and "IDLE" not in hm.STATUS_TEXT and "IDLE" not in hm.STATE_COLORS, f"{states}")
m, s, _ = run([(RELAX, 1.0, 100, 50)], scroll_only=True)
ok &= check("scroll-only: a hand in view shows READY and does not move the pointer", set(s) == {"READY"} and m.pos is None, f"{set(s)} {m.pos}")

# the middle finger curled into the palm next to the thumb is not part of a three-finger pinch
CURLED = dict(POINT, pinch2=0.15)
m, s, _ = run([(CURLED, 0.5, 0, 0), (CURLED, 1.0, 0, -100)])
ok &= check("pointing with the thumb resting by the curled middle finger still moves the pointer",
            m.wheel_total == 0 and m.events == [] and s[-1] == "MOVE" and m.pos is not None, f"{s[-1]} {m.events}")
TUCKED = dict(PINCH, pinch2=0.15, middle=0.30)
m, s, _ = run([(OPEN, 0.3, 0, 0), (TUCKED, 0.2, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("index pinch with the middle finger curled next to the thumb: a click, not a drag", [k for k, _ in m.events] == ["click"], f"{m.events}")
m, s, _ = run([(OPEN, 0.3, 0, 0), (TUCKED, 0.3, 0, -200), (TUCKED, 0.6, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("...and moved, it scrolls", m.events == [] and m.wheel_total < -100, f"{m.events} wheel={m.wheel_total}")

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
ok &= check("moving right moves the pointer right, proportionally", near(m.pos, (expect_x, centre_f[1]), 12 + STEADY), f"{m.pos}")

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
ok &= check("average: pointer arrives once the averaging time has passed", abs(trail[n_avg + 1] - x_to) <= STEADY + 1, f"{trail[n_avg + 1]} vs {x_to:.0f}")
ok &= check("average: first step is about 1/N of the jump", abs((trail[0] - x_from) - (x_to - x_from) / n_avg) < 0.15 * (x_to - x_from), f"step={trail[0] - x_from} of {x_to - x_from:.0f}, N={n_avg}")

# tremor: fingertip jitters +-0.4 camera px around a point -> pointer does not move at all
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t = 0.0
for i in range(90):
    t += 1 / 30
    j = 0.4 * (1 if i % 2 else -1)
    e.update(feat(320, 240, POINT, tip=(300 + j, 200 - j)), t)
    if i == 45:
        settled, spots = m.pos, []  # the first moments, while the pointer glides into place, do not count
    elif i > 45:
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
ok &= check("quick pinch with a little hand wobble is still a click, not a scroll", [k for k, _ in m.events] == ["click"] and m.wheel_total == 0, f"{m.events}")

# ---------------- right click ----------------
m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.6, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("pinch held 0.6 s (too long for a click, too short for right click) = nothing", m.clicks == 0 and m.right_clicks == 0 and m.wheel_total == 0)

m, s, e = run([(POINT, 0.7, 0, 0), (PINCH, 1.0, 0, 0)])
ok &= check("right click happens at the pointer, while still holding", m.right_clicks == 1 and m.events[-1][0] == "right" and near(m.events[-1][1], centre_f, 2), f"{m.events}")

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 1.0, 0, 0), (PINCH, 0.3, 0, -300), (PINCH, 0.5, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("after a right click, moving the same pinch does not drag, scroll or click", [k for k, _ in m.events] == ["right"] and m.wheel_total == 0, f"{m.events}")

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 2.0, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("a scroll held for a long time never right-clicks", m.right_clicks == 0 and m.wheel_total < -300)

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 0.3, 0, 200), (PINCH, 2.0, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("scroll, come back to the start and rest there: still no right click", m.right_clicks == 0)

m, s, _ = run([(OPEN, 0.3, 0, 0), (GRAB, 0.3, 0, -200), (GRAB, 2.0, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("a drag held still for a long time never right-clicks or scrolls", [k for k, _ in m.events] == ["down", "up"], f"{m.events}")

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

# ---------------- drag: thumb, index and middle finger closed together ----------------
kinds = lambda mouse: [k for k, _ in mouse.events]


def drag_run(still=0.2, move=(120, 60), move_time=0.5, end="open", **kw):
    """point -> three-finger pinch -> move -> hold -> (release)."""
    steps = [(POINT, 0.7, 0, 0), (GRAB, still, 0, 0),
             (GRAB, move_time, move[0] / move_time, move[1] / move_time), (GRAB, 0.6, 0, 0)]
    if end != "none":
        steps.append((OPEN, 0.5, 0, 0) if end == "open" else (GONE, hm.DRAG_LOST_SECONDS + 0.3, 0, 0))
    return run(steps, **kw)


m, s, _ = drag_run()
ok &= check("three-finger pinch and move = drag: button down ... up, and nothing else", kinds(m) == ["down", "up"] and m.wheel_total == 0 and m.right_clicks == 0 and m.clicks == 0, f"{kinds(m)}")
if kinds(m) == ["down", "up"]:
    (_, p_down), (_, p_up) = m.events
    ok &= check("drag: the button goes down where the pointer was when the fingers closed", near(p_down, centre_f, 2), f"{p_down} vs {centre_f}")
    want = (p_down[0] + 120 / FW / 0.5 * (W - 1), p_down[1] + 60 / FH / 0.5 * (H - 1))
    ok &= check("drag: the pointer moves by as much as the hand, then drops there", near(p_up, want, 8 + STEADY), f"{p_up} vs {want}")
    ok &= check("drag: button is up afterwards", m.down is False)
ok &= check("drag: shown as DRAG", "DRAG" in s and "SCROLL" not in " ".join(s))

m, s, _ = drag_run(still=0.0, move=(0, -150), move_time=0.4)
ok &= check("three-finger pinch moved up or down is a drag, never a scroll", kinds(m) == ["down", "up"] and m.wheel_total == 0, f"{kinds(m)} wheel={m.wheel_total}")

m, s, _ = run([(POINT, 0.7, 0, 0), (GRAB, 0.2, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("three-finger pinch and let go without moving: button down and up on the same spot",
            kinds(m) == ["down", "up"] and near(m.events[0][1], m.events[1][1], 2), f"{m.events}")

m, s, _ = run([(POINT, 0.7, 0, 0), (PINCH, 0.15, 0, 0), (GRAB, 0.5, 200, 0), (GRAB, 0.3, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("index finger first, middle finger a moment later: a drag, and no click", kinds(m) == ["down", "up"] and m.wheel_total == 0, f"{kinds(m)}")

m, s, _ = run([(POINT, 0.7, 0, 0), (PINCH, 0.62, 0, 0), (GRAB, 0.5, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("middle finger arriving late does not turn an index pinch into a drag", kinds(m) == ["right"], f"{kinds(m)}")

m, s, _ = run([(POINT, 0.7, 0, 0), (PINCH, 0.4, 0, 0), (GRAB, 0.5, 200, 0), (GRAB, 0.3, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("middle finger arriving 0.4 s after the index finger: still a drag, no click or right click", kinds(m) == ["down", "up"], f"{kinds(m)}")

# the thumb cannot be on both fingertips at once: one of them is a finger's width further away
for name, pose in (("thumb on the index, middle fingertip a finger's width away", dict(GRAB, pinch=0.10, pinch2=0.28)),
                   ("thumb on the middle finger, index fingertip a finger's width away", dict(GRAB, pinch=0.28, pinch2=0.10)),
                   ("thumb between the two fingertips", dict(GRAB, pinch=0.20, pinch2=0.21))):
    m, s, _ = run([(POINT, 0.7, 0, 0), (pose, 0.2, 0, 0), (pose, 0.5, 100, -150), (pose, 1.0, 0, 0), (OPEN, 0.4, 0, 0)])
    ok &= check(f"three fingers together, {name}: a drag, and nothing else",
                kinds(m) == ["down", "up"] and m.wheel_total == 0 and "PINCH" not in s, f"{kinds(m)} wheel={m.wheel_total}")
m, s, _ = run([(POINT, 0.7, 0, 0), (MIDDLE, 0.3, 0, 0), (GRAB, 0.5, 100, 0), (GRAB, 0.3, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("middle finger first, index finger a moment later: a drag", kinds(m) == ["down", "up"], f"{kinds(m)}")

AWAY = dict(PINCH, pinch2=0.50)   # index pinched, middle fingertip clearly apart (more than GRAB_ON)
m, s, _ = run([(POINT, 0.7, 0, 0), (AWAY, 0.2, 0, 0), (OPEN, 0.4, 0, 0), (AWAY, 0.3, 0, -200), (AWAY, 0.5, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("index pinch with the middle fingertip half a hand length away: click and scroll, never a drag",
            kinds(m) == ["click"] and m.wheel_total < -100, f"{kinds(m)} wheel={m.wheel_total}")
# measured on the user's hand: three fingers together -> the further fingertip is at 0.13 - 0.24;
# index pinch (click / scroll) -> the middle fingertip is at 0.38 or more
RESTING = dict(PINCH, pinch2=0.39)
m, s, _ = run([(POINT, 0.7, 0, 0), (RESTING, 0.2, 0, 0), (OPEN, 0.4, 0, 0), (RESTING, 0.3, 0, -200), (RESTING, 0.5, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("index pinch with the middle fingertip resting 0.39 away (as measured): click and scroll, never a drag",
            kinds(m) == ["click"] and m.wheel_total < -100, f"{kinds(m)} wheel={m.wheel_total}")
ok &= check("the three-finger limit sits between the two measured ranges", 0.26 <= hm.GRAB_ON <= 0.36)

m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.4, 0, -200), (GRAB, 0.5, 0, -100), (PINCH, 0.3, 0, 0), (OPEN, 0.3, 0, 0)])
ok &= check("middle finger touching the thumb in the middle of a scroll changes nothing", m.events == [] and m.wheel_total < -100, f"{m.events} wheel={m.wheel_total}")

# dragging something that was just clicked must not be taken for a double click:
# the button goes down only after Windows' double-click time
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t, x, times, seen = 0.0, 320.0, {}, []
for pose, frames, vx in ((POINT, 20, 0), (PINCH, 4, 0), (OPEN, 3, 0), (GRAB, 30, 150)):
    for i in range(frames):
        t += 1 / 30
        x += vx / 30
        before = len(m.events)
        seen.append(e.update(feat(x, 240, pose), t))
        for k, _ in m.events[before:]:
            times[k] = t
ok &= check("click, then at once a three-finger pinch: the button goes down later than the double-click time after the click",
            "down" in times and times["down"] - times["click"] > 0.5 and "GRAB" in seen, f"{times.get('down', 0) - times.get('click', 0):.2f}s")

m, s, _ = run([(POINT, 0.7, 0, 0), (PINCH, 0.15, 0, 0), (OPEN, 0.15, 0, 0), (PINCH, 0.15, 0, 0), (OPEN, 0.4, 0, 0)])
ok &= check("two quick pinches = two clicks, never a drag", kinds(m) == ["click", "click"], f"{m.events}")

m, s, _ = drag_run(end="gone")
ok &= check("hand disappears during a drag: button is released", m.down is False and kinds(m) == ["down", "up"], f"{kinds(m)}")

m, s, e = drag_run(end="none")
held_down = m.down
e.reset()
ok &= check("pause / quit during a drag: button is released", held_down is True and m.down is False)

m, s, _ = drag_run(scroll_only=True)
ok &= check("scroll-only: no click, no drag", m.events == [], f"{m.events}")
m, s, _ = run([(OPEN, 0.3, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 0.6, 0, 0), (OPEN, 0.3, 0, 0)], scroll_only=True)
ok &= check("scroll-only: the index pinch still scrolls", m.wheel_total < -100 and m.events == [], f"wheel={m.wheel_total}")

# ---------------- a drag does not end by accident, and never turns into a scroll ----------------
START = [(POINT, 0.7, 0, 0), (GRAB, 0.4, 100, 0)]   # three fingers closed: dragging
APART = dict(GRAB, pinch=0.60, pinch2=0.60)   # the camera sees the fingers apart for a moment
NEARLY = dict(GRAB, pinch=0.23, pinch2=0.24)  # fingers loosened a little, still together (the most that was measured)

m, s, _ = run(START + [(GRAB, 0.3, 0, -200), (APART, 0.1, 0, -200), (GRAB, 0.5, 0, -200), (GRAB, 0.3, 0, 0)])
ok &= check("fingers seen apart for a moment while dragging: the drag goes on",
            kinds(m) == ["down"] and m.down and m.wheel_total == 0 and s[-1] == "DRAG", f"{kinds(m)} wheel={m.wheel_total} {s[-1]}")

m, s, _ = run(START + [(GRAB, 0.3, 0, -200), (GONE, 0.6, 0, -200), (GRAB, 0.5, 0, -200), (GRAB, 0.3, 0, 0)])
ok &= check("hand lost from view for 0.6 s while dragging: the drag goes on",
            kinds(m) == ["down"] and m.down and m.wheel_total == 0 and s[-1] == "DRAG", f"{kinds(m)} wheel={m.wheel_total} {s[-1]}")

m, s, _ = run(START + [(GRAB, 0.3, 0, -200), (NEARLY, 0.8, 0, -100)])
ok &= check("fingers loosened but not open: still dragging", kinds(m) == ["down"] and m.down, f"{kinds(m)}")

m, s, _ = run(START + [(GRAB, 0.3, 0, -200), (PINCH, 0.8, 0, -150), (GRAB, 0.3, 0, 0)])
ok &= check("middle finger lifted during a drag (index still on the thumb): still dragging, no scroll",
            kinds(m) == ["down"] and m.down and m.wheel_total == 0 and set(s[-30:]) == {"DRAG"}, f"{kinds(m)} wheel={m.wheel_total} {set(s[-30:])}")

m, s, _ = run(START + [(GRAB, 0.3, 0, -200), (MIDDLE, 0.8, 0, -150), (GRAB, 0.3, 0, 0)])
ok &= check("index finger lifted during a drag (middle still on the thumb): still dragging",
            kinds(m) == ["down"] and m.down and m.wheel_total == 0, f"{kinds(m)} wheel={m.wheel_total}")

m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t, x = 0.0, 320.0
def step(pose, frames, vx=0.0):
    global t, x
    for _ in range(frames):
        t += 1 / 30
        x += vx / 30
        e.update(feat(x, 240, pose), t)
for pose, frames, vx in ((POINT, 21, 0), (GRAB, 4, 0), (GRAB, 15, 100), (GRAB, 10, 0)):
    step(pose, frames, vx)
before_open = m.pos
step(RELAX, 15, 100)                # fingers open, and the hand keeps drifting while they do
up = [p for k, p in m.events if k == "up"]
ok &= check("opening the fingers drops, where the pointer was when they started to open",
            len(up) == 1 and up[0] == before_open and m.down is False, f"{up} vs {before_open}")
m2, s2, _ = run(START + [(GRAB, 0.3, 0, 0), (RELAX, hm.DRAG_RELEASE_SECONDS + 0.1, 0, 0)])
ok &= check("...and the drop comes a moment after opening", kinds(m2) == ["down", "up"], f"{kinds(m2)}")

m, s, _ = run(START + [(GRAB, 0.3, 0, -200), (GONE, hm.DRAG_LOST_SECONDS + 0.3, 0, 0)])
ok &= check("hand gone for good while dragging: the button is let go", kinds(m) == ["down", "up"] and m.down is False, f"{kinds(m)}")

m, s, _ = run(START + [(GRAB, 0.3, 0, -200), (RELAX, 0.25, 0, -200), (PINCH, 0.3, 0, -200), (PINCH, 0.5, 0, 0), (RELAX, 0.3, 0, 0)])
ok &= check("an index pinch right after a drag ended does nothing: no click, no scroll",
            kinds(m) == ["down", "up"] and m.wheel_total == 0, f"{kinds(m)} wheel={m.wheel_total}")

m, s, _ = run(START + [(GRAB, 0.3, 0, -200), (GONE, hm.DRAG_LOST_SECONDS + 0.2, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 0.4, 0, 0), (RELAX, 0.3, 0, 0)])
ok &= check("drag lost with the hand; the hand comes back with only the index pinched: no click, no scroll",
            kinds(m) == ["down", "up"] and m.wheel_total == 0, f"{kinds(m)} wheel={m.wheel_total}")

m, s, _ = run(START + [(GRAB, 0.3, 0, -200), (GONE, hm.DRAG_LOST_SECONDS + 0.2, 0, 0), (GRAB, 0.5, 0, 0)])
ok &= check("...and if it comes back with the three fingers still closed, the drag is picked up again",
            kinds(m) == ["down", "up", "down"] and m.down and m.wheel_total == 0, f"{kinds(m)}")

m, s, _ = run(START + [(GRAB, 0.3, 0, 0), (RELAX, 1.2, 0, 0), (PINCH, 0.15, 0, 0), (RELAX, 1.0, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 0.5, 0, 0), (RELAX, 0.3, 0, 0)])
ok &= check("later on, the index pinch clicks and scrolls again as usual", kinds(m) == ["down", "up", "click"] and m.wheel_total < 0, f"{kinds(m)} wheel={m.wheel_total}")

# ---------------- a scroll does not end by accident ----------------
SCROLLING = [(RELAX, 0.3, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 0.3, 0, 0)]   # pinched, hand moved up: scrolling
n0 = int(0.9 * 30) + 2                                                        # pictures until it scrolls for sure
plain, s, _ = run(SCROLLING + [(PINCH, 0.6, 0, 0)])

m, s, _ = run(SCROLLING + [(dict(PINCH, pinch=0.60), 0.1, 0, 0), (PINCH, 0.5, 0, 0)])
ok &= check("fingers seen apart for a moment while scrolling: the scroll goes on",
            all(x.startswith("SCROLL") for x in s[n0:]) and m.events == [] and m.wheel_total < 0.7 * plain.wheel_total,
            f"{set(s[n0:])} wheel={m.wheel_total} (uninterrupted {plain.wheel_total})")

m, s, _ = run(SCROLLING + [(dict(PINCH, pinch=0.23), 0.6, 0, 0)])
ok &= check("fingers loosened but still together (0.23, the most that was measured): still scrolling", set(s[n0:]) == {"SCROLL UP"} or set(s[n0:]) == {"SCROLL DOWN"}, f"{set(s[n0:])}")

m, s, _ = run(SCROLLING + [(GONE, 0.5, 0, 0), (PINCH, 0.5, 0, 0)])
back = s[-12:]
ok &= check("hand lost from view for 0.5 s while scrolling: the scroll goes on from the same place",
            all(x.startswith("SCROLL ") for x in back) and m.events == [] and m.wheel_total < 0.7 * plain.wheel_total, f"{set(back)} wheel={m.wheel_total}")

m, s, _ = run(SCROLLING + [(GONE, hm.SCROLL_LOST_SECONDS + 0.3, 0, 0), (PINCH, 0.5, 0, 0)])
ok &= check("hand gone for longer: the scroll is over, a pinch after that starts afresh", s[-1] == "PINCH" or s[-1] == "RIGHT CLICK", s[-1])

a, _, _ = run(SCROLLING)
m, s, _ = run(SCROLLING + [(RELAX, 0.6, 0, -200)])
ok &= check("opening the fingers stops the page at once (the hand may keep moving), and it ends a moment later",
            abs(m.wheel_total - a.wheel_total) <= hm.WHEEL_QUANTUM and s[-1] == "MOVE" and m.events == []
            and "MOVE" in s[n0 - 2:n0 + int((hm.SCROLL_RELEASE_SECONDS + 0.15) * 30)], f"wheel={m.wheel_total} vs {a.wheel_total} {s[-1]}")

m, s, _ = run(SCROLLING + [(RELAX, 0.6, 0, 0), (PINCH, 0.15, 0, 0), (RELAX, 0.3, 0, 0)])
ok &= check("after a scroll, a quick pinch is a click as usual", [k for k, _ in m.events] == ["click"], f"{m.events}")

# "opening the fingers a bit" ends it (measured: 0.25 - 0.40 while the user expected the scroll to be over)
for gap in (0.26, 0.30, 0.40):
    BIT = dict(PINCH, pinch=gap)
    a, _, _ = run(SCROLLING)
    m, s, _ = run(SCROLLING + [(BIT, 1.5, 0, -100)])
    late = s[n0 + int((hm.SCROLL_RELEASE_SECONDS + 0.15) * 30):]
    ok &= check(f"fingers opened a bit (gap {gap}) and kept there, hand still moving: the page stops at once and the scroll is over",
                abs(m.wheel_total - a.wheel_total) <= hm.WHEEL_QUANTUM and not any(x.startswith("SCROLL") for x in late) and m.events == [],
                f"wheel={m.wheel_total} vs {a.wheel_total} {set(late)}")
m, s, _ = run(SCROLLING + [(dict(PINCH, pinch=0.30), 0.4, 0, 0), (PINCH, 0.3, 0, -200), (PINCH, 0.4, 0, 0), (RELAX, 0.4, 0, 0)])
ok &= check("...and closing them again starts a new scroll from there", m.wheel_total < 1.3 * a.wheel_total and m.events == [], f"wheel={m.wheel_total} vs {a.wheel_total}")
m, s, _ = run(SCROLLING + [(dict(PINCH, pinch=0.30), 0.3, 0, 0), (PINCH, 0.1, 0, 0), (dict(PINCH, pinch=0.36), 0.4, 0, 0), (RELAX, 0.3, 0, 0)])
ok &= check("fingers hovering half open after a scroll and touching again for a moment: no click", m.events == [], f"{m.events}")
for gap in (0.30, 0.40):
    HALF = dict(GRAB, pinch=gap, pinch2=gap + 0.05)
    m, s, _ = run(START + [(GRAB, 0.3, 0, 0), (HALF, 1.0, 100, 0)])
    ok &= check(f"dragging, fingers opened a bit (gap {gap}) and kept there: the drag is dropped", kinds(m) == ["down", "up"] and m.down is False, f"{kinds(m)}")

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
                                               (GRAB, 0.5, 150, 0), (GRAB, 0.5, 0, 0), (RELAX, 0.3, 0, 0),  # drag attempt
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

# ---------------- less delay ----------------
def follow(speed, seconds=0.7, fast=None):
    """Finger rests, travels right at `speed` hand lengths per second, stops.
    Returns (how far behind the pointer is at the end of the move in seconds,
             how long after the stop it takes to arrive)."""
    keep = hm.POINTER_FAST_SECONDS
    if fast is not None:
        hm.POINTER_FAST_SECONDS = fast
    try:
        m = FakeMouse()
        e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
        t, x = 0.0, 200.0
        to_screen = lambda cx: L + (cx / FW - 0.25) / 0.5 * (W - 1)
        for _ in range(30):
            t += 1 / 30
            e.update(feat(320, 240, POINT, tip=(x, 240)), t)
        for _ in range(int(seconds * 30)):
            t += 1 / 30
            x += speed * 100 / 30
            e.update(feat(320, 240, POINT, tip=(x, 240)), t)
        behind = (to_screen(x) - m.pos[0]) / (speed * 100 / 320 * (W - 1))
        arrive = None
        for i in range(30):
            t += 1 / 30
            e.update(feat(320, 240, POINT, tip=(x, 240)), t)
            if arrive is None and abs(to_screen(x) - m.pos[0]) <= STEADY + 12:
                arrive = (i + 1) / 30
        return behind, arrive
    finally:
        hm.POINTER_FAST_SECONDS = keep

old_behind, old_arrive = follow(2.0, fast=hm.POINTER_AVERAGE_SECONDS)   # the fixed average, as it was
new_behind, new_arrive = follow(2.0)
ok &= check("travelling: the pointer trails the finger by much less than with the full average",
            new_behind < 0.07 and old_behind > 2 * new_behind, f"{new_behind * 1000:.0f} ms behind (was {old_behind * 1000:.0f} ms)")
ok &= check("travelling: after the finger stops the pointer is there within 0.1 s",
            new_arrive is not None and new_arrive <= 0.1 < old_arrive, f"{new_arrive * 1000:.0f} ms (was {old_arrive * 1000:.0f} ms)")
slow_behind, slow_arrive = follow(0.3, seconds=1.5)
ok &= check("moving slowly but steadily: the pointer is right behind the finger too, and there at once when it stops",
            slow_behind < 0.11 and slow_arrive is not None and slow_arrive <= 0.1, f"{slow_behind * 1000:.0f} ms behind, arrives after {slow_arrive}")
keep_directed = hm.POINTER_DIRECTED_SECONDS
hm.POINTER_DIRECTED_SECONDS = 0
trail_behind, _ = follow(0.3, seconds=1.5)
hm.POINTER_DIRECTED_SECONDS = keep_directed
ok &= check("...which it was not while the steady zone held it back all the way", trail_behind > 1.5 * slow_behind, f"{trail_behind * 1000:.0f} ms behind then")

# after travelling, the steadiness comes back: tremor does not move the pointer
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t, x = 0.0, 200.0
for i in range(20):
    t += 1 / 30
    x += 2.0 * 100 / 30
    e.update(feat(320, 240, POINT, tip=(x, 240)), t)
spots = []
for i in range(60):
    t += 1 / 30
    j = 0.4 * (1 if i % 2 else -1)
    e.update(feat(320, 240, POINT, tip=(x + j, 240 - j)), t)
    if i >= 15:
        spots.append(m.pos)
wobble = max(max(abs(q[0] - spots[0][0]), abs(q[1] - spots[0][1])) for q in spots)
ok &= check("half a second after travelling the pointer is rock steady again", wobble <= 1 and abs(e.avg_window - hm.POINTER_AVERAGE_SECONDS) < 1e-6, f"wobble {wobble} px, average {e.avg_window:.2f} s")

def click_after_travel(closing):
    """Travel, stop for 0.2 s, then bend the finger to pinch (tip slides 45 px).
    `closing`: thumb and index come together during the bend, as they really do."""
    m = FakeMouse()
    e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
    t, x = 0.0, 200.0
    for i in range(20):
        t += 1 / 30
        x += 2.0 * 100 / 30
        e.update(feat(320, 240, POINT, tip=(x, 240)), t)
    for i in range(6):
        t += 1 / 30
        e.update(feat(320, 240, POINT, tip=(x, 240)), t)
    aimed = L + (x / FW - 0.25) / 0.5 * (W - 1), T + (240 / FH - 0.25) / 0.5 * (H - 1)
    for i in range(3):
        t += 1 / 30
        pose = dict(POINT, pinch=0.9 - 0.2 * (i + 1)) if closing else POINT
        e.update(feat(320, 240, pose, tip=(x, 240 + 15 * (i + 1))), t)
    for i in range(6):
        t += 1 / 30
        e.update(feat(320, 240, PINCH, tip=(x, 300)), t)
    for i in range(3):
        t += 1 / 30
        e.update(feat(320, 240, RELAX), t)
    full = 60 * (H - 1) / (0.5 * FH)
    return (abs(m.click_positions[0][1] - aimed[1]) if m.clicks == 1 else None), full

for closing in (True, False):
    off, full = click_after_travel(closing)
    ok &= check(f"click right after travelling still lands close ({'fingers closing' if closing else 'tip slide only'})",
                off is not None and off < 0.4 * full, f"off by {off:.0f} px, un-averaged would be {full:.0f}")

# a slow, long bend with the fingers closing must never count as travelling
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t = 0.0
for i in range(20):
    t += 1 / 30
    e.update(feat(320, 240, POINT), t)
least = hm.POINTER_AVERAGE_SECONDS
for i in range(9):  # 0.3 s: tip slides 72 px (2.4 hand lengths per second) while thumb and index close
    t += 1 / 30
    e.update(feat(320, 240, dict(POINT, pinch=0.9 - 0.07 * (i + 1)), tip=(320, 240 + 8 * (i + 1))), t)
    least = min(least, e.avg_window)
ok &= check("fingers closing is not travelling: the average stays long", abs(least - hm.POINTER_AVERAGE_SECONDS) < 1e-6, f"{least:.2f} s")

# scrolling shows at once
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t, y, first = 0.0, 240.0, None
for i in range(6):
    t += 1 / 30
    e.update(feat(320, y, PINCH), t)
t_move = t
for i in range(30):
    t += 1 / 30
    y -= 50 / 30     # hand goes up slowly: 0.5 hand lengths per second
    e.update(feat(320, y, PINCH), t)
    if first is None and m.wheel_total != 0:
        first = t - t_move
ok &= check("scrolling: the page moves as soon as the hand leaves the dead zone", first is not None and first <= 0.3, f"first movement after {first * 1000:.0f} ms (was about 430 ms)")

# ---------------- a shaking hand does not shake the pointer ----------------
import math
import random


def shake(freq, amp, seconds=4.0, noise=0.5):
    """Finger held on one spot by a hand that shakes: +-amp hand lengths at freq
    Hz, plus tracking noise. Returns (how far the pointer wandered in screen
    pixels, the shortest average used)."""
    rnd = random.Random(7)
    m = FakeMouse()
    e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
    t, spots, least = 0.0, [], hm.POINTER_AVERAGE_SECONDS
    for i in range(int(seconds * 30)):
        t += 1 / 30
        x = 320 + amp * 100 * math.sin(2 * math.pi * freq * t) + rnd.gauss(0, noise)
        y = 240 + 0.6 * amp * 100 * math.sin(2 * math.pi * freq * 0.8 * t + 1) + rnd.gauss(0, noise)
        e.update(feat(320, 240, POINT, tip=(x, y)), t)
        if t > 1.0:
            spots.append(m.pos)
            least = min(least, e.avg_window)
    wander = max(max(q[0] for q in spots) - min(q[0] for q in spots), max(q[1] for q in spots) - min(q[1] for q in spots))
    return wander, least


SMALL = 0.75 * hm.POINTER_STEADY   # a shake that fits inside the steady zone
# (a hand swaying slowly, once a second, is not told apart from a slow deliberate movement: the pointer follows it)
for freq in (2.0, 4.0, 8.0):
    wander, _ = shake(freq, SMALL)
    raw = 2 * SMALL * 100 * (W - 1) / (0.5 * FW)
    ok &= check(f"hand shaking a little ({freq:.0f} times a second): the pointer moves by a fraction of it at most", wander <= 0.25 * raw, f"pointer wanders {wander} px (the finger: {raw:.0f} px)")
keep = hm.POINTER_STEADY
hm.POINTER_STEADY = 0.0
before, _ = shake(2.0, SMALL)
hm.POINTER_STEADY = keep
ok &= check("...and by clearly less than with the steady zone switched off", before > 2 * shake(2.0, SMALL)[0], f"{before} px without the zone")
for freq in (2.0, 4.0, 8.0):
    wander, least = shake(freq, 0.08)
    ok &= check(f"hand shaking hard ({freq:.0f} times a second) is not mistaken for travelling", abs(least - hm.POINTER_AVERAGE_SECONDS) < 1e-6, f"shortest average {least:.2f} s, pointer wanders {wander} px")

# deliberate small movements still get through, a little beyond the zone
m, s, e = run([(POINT, 0.5, 0, 0), (POINT, 0.5, 20, 0), (POINT, 0.6, 0, 0)])    # finger goes 10 camera px right
moved = m.pos[0] - CENTRE[0]
full = 10 * (W - 1) / (0.5 * FW)
ok &= check("a small deliberate move (0.1 hand lengths) moves the pointer all the way (it used to stop short by the steady zone)",
            abs(moved - full) <= 4, f"moved {moved} px of {full:.0f}, zone {STEADY:.0f}")
m2, s, e = run([(POINT, 0.5, 0, 0), (POINT, 0.5, 20, 0), (POINT, 0.3, 0, 0), (POINT, 0.5, -20, 0), (POINT, 0.6, 0, 0)])
back = m2.pos[0] - CENTRE[0]
ok &= check("turning round: the pointer comes all the way back", abs(back) <= 4, f"ends {back} px from the start (zone {STEADY:.0f})")

# an adjustment smaller than the steady zone is not lost: the pointer glides there
def nudge(camera_px, wait):
    m, s, e = run([(POINT, 1.0, 0, 0), (POINT, 0.1, camera_px / 0.1, 0), (POINT, wait, 0, 0)])
    return m.pos[0] - CENTRE[0], camera_px * (W - 1) / (0.5 * FW)
moved, full = nudge(1.0, 1.0)
ok &= check("a nudge smaller than the steady zone arrives within a second", full < STEADY and abs(moved - full) <= 3, f"moved {moved} px of {full:.0f} (zone {STEADY:.0f})")
moved, full = nudge(1.0, 0.4)
ok &= check("...and most of it within 0.4 s", moved >= 0.55 * full, f"moved {moved} px of {full:.0f}")
keep_creep = hm.POINTER_CREEP_SECONDS
hm.POINTER_CREEP_SECONDS = 0
lost, full = nudge(1.0, 1.0)
hm.POINTER_CREEP_SECONDS = keep_creep
ok &= check("...which it never did before (gliding switched off: the pointer stays put)", abs(lost) <= 2, f"moved {lost} px of {full:.0f}")

# moving slowly towards a small target: the pointer stops when the finger stops, without coasting on
m = FakeMouse()
e = hm.GestureEngine(m, (FW, FH), corners=CORNERS)
t, x = 0.0, 250.0
for i in range(30):
    t += 1 / 30
    e.update(feat(320, 240, POINT, tip=(x, 240)), t)
for i in range(45):                     # 0.15 hand lengths per second for 1.5 s
    t += 1 / 30
    x += 0.15 * 100 / 30
    e.update(feat(320, 240, POINT, tip=(x, 240)), t)
at_stop = m.pos[0]
aim = L + (x / FW - 0.25) / 0.5 * (W - 1)
speed_px = 0.15 * 100 * (W - 1) / (0.5 * FW)                 # screen pixels per second
after = []
for i in range(45):
    t += 1 / 30
    e.update(feat(320, 240, POINT, tip=(x, 240)), t)
    after.append(m.pos[0])
there = next(i + 1 for i, q in enumerate(after) if abs(aim - q) <= 3) / 30
ok &= check("slow approach: the pointer is behind the finger only by the averaging (not by the steady zone as well)",
            0 <= aim - at_stop <= speed_px * hm.POINTER_AVERAGE_SECONDS / 2 + 4, f"{aim - at_stop:.0f} px short at the stop (zone {STEADY:.0f})")
ok &= check("slow approach: after the finger stops the pointer is on the spot within a quarter of a second, and never goes past it",
            there <= 0.25 and max(after) <= aim + 2 and abs(after[-1] - aim) <= 2, f"there after {there:.2f} s, ends {after[-1] - aim:.0f} px off")

# ---------------- fingers may come close before pointing stops ----------------
def closing(gap, index=0.80, seconds=0.5):
    """Pointing, then thumb and index come this close (hand lengths) and stay. Returns the state reached."""
    m, s, e = run([(POINT, 0.5, 0, 0), (dict(POINT, pinch=gap, index=index), seconds, 0, 0)])
    return s[-1], m

state, _ = closing(0.30)
ok &= check("fingers quite close (gap 0.30): still moving the pointer", state == "MOVE", state)
state, _ = closing(0.28, index=0.68)
ok &= check("...also with the index finger bent towards the thumb", state == "MOVE", state)
m, s, _ = run([(POINT, 0.5, 0, 0), (dict(POINT, pinch=0.24, index=0.80), 0.5, 100, 50)])
ok &= check("almost touching (gap 0.24): the pointer waits where it is, no pinch yet", near(m.pos, centre_f, 2 + STEADY) and m.events == [] and s[-1] == "MOVE", f"{m.pos} {s[-1]} {m.events}")
state, _ = closing(0.20, seconds=0.3)
ok &= check("touching (gap 0.20): pinch", state == "PINCH", state)
ok &= check("pointing stops no later than where a pinch starts", hm.PINCH_ON <= hm.POINT_PINCH_MIN <= hm.PINCH_OFF)
m, s, e = run([(POINT, 0.5, 0, 0), (dict(POINT, pinch=0.30), 0.3, 0, 0), (PINCH, 0.15, 0, 0), (dict(POINT, pinch=0.30), 0.1, 0, 0), (POINT, 0.4, 0, 0)])
ok &= check("closing slowly, pinching and opening again is still exactly one click", m.clicks == 1 and m.wheel_total == 0 and m.right_clicks == 0, f"{m.events}")
m, s, e = run([(POINT, 0.5, 0, 0), (PINCH, 0.15, 0, 0), (dict(POINT, pinch=0.30), 0.5, 60, 0)])
ok &= check("after a pinch the fingers must open properly before the pointer moves again", m.clicks == 0 and "MOVE" not in s[int(0.65 * 30) + 2:], f"{s[-1]}")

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

# ---------------- a hand that just let go is not the open hand ----------------
# (numbers measured from the user's hand, 2026-12-10: after a three-finger pinch the fingers end up
#  straight and the palm faces the camera, but the thumb stays near the index finger)
LET_GO = dict(pinch=0.56, pinch2=0.55, index=0.98, middle=0.97, ring=0.93, pinky=0.90, facing=0.87, upright=1.0, spread=55.0)
SHOWN = dict(pinch=1.05, pinch2=1.0, index=0.91, middle=0.95, ring=0.97, pinky=0.96, facing=0.97, upright=0.98, spread=41.0)
m, s, e = run([(POINT, 0.5, 0, 0), (GRAB, 0.5, 100, 0), (LET_GO, 4.0, 30, 10)])
ok &= check("three fingers opened into a relaxed straight hand, kept for 4 s: gestures stay on and the pointer keeps moving",
            e.gestures_paused is False and "OPEN HAND" not in s and "GESTURES PAUSED" not in s and s[-1] == "MOVE", f"{set(s[-100:])}")
m, s, e = run([(LET_GO, 1.0, 0, 0), (dict(LET_GO, pinch=0.78), 2.0, 0, 0)])
ok &= check("...also with the thumb as far out as it got while the fingers flew open (0.78)", e.gestures_paused is False and "OPEN HAND" not in s)
m, s, e = run([(POINT, 0.5, 0, 0), (SHOWN, 0.9, 0, 0)])
early = e.gestures_paused
m, s, e = run([(POINT, 0.5, 0, 0), (SHOWN, 1.3, 0, 0)])
ok &= check("open hand with the thumb stretched out, held 1 s: still the switch", early is False and e.gestures_paused is True)
m, s, e = run([(POINT, 0.5, 0, 0), (SHOWN, 0.5, 0, 0), (dict(SHOWN, pinch=0.74), 0.3, 0, 0), (SHOWN, 0.5, 0, 0)])
ok &= check("the thumb relaxing a little while the open hand is held does not start the second over", e.gestures_paused is True)
m, s, e = run([(LET_GO, 0.5, 0, 0), (dict(LET_GO, pinch=0.74), 2.0, 0, 0)])
ok &= check("...but that much thumb is not enough to begin with", e.gestures_paused is False and "OPEN HAND" not in s)
ok &= check("the open hand needs the thumb further out than a relaxed hand has it", 0.78 < hm.OPEN_THUMB_MIN <= 0.86 and hm.PINCH_OFF < hm.OPEN_THUMB_KEEP < hm.OPEN_THUMB_MIN)

# ---------------- the log of numbers ----------------
import tempfile
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp) / "hand_log.csv"
    log = hm.NumbersLog(path, max_rows=5)
    for i in range(3):
        log.write(i / 30, "MOVE", feat(320, 240, GRAB))
    log.write(0.1, "NO HAND", None)
    log.close()
    rows = path.read_text(encoding="utf-8").splitlines()
    ok &= check("log: a header, then one line per picture with the state and the numbers",
                rows[0].startswith("time,state,gap,mid_gap") and len(rows) == 5 and rows[1].split(",")[1:4] == ["MOVE", "0.120", "0.120"]
                and len(rows[1].split(",")) == len(hm.NumbersLog.COLUMNS) and rows[4] == "0.100,NO HAND", f"{rows[:2]} {rows[-1]}")
    log = hm.NumbersLog(path, max_rows=5)          # the next run: the old file is kept, a new one starts
    for i in range(7):
        log.write(i / 30, "DRAG", feat(320, 240, GRAB))
    log.close()
    old = path.with_suffix(".old.csv").read_text(encoding="utf-8").splitlines()
    new = path.read_text(encoding="utf-8").splitlines()
    ok &= check("log: never grows without end (a full file becomes the .old one, and only one of those is kept)",
                len(old) == 6 and len(new) == 3 and sorted(x.name for x in Path(tmp).iterdir()) == ["hand_log.csv", "hand_log.old.csv"], f"{len(old)} {len(new)}")
    bad = hm.NumbersLog(Path(tmp) / "no such folder" / "x.csv")
    bad.write(0.0, "MOVE", None)
    ok &= check("log: a file that cannot be written is not an error", bad.file is None)

sys.exit(0 if ok else 1)
