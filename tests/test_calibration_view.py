"""Calibrations saved with the old cropped 4:3 camera view must keep working in the wide view."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent))
import hand_mouse as hm

ok = True
def check(name, cond, detail=""):
    global ok
    print(("PASS" if cond else "FAIL"), name, detail); ok &= bool(cond)

old = {"tl": (0.0907, 0.1123), "tr": (0.8996, 0.111), "br": (0.9143, 0.8972), "bl": (0.0905, 0.8961)}
with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "c.json"
    f.write_text('{"corners": {"tl": [0.0907, 0.1123], "tr": [0.8996, 0.111], "br": [0.9143, 0.8972], "bl": [0.0905, 0.8961]}}')
    same = hm.load_corners(f, aspect=4 / 3)
    check("old calibration, old 4:3 view: unchanged", same == old, f"{same}")
    wide = hm.load_corners(f, aspect=16 / 9)
    # a point at fraction x of the 4:3 crop sits at 0.125 + 0.75x of the wide image
    want = {k: (0.125 + 0.75 * x, y) for k, (x, y) in old.items()}
    check("old calibration, wide view: same physical spots", wide is not None and all(abs(wide[k][0] - want[k][0]) < 1e-9 and wide[k][1] == want[k][1] for k in old), f"{wide}")
    hm.save_corners(wide, f, aspect=16 / 9)
    again = hm.load_corners(f, aspect=16 / 9)
    check("saved in wide view: loads back unconverted", all(abs(again[k][0] - wide[k][0]) < 1e-3 for k in old), f"{again}")

# same hand, same physical place, old view vs wide view -> same pointer position
class M:
    pos = None
    def screen_width(self): return 1920
    def virtual_screen(self): return (-1412, -1454, 4720, 2654)
    def position(self): return self.pos
    def move_to(self, x, y): self.pos = (x, y)
    def move_by(self, *a): pass
    def wheel(self, d): pass
    def click(self): pass
    def left_down(self): pass
    def left_up(self): pass
    def right_click(self): pass
    def double_click_time(self): return 0.5

POINT = dict(pinch=0.9, index=0.97, middle=0.45, ring=0.45, pinky=0.5)
def point_at(frame, corners, x, y, scale):
    m = M(); e = hm.GestureEngine(m, frame, corners=corners); t = 0
    for _ in range(20):
        t += 1 / 30
        e.update(hm.Features(palm_x=x, palm_y=y, tip_x=x, tip_y=y, scale=scale, **POINT), t)
    return m.pos
# fingertip at (400, 200) in the 640x480 crop == (160 + 400*1.5, 200*1.5) in 1280x720
a = point_at((640, 480), old, 400, 200, 100)
b = point_at((1280, 720), wide, 160 + 400 * 1.5, 200 * 1.5, 150)
check("pointer lands on the same pixel in old and wide view", a is not None and b is not None and abs(a[0] - b[0]) <= 2 and abs(a[1] - b[1]) <= 2, f"{a} vs {b}")
sys.exit(0 if ok else 1)
