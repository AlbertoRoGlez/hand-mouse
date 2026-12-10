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
check("five buttons, left to right", [hm.button_at(x, bar_y, W, H) for x in (64, 192, 320, 448, 576)] == ["pause", "calibrate", "scroll", "view", "quit"])
check("clicks on the camera picture hit no button", hm.button_at(320, 100, W, H) is None and hm.button_at(320, H - hm.BUTTON_BAR_H - 1, W, H) is None)
check("first and last pixel of the bar", hm.button_at(0, H - hm.BUTTON_BAR_H, W, H) == "pause" and hm.button_at(W - 1, H - 1, W, H) == "quit")
check("clicks outside the picture hit nothing", hm.button_at(-5, bar_y, W, H) is None and hm.button_at(W, bar_y, W, H) is None and hm.button_at(10, H, W, H) is None)

check("labels while running", hm.button_labels(False, False, False) == [("Pause", False), ("Calibrate", False), ("Scroll only", False), ("Status bar", False), ("Quit", False)])
check("labels while paused / calibrating / scroll only", [t for t, _ in hm.button_labels(True, True, True)] == ["Resume", "Cancel", "Scroll only", "Status bar", "Quit"]
      and [on for _, on in hm.button_labels(True, True, True)] == [True, True, True, False, False])
check("in the status bar the view button offers the camera", hm.button_labels(False, False, False, True)[3] == ("Show camera", False))
check("one label per button", len(hm.button_labels(False, False, False)) == len(hm.BUTTON_KEYS))

import cv2
import numpy as np
view = np.zeros((360, 640, 3), np.uint8)
pic = hm.with_buttons(cv2, np, view, hm.button_labels(False, False, True))
check("button bar is added under the picture", pic.shape == (H, W, 3) and pic[360:].any() and not pic[:360].any(), f"{pic.shape}")

# ---------------- status bar view ----------------
SW, SH = hm.PREVIEW_WIDTH, hm.STATUS_BAR_H + hm.STATUS_BUTTONS_H
labels = hm.button_labels(False, False, False, True)
bar = hm.status_bar(cv2, np, SW, "MOVE", "30 images per second", 0.0, labels)
check("status bar: small picture, status strip plus buttons", bar.shape == (SH, SW, 3), f"{bar.shape}")
check("status bar: its buttons are hit with its own bar height",
      [hm.button_at(x, SH - 5, SW, SH, hm.STATUS_BUTTONS_H) for x in (40, 120, 200, 280, 360)] == list(hm.BUTTON_KEYS)
      and hm.button_at(200, hm.STATUS_BAR_H - 1, SW, SH, hm.STATUS_BUTTONS_H) is None)
check("status bar: every state the engine can report has its own wording",
      all(k in hm.STATUS_TEXT for k in ("NO HAND", "READY", "MOVE", "PINCH", "GRAB", "SCROLL", "SCROLL UP", "SCROLL DOWN", "CLICK",
                                        "RIGHT CLICK", "DRAG", "OPEN HAND", "GESTURES PAUSED", "PAUSED"))
      and hm.STATUS_TEXT["GESTURES PAUSED"] == "Gestures paused (open hand to resume)")
other = hm.status_bar(cv2, np, SW, "GESTURES PAUSED", "30 images per second", 0.0, labels)
check("status bar: the picture changes with the state", (bar != other).any())
empty = hm.status_bar(cv2, np, SW, "PINCH", "", 0.0, labels)
half = hm.status_bar(cv2, np, SW, "PINCH", "", 0.5, labels)
white = lambda img: int((img[hm.STATUS_BAR_H - 2] == 255).all(axis=1).sum())
check("status bar: a held pinch shows as a bar that fills", white(empty) == 0 and abs(white(half) - SW // 2) < 12, f"{white(empty)} / {white(half)} of {SW}")
long_text = hm.status_bar(cv2, np, SW, "MOVE", "Only 6 images per second: too slow for gestures " * 2, 0.0, labels)
check("status bar: text too long for the bar is shrunk, not cut off at the edge", not (long_text[:hm.STATUS_BAR_H, SW - 4:] > 60).any())

# ---------------- settings and window position ----------------
import tempfile
with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "settings.json"
    check("settings: no file gives empty settings", hm.load_settings(f) == {})
    hm.save_settings({"status_bar": True, "window": [100, 200, 520, 330]}, f)
    got = hm.load_settings(f)
    check("settings: saved and read back", got == {"status_bar": True, "window": [100, 200, 520, 330]} and hm.saved_window(got) == (100, 200, 520, 330), f"{got}")
    f.write_text("{not json", encoding="utf-8")
    check("settings: a damaged file is ignored", hm.load_settings(f) == {})
check("settings: nonsense window positions are ignored",
      all(hm.saved_window({"window": w}) is None for w in (None, "x", [1, 2, 3], [0, 0, 5, 5], [0, 0, 1.5, 300], [10, 10, 0, 0])))

work = (0, 0, 1920, 1040)  # one screen, taskbar at the bottom
check("window in the bottom-right corner keeps its bottom-right corner when it shrinks",
      hm.corner_position((1500, 700, 1900, 1000), (400, 120), work) == (1500, 880))
check("window in the top-left corner keeps its top-left corner when it grows",
      hm.corner_position((20, 30, 420, 150), (400, 300), work) == (20, 30))
check("a window that would stick out of the screen is pulled back in",
      hm.corner_position((1500, 30, 1900, 150), (640, 440), work)[0] + 640 <= 1920 + 8
      and hm.corner_position((20, 900, 420, 1020), (400, 300), work)[1] >= 0)
second = (1920, -300, 4480, 1100)  # a second screen to the right, higher up
check("the same on another screen", hm.corner_position((4000, -250, 4400, -130), (400, 300), second) == (4000, -250))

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
