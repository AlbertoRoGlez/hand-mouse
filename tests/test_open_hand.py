"""The open-hand switch must only react to a hand clearly shown to the camera
(palm facing it, fingers up and spread), not to a hand that is merely open,
such as one the head is resting on. Uses a synthetic hand; no camera needed."""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent))
import hand_mouse as hm

ok = True
W, H = 1280, 720


def check(name, cond, detail=""):
    global ok
    print(("PASS" if cond else "FAIL"), name, detail)
    ok &= bool(cond)


def make_hand(spread_deg=40.0, yaw_deg=0.0, roll_deg=0.0):
    """21 hand points in metres (x right, y down, z away from the camera).

    spread_deg: angle between index and little finger.
    yaw_deg:    hand turned about the vertical axis (90 = seen edge-on).
    roll_deg:   hand turned in the picture plane (90 = fingers pointing sideways).
    Returns (image landmarks, world landmarks) the way MediaPipe gives them.
    """
    pts = [None] * 21
    pts[0] = (0.0, 0.09, 0.0)                                   # wrist
    for i, p in enumerate(((-0.035, 0.07), (-0.055, 0.05), (-0.07, 0.03), (-0.08, 0.01))):
        pts[1 + i] = (p[0], p[1], 0.0)                          # thumb, out to the side
    knuckles = ((-0.03, 0.0), (-0.01, -0.005), (0.01, 0.0), (0.03, 0.01))
    lengths = (0.075, 0.085, 0.078, 0.060)
    for f in range(4):
        angle = math.radians(-spread_deg / 2 + spread_deg * f / 3)  # from straight up
        dx, dy = math.sin(angle), -math.cos(angle)
        for j in range(4):
            d = lengths[f] * j / 3
            pts[5 + 4 * f + j] = (knuckles[f][0] + dx * d, knuckles[f][1] + dy * d, 0.0)

    def turn(p):
        x, y, z = p
        r = math.radians(roll_deg)
        x, y = x * math.cos(r) - y * math.sin(r), x * math.sin(r) + y * math.cos(r)
        a = math.radians(yaw_deg)
        x, z = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
        return x, y, z

    world = [turn(p) for p in pts]
    k = 2.0  # picture widths per metre
    image = [SimpleNamespace(x=0.5 + x * k, y=0.5 + y * k * W / H, z=z) for x, y, z in world]
    return image, [SimpleNamespace(x=x, y=y, z=z) for x, y, z in world]


def measure(**kw):
    return hm.extract_features(*make_hand(**kw), W, H)


def counts_as_open(f):
    return (min(f.index, f.middle, f.ring, f.pinky) > hm.OPEN_HAND_MIN and f.facing >= hm.OPEN_FACING_MIN
            and f.upright >= hm.OPEN_UPRIGHT_MIN and f.spread >= hm.OPEN_SPREAD_MIN)


# ---------------- the measurements ----------------
f = measure()
check("shown to the camera: palm facing ~1, fingers up ~1, spread ~40",
      f.facing > 0.98 and f.upright > 0.95 and abs(f.spread - 40) < 1 and min(f.index, f.middle, f.ring, f.pinky) > 0.98,
      f"facing={f.facing:.2f} up={f.upright:.2f} spread={f.spread:.0f}")
check("...and it counts as the open-hand signal", counts_as_open(f))

f = measure(yaw_deg=75)
check("seen from the side (hand against the cheek): facing is low", f.facing < 0.35, f"facing={f.facing:.2f}")
check("...and it does NOT count", not counts_as_open(f))

f = measure(spread_deg=6)
check("fingers together: spread is small", abs(f.spread - 6) < 1, f"spread={f.spread:.0f}")
check("...and it does NOT count", not counts_as_open(f))

f = measure(roll_deg=90)
check("fingers pointing sideways (chin on a flat hand): upright ~0", abs(f.upright) < 0.15, f"up={f.upright:.2f}")
check("...and it does NOT count", not counts_as_open(f))

f = measure(roll_deg=180)
check("fingers pointing down: upright negative, does NOT count", f.upright < -0.9 and not counts_as_open(f), f"up={f.upright:.2f}")

f = measure(yaw_deg=30, roll_deg=20, spread_deg=30)
check("a slightly turned, tilted hand still counts (the signal need not be perfect)", counts_as_open(f),
      f"facing={f.facing:.2f} up={f.upright:.2f} spread={f.spread:.0f}")


# ---------------- the point the pointer follows ----------------
image, world = make_hand()
f = hm.extract_features(image, world, W, H)
thumb, index = (image[4].x * W, image[4].y * H), (image[8].x * W, image[8].y * H)
check("the pointer follows the point midway between thumb tip and index tip",
      hm.POINTER_POINT == "pinch" and abs(f.tip_x - (thumb[0] + index[0]) / 2) < 1e-6 and abs(f.tip_y - (thumb[1] + index[1]) / 2) < 1e-6)


def closing_pinch(index_share):
    """Thumb and index tips close to meet; `index_share` is how much of the way the
    index finger goes (the thumb does the rest). Returns how far the pointer point moves,
    as a fraction of the gap that was closed."""
    image, world = make_hand()
    before = hm.extract_features(image, world, W, H)
    t, i = image[4], image[8]
    meet = (t.x + (i.x - t.x) * (1 - index_share), t.y + (i.y - t.y) * (1 - index_share))
    gap = math.hypot((i.x - t.x) * W, (i.y - t.y) * H)
    image[4] = SimpleNamespace(x=meet[0], y=meet[1], z=t.z)
    image[8] = SimpleNamespace(x=meet[0], y=meet[1], z=i.z)
    after = hm.extract_features(image, world, W, H)
    return math.hypot(after.tip_x - before.tip_x, after.tip_y - before.tip_y) / gap


for share, name in ((0.5, "both fingers meet in the middle"), (0.7, "the index finger does most of the moving"),
                    (1.0, "only the index finger moves"), (0.0, "only the thumb moves")):
    moved = closing_pinch(share)
    check(f"pinching, {name}: the pointer point moves {abs(share - 0.5) * 100:.0f}% of the gap, never more than half",
          abs(moved - abs(share - 0.5)) < 1e-6, f"(the fingertip itself moves {share * 100:.0f}%)")

keep = hm.POINTER_POINT
hm.POINTER_POINT = "index"
f = hm.extract_features(*make_hand(), W, H)
check('POINTER_POINT = "index" gives the fingertip back', abs(f.tip_x - index[0]) < 1e-6 and abs(f.tip_y - index[1]) < 1e-6)
hm.POINTER_POINT = keep

import tempfile
with tempfile.TemporaryDirectory() as d:
    path = Path(d) / "calibration.json"
    check("calibration: no file, no point", hm.calibration_point(path) is None)
    hm.save_corners(hm.DEFAULT_CORNERS, path, aspect=16 / 9)
    check("calibration: remembers which point it was made with", hm.calibration_point(path) == "pinch" and hm.load_corners(path, aspect=16 / 9) is not None)
    path.write_text('{"corners": {"tl": [0.1, 0.1], "tr": [0.9, 0.1], "br": [0.9, 0.8], "bl": [0.1, 0.8]}, "aspect": 1.7778}', encoding="utf-8")
    check("calibration: one from before the change counts as made with the fingertip", hm.calibration_point(path) == "index")


# ---------------- the middle-finger gap (index + middle on the thumb = drag) ----------------
def touching(finger_tip, depth=0.0):
    """A synthetic hand with the thumb tip brought to this fingertip (8 index, 12 middle).
    `depth`: how far behind the fingertip the thumb is, in metres (0 = really touching)."""
    image, world = make_hand()
    t = image[finger_tip]
    image[4] = SimpleNamespace(x=t.x, y=t.y, z=t.z)
    w = world[finger_tip]
    world[4] = SimpleNamespace(x=w.x, y=w.y, z=w.z + depth)
    return hm.extract_features(image, world, W, H)

f = measure()
check("open hand: neither pinch", f.pinch > hm.PINCH_OFF and f.pinch2 > hm.PINCH_OFF, f"index gap {f.pinch:.2f}, middle gap {f.pinch2:.2f}")
f = touching(12)
check("thumb on the middle fingertip: the middle gap is closed, the index gap is not",
      f.pinch2 < hm.PINCH_ON < f.pinch, f"index gap {f.pinch:.2f}, middle gap {f.pinch2:.2f}")
f = touching(8)
check("thumb on the index fingertip: the index gap is closed, the middle gap is not",
      f.pinch < hm.PINCH_ON < f.pinch2, f"index gap {f.pinch:.2f}, middle gap {f.pinch2:.2f}")
f = touching(12, depth=0.06)
check("thumb in front of the middle fingertip but 6 cm nearer the camera: not a pinch",
      f.pinch2 > hm.PINCH_OFF, f"middle gap {f.pinch2:.2f}")


# ---------------- the switch itself ----------------
class Mouse:
    pos = None
    def screen_width(self): return 1920
    def virtual_screen(self): return (0, 0, 1920, 1080)
    def position(self): return self.pos
    def double_click_time(self): return 0.5
    def move_to(self, x, y): self.pos = (x, y)
    def move_by(self, *a): pass
    def wheel(self, d): pass
    def click(self): pass
    def left_down(self): pass
    def left_up(self): pass
    def right_click(self): pass


def hold(seconds, **kw):
    """Show one synthetic hand for a while; return (engine, largest ring progress seen)."""
    e = hm.GestureEngine(Mouse(), (W, H))
    feat = measure(**kw)
    t, most = 0.0, 0.0
    for _ in range(int(seconds * 30)):
        t += 1 / 30
        e.update(feat, t)
        most = max(most, e.hold_progress)
    return e, most


e, ring = hold(1.5)
check("hand shown to the camera for 1.5 s: gestures switch off", e.gestures_paused is True)
for name, kw in (("hand seen from the side", dict(yaw_deg=75)),
                 ("open hand with fingers together", dict(spread_deg=6)),
                 ("open hand lying sideways", dict(roll_deg=90))):
    e, ring = hold(6.0, **kw)
    check(f"{name}, held 6 s: gestures stay on and the ring never starts", e.gestures_paused is False and ring == 0.0, f"ring={ring}")

sys.exit(0 if ok else 1)
