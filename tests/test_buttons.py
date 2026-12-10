"""Button bar hit-testing and camera-shape handling (no camera or window needed)."""
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).resolve().parent.parent))
import hand_mouse as hm

ok = True


def check(name, cond, detail=""):
    global ok
    print(("PASS" if cond else "FAIL"), name, detail)
    ok &= bool(cond)


W, H = 640, 360 + hm.BUTTON_BAR_H  # preview picture: camera view + button bar
bar_y = H - hm.BUTTON_BAR_H // 2
check("four buttons, left to right", [hm.button_at(x, bar_y, W, H) for x in (80, 240, 400, 560)] == ["pause", "calibrate", "scroll", "quit"])
check("clicks on the camera picture hit no button", hm.button_at(320, 100, W, H) is None and hm.button_at(320, H - hm.BUTTON_BAR_H - 1, W, H) is None)
check("first and last pixel of the bar", hm.button_at(0, H - hm.BUTTON_BAR_H, W, H) == "pause" and hm.button_at(W - 1, H - 1, W, H) == "quit")
check("clicks outside the picture hit nothing", hm.button_at(-5, bar_y, W, H) is None and hm.button_at(W, bar_y, W, H) is None and hm.button_at(10, H, W, H) is None)

check("labels while running", hm.button_labels(False, False, False) == [("Pause", False), ("Calibrate", False), ("Scroll only", False), ("Quit", False)])
check("labels while paused / calibrating / scroll only", [t for t, _ in hm.button_labels(True, True, True)] == ["Resume", "Cancel", "Scroll only", "Quit"]
      and [on for _, on in hm.button_labels(True, True, True)] == [True, True, True, False])
check("one label per button", len(hm.button_labels(False, False, False)) == len(hm.BUTTON_KEYS))

import cv2
import numpy as np
view = np.zeros((360, 640, 3), np.uint8)
pic = hm.with_buttons(cv2, np, view, hm.button_labels(False, False, True))
check("button bar is added under the picture", pic.shape == (H, W, 3) and pic[360:].any() and not pic[:360].any(), f"{pic.shape}")

c = {"tl": (0.2, 0.1), "tr": (0.8, 0.1), "br": (0.8, 0.9), "bl": (0.2, 0.9)}
check("same camera shape: corners unchanged", hm.convert_corners(c, 16 / 9, 16 / 9) == c)
narrow = hm.convert_corners(c, 16 / 9, 4 / 3)
back = hm.convert_corners(narrow, 4 / 3, 16 / 9)
check("wide -> narrow -> wide gives the same corners back", all(abs(back[k][0] - c[k][0]) < 1e-9 and back[k][1] == c[k][1] for k in c), f"{narrow}")


class M:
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


POINT = dict(pinch=0.9, index=0.97, middle=0.45, ring=0.45, pinky=0.5)


def point_at(engine, mouse, x, y, scale, t0):
    engine.reset()
    t = t0
    for _ in range(15):
        t += 1 / 30
        engine.update(hm.Features(palm_x=x, palm_y=y, tip_x=x, tip_y=y, scale=scale, **POINT), t)
    return mouse.pos


m = M()
e = hm.GestureEngine(m, (1280, 720), corners=c)
a = point_at(e, m, 640 + 200, 300, 150, 0.0)           # a spot in the wide picture
e.set_frame_size((640, 480))                             # camera switches to the narrower 4:3 picture
e.set_corners(hm.convert_corners(c, 16 / 9, 4 / 3))
b = point_at(e, m, 320 + 200 / 1.5, 300 / 1.5, 100, 10.0)  # the same physical spot in the 4:3 picture
check("camera picture size changes while running: same hand position, same pointer", a is not None and b is not None and abs(a[0] - b[0]) <= 2 and abs(a[1] - b[1]) <= 2, f"{a} vs {b}")
sys.exit(0 if ok else 1)
