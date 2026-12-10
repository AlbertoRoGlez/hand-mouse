"""Hand Mouse - scroll and control the mouse with hand gestures through the webcam.

Gestures (one hand, shown to the camera):

  Pinch thumb + index and HOLD, then move the hand up / down
      -> scrolls down / up (hand up = read further, like dragging the page
         on a touch screen). The further from where you pinched, the faster.
         Bring the hand back to where you pinched to stop, let go to finish.
  Quick pinch and release (without moving)
      -> left click. Two quick pinches = double click.
  Pinch and hold still (about 0.7 s, a ring fills in the preview)
      -> right click.
  Quick pinch, then pinch again and HOLD (ring fills), then move the hand
      -> drag / select text: the left button stays down and the pointer
         follows your hand until you let go.
  Point with the index finger (other fingers curled) and move it
      -> the mouse pointer follows the tip of your index finger. The four
         corners you calibrated are the four corners of ALL your screens.
  Open hand shown to the camera like a "stop" or "high five": palm facing the
  camera, fingers pointing up and spread apart, held for one second
      -> gestures are switched off: nothing you do with your hand has any
         effect, and the preview says "Gestures paused (open hand to resume)".
         Close or lower the hand, then show the open hand again to switch
         them back on. The pointer stays where it is. A hand that is merely
         open, such as one you rest your head on, does not count.
  Hand taken away WITHOUT opening it first, for a few seconds
      -> the pointer goes back to the centre of your screens (only if your
         finger was the last thing to move it, never if you used the real mouse).

Buttons under the preview (click them with the mouse or with a pinch):
  Pause / Resume   the camera is switched off while paused
  Calibrate        the app asks you to put your index finger on the top right,
                   top left, bottom right and bottom left corners
  Scroll only      on: only scrolling works, no pointer movement or clicks
  Quit

The same things from the keyboard: Ctrl+Alt+H pauses / resumes from anywhere;
with the preview window selected, P pause, C calibrate, M scroll only, Esc quit.

Scrolling goes to whatever window is under the mouse pointer, so leave the
pointer over the document you are reading.

Everything runs locally: frames are analysed in memory and never saved or sent.
"""

from __future__ import annotations

import argparse
import ctypes
import math
import sys
import threading
import time
from collections import deque
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

# --------------------------------------------------------------------------
# Tuning. Change these if a gesture feels too sensitive or not sensitive enough.
# Distances are measured in "hand lengths" (wrist to knuckles), so they do not
# depend on how far the hand is from the camera.
# --------------------------------------------------------------------------
PINCH_ON = 0.22          # thumb-index distance below this starts a pinch
PINCH_OFF = 0.34         # ...and above this ends it
FIST_INDEX_MIN = 0.50    # index finger more curled than this = fist, not a pinch

CLICK_MAX_SECONDS = 0.5  # a pinch shorter than this (and without moving) is a click
RIGHT_CLICK_SECONDS = 0.7   # a pinch held still this long is a right click
DRAG_ARM_SECONDS = 0.6   # "pinch again" must start within this time after a click to mean drag
DRAG_HOLD_SECONDS = 0.4  # ...and be held this long; released sooner it is a second click
OPEN_HAND_MIN = 0.85     # all four fingers at least this straight = open hand
# The open hand only counts when it is clearly shown to the camera, so that a
# hand you rest your head on (seen from the side, fingers together) does not:
OPEN_FACING_MIN = 0.60   # palm turned towards the camera (1.0 = flat on, 0.0 = seen edge-on)
OPEN_UPRIGHT_MIN = 0.50  # fingers pointing up (1.0 = straight up, 0.0 = sideways)
OPEN_SPREAD_MIN = 20.0   # degrees between index and little finger (together ~5, spread ~40)
OPEN_HAND_HOLD_SECONDS = 1.0  # open hand held this long switches gestures off / back on
PAUSED_MESSAGE = "Gestures paused (open hand to resume)"

SCROLL_DEADZONE = 0.09   # how far the hand must move after pinching before scrolling starts
SCROLL_START_SPEED = 120.0  # speed as soon as scrolling starts (120 = one notch per second)
SCROLL_GAIN = 2400.0     # scroll speed; raise for faster, lower for slower
SCROLL_EXPONENT = 1.5    # >1 = gentle near the centre, fast further out
SCROLL_MAX = 5000.0      # top speed, in wheel units per second (120 = one notch)
WHEEL_QUANTUM = 30       # smoothness; set to 120 if an app ignores the scrolling

CURSOR_GAIN = 2.5        # pointer speed (only used with --relative)
POINTER_AVERAGE_SECONDS = 0.3  # the pointer is the average of where the fingertip was over this long;
                               # longer = steadier (also while pinching to click) but slower to follow
POINTER_SLACK = 3        # pointer ignores finger tremor smaller than this many screen pixels
SETTLE_SECONDS = 0.25    # pointer stays still this long after a pinch

DEFAULT_AREA = (0.22, 0.20, 0.78, 0.72)  # pointer area before calibrating (fractions of the camera image)
CALIB_READY_SECONDS = 3   # countdown before calibration starts
CALIB_HOLD_SECONDS = 1.0  # how long the fingertip must stay still on a corner
CALIB_STILL = 0.035       # "still" = the fingertip stays within this fraction of the image
CALIB_INDEX_MIN = 0.70    # the index finger must be at least this straight to count
CALIB_MIN_SEPARATION = 0.12  # a new corner must be at least this far from the previous ones
CALIB_STEP_TIMEOUT = 25   # seconds to wait for each corner before giving up
CALIB_INSET = 0.03        # pull the corners in a little so screen edges are easy to reach

POINT_INDEX_ON, POINT_INDEX_OFF = 0.85, 0.75     # index must be this straight
POINT_OTHERS_ON, POINT_OTHERS_OFF = 0.78, 0.88   # other fingers must be this curled

HAND_LOST_SECONDS = 0.35  # gestures are cancelled if the hand vanishes this long
RECENTER_SECONDS = 4.0    # no hand for this long -> pointer returns to the centre (0 = never)

CAMERA_SIZE = (1280, 720)  # asked from the camera; it falls back to what it supports
LEGACY_ASPECT = 4 / 3      # calibrations saved before the wide view was used

MODEL_PATH = Path(__file__).resolve().parent / "models" / "hand_landmarker.task"
CALIBRATION_PATH = Path(__file__).resolve().parent / "calibration.json"
WINDOW = "Hand Mouse"
PREVIEW_WIDTH = 400      # width of the preview window on screen, in pixels (640 while calibrating)
BUTTON_BAR_H = 72        # height of the button bar, on the 640-wide picture the preview is drawn at
SLOW_CAMERA_FPS = 8      # below this many images per second gestures stop working properly


# --------------------------------------------------------------------------
# Mouse output (Windows)
# --------------------------------------------------------------------------
class WinMouse:
    MOVE, LEFTDOWN, LEFTUP, RIGHTDOWN, RIGHTUP, WHEEL = 0x0001, 0x0002, 0x0004, 0x0008, 0x0010, 0x0800

    def __init__(self) -> None:
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.mouse_event.argtypes = [
            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.c_long, ctypes.c_void_p,
        ]
        self.user32.mouse_event.restype = None
        self.user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        self.user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]

    def screen_width(self) -> int:
        return int(self.user32.GetSystemMetrics(0)) or 1920

    def virtual_screen(self) -> tuple[int, int, int, int]:
        """(left, top, width, height) of the rectangle covering every monitor."""
        g = self.user32.GetSystemMetrics
        w, h = int(g(78)), int(g(79))
        if w <= 0 or h <= 0:
            return (0, 0, self.screen_width(), int(g(1)) or 1080)
        return (int(g(76)), int(g(77)), w, h)

    def move_by(self, dx: int, dy: int) -> None:
        pt = wintypes.POINT()
        if self.user32.GetCursorPos(ctypes.byref(pt)):
            self.user32.SetCursorPos(pt.x + dx, pt.y + dy)

    def move_to(self, x: int, y: int) -> None:
        self.user32.SetCursorPos(x, y)

    def position(self) -> tuple[int, int] | None:
        pt = wintypes.POINT()
        return (pt.x, pt.y) if self.user32.GetCursorPos(ctypes.byref(pt)) else None

    def wheel(self, delta: int) -> None:
        self.user32.mouse_event(self.WHEEL, 0, 0, delta, None)

    def click(self) -> None:
        self.user32.mouse_event(self.LEFTDOWN, 0, 0, 0, None)
        self.user32.mouse_event(self.LEFTUP, 0, 0, 0, None)

    def left_down(self) -> None:
        self.user32.mouse_event(self.LEFTDOWN, 0, 0, 0, None)

    def left_up(self) -> None:
        self.user32.mouse_event(self.LEFTUP, 0, 0, 0, None)

    def right_click(self) -> None:
        self.user32.mouse_event(self.RIGHTDOWN, 0, 0, 0, None)
        self.user32.mouse_event(self.RIGHTUP, 0, 0, 0, None)

    def double_click_time(self) -> float:
        """Windows' double-click speed setting, in seconds."""
        return (int(self.user32.GetDoubleClickTime()) or 500) / 1000.0


class PracticeMouse(WinMouse):
    """Used by --practice: knows the real screens, but never moves, scrolls or clicks."""

    def move_by(self, dx: int, dy: int) -> None: ...
    def move_to(self, x: int, y: int) -> None: ...
    def wheel(self, delta: int) -> None: ...
    def click(self) -> None: ...
    def left_down(self) -> None: ...
    def left_up(self) -> None: ...
    def right_click(self) -> None: ...


class NullMouse:
    """Used by --selftest: records nothing, moves nothing."""

    def screen_width(self) -> int:
        return 1920

    def virtual_screen(self) -> tuple[int, int, int, int]:
        return (0, 0, 1920, 1080)

    def position(self) -> tuple[int, int] | None:
        return None

    def double_click_time(self) -> float:
        return 0.5

    def move_by(self, dx: int, dy: int) -> None: ...
    def move_to(self, x: int, y: int) -> None: ...
    def wheel(self, delta: int) -> None: ...
    def click(self) -> None: ...
    def left_down(self) -> None: ...
    def left_up(self) -> None: ...
    def right_click(self) -> None: ...


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
class OneEuro:
    """One Euro filter: steady when the hand is still, responsive when it moves."""

    def __init__(self, min_cutoff: float = 0.5, beta: float = 0.04, d_cutoff: float = 1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self.x: float | None = None
        self.dx = 0.0
        self.t = 0.0

    @staticmethod
    def _alpha(dt: float, cutoff: float) -> float:
        tau = 1.0 / (2.0 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def reset(self) -> None:
        self.x = None
        self.dx = 0.0

    def __call__(self, x: float, t: float) -> float:
        if self.x is None:
            self.x, self.t = x, t
            return x
        dt = max(t - self.t, 1e-3)
        a_d = self._alpha(dt, self.d_cutoff)
        self.dx = a_d * ((x - self.x) / dt) + (1.0 - a_d) * self.dx
        a = self._alpha(dt, self.min_cutoff + self.beta * abs(self.dx))
        self.x = a * x + (1.0 - a) * self.x
        self.t = t
        return self.x


class Debounce:
    """A boolean that only flips after `n` consecutive frames agree."""

    def __init__(self, n: int = 2):
        self.n = n
        self.state = False
        self._count = 0

    def update(self, raw: bool) -> bool:
        if raw == self.state:
            self._count = 0
        else:
            self._count += 1
            if self._count >= self.n:
                self.state = raw
                self._count = 0
        return self.state

    def reset(self) -> None:
        self.state = False
        self._count = 0


@dataclass
class Features:
    """What the gesture logic needs to know about the hand in one frame."""

    palm_x: float   # palm centre, camera pixels (mirrored image)
    palm_y: float
    tip_x: float    # tip of the index finger, camera pixels
    tip_y: float
    scale: float    # hand length in camera pixels
    pinch: float    # thumb tip to index tip distance, in hand lengths
    index: float    # straightness of each finger: ~1.0 straight, ~0.4 curled
    middle: float
    ring: float
    pinky: float
    facing: float = 1.0    # how squarely the palm faces the camera: 1 flat on, 0 edge-on
    upright: float = 1.0   # which way the fingers point: 1 up, 0 sideways, -1 down
    spread: float = 45.0   # degrees between the index and the little finger


def extract_features(landmarks, world, width: int, height: int) -> Features:
    px = [(lm.x * width, lm.y * height) for lm in landmarks]
    w3 = [(lm.x, lm.y, lm.z) for lm in world]

    def d2(a: int, b: int) -> float:
        return math.dist(px[a], px[b])

    def straightness(mcp: int) -> float:
        # distance knuckle->tip divided by the finger's full length (3D, so it
        # does not depend on how the hand is turned)
        length = sum(math.dist(w3[i], w3[i + 1]) for i in range(mcp, mcp + 3))
        return math.dist(w3[mcp], w3[mcp + 3]) / length if length > 1e-6 else 0.0

    # Palm length shrinks when the hand tilts forward, palm width when it turns
    # sideways; taking the larger keeps the scale steady in both cases.
    scale = max(d2(0, 9), 1.25 * d2(5, 17), 1.0)
    palm_ids = (0, 5, 9, 13, 17)

    def sub(a, b):
        return (a[0] - b[0], a[1] - b[1], a[2] - b[2])

    def norm(v) -> float:
        return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])

    # Palm plane (wrist, index knuckle, little-finger knuckle): its normal points
    # along the camera's line of sight when the palm (or back of the hand) is
    # shown flat to the camera, and sideways when the hand is seen edge-on.
    a, b = sub(w3[5], w3[0]), sub(w3[17], w3[0])
    normal = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
    facing = abs(normal[2]) / norm(normal) if norm(normal) > 1e-9 else 0.0
    up_len = d2(0, 9)
    upright = (px[0][1] - px[9][1]) / up_len if up_len > 1e-6 else 0.0  # image y grows downwards
    f_index, f_pinky = sub(w3[8], w3[5]), sub(w3[20], w3[17])
    denom = norm(f_index) * norm(f_pinky)
    cos = (f_index[0] * f_pinky[0] + f_index[1] * f_pinky[1] + f_index[2] * f_pinky[2]) / denom if denom > 1e-9 else 1.0
    spread = math.degrees(math.acos(max(-1.0, min(1.0, cos))))
    return Features(
        palm_x=sum(px[i][0] for i in palm_ids) / len(palm_ids),
        palm_y=sum(px[i][1] for i in palm_ids) / len(palm_ids),
        tip_x=px[8][0],
        tip_y=px[8][1],
        scale=scale,
        pinch=d2(4, 8) / scale,
        index=straightness(5),
        middle=straightness(9),
        ring=straightness(13),
        pinky=straightness(17),
        facing=facing,
        upright=upright,
        spread=spread,
    )


# --------------------------------------------------------------------------
# Pointer area: four corners in the camera image <-> the corners of the screens
# --------------------------------------------------------------------------
# Corners are stored as {"tl": (x, y), "tr": ..., "br": ..., "bl": ...}, each a
# fraction of the (mirrored) camera image: (0, 0) is its top left.
CORNER_ORDER = ("tl", "tr", "br", "bl")
CORNER_STEPS = (  # the order the calibration asks for them
    ("tr", "TOP RIGHT"),
    ("tl", "TOP LEFT"),
    ("br", "BOTTOM RIGHT"),
    ("bl", "BOTTOM LEFT"),
)


def corners_from_area(area) -> dict:
    x0, y0, x1, y1 = area
    return {"tl": (x0, y0), "tr": (x1, y0), "br": (x1, y1), "bl": (x0, y1)}


DEFAULT_CORNERS = corners_from_area(DEFAULT_AREA)


def check_corners(corners) -> str:
    """Returns "" if the four corners make a usable area, otherwise the reason."""
    try:
        c = {k: (float(corners[k][0]), float(corners[k][1])) for k in CORNER_ORDER}
    except (KeyError, TypeError, ValueError, IndexError):
        return "a corner is missing"
    if any(not (-0.1 <= v <= 1.1) for p in c.values() for v in p):
        return "a corner is outside the camera image"
    if c["tr"][0] - c["tl"][0] < 0.12 or c["br"][0] - c["bl"][0] < 0.12:
        return "the left and right corners are too close together (or were swapped)"
    if c["bl"][1] - c["tl"][1] < 0.10 or c["br"][1] - c["tr"][1] < 0.10:
        return "the top and bottom corners are too close together (or were swapped)"
    pts = [c[k] for k in CORNER_ORDER]
    for i in range(4):
        (ax, ay), (bx, by), (cx, cy) = pts[i], pts[(i + 1) % 4], pts[(i + 2) % 4]
        if (bx - ax) * (cy - by) - (by - ay) * (cx - bx) <= 0:
            return "the four corners do not form a proper four-sided shape"
    return ""


def inset_corners(corners: dict, fraction: float) -> dict:
    cx = sum(corners[k][0] for k in CORNER_ORDER) / 4
    cy = sum(corners[k][1] for k in CORNER_ORDER) / 4
    return {k: (corners[k][0] + (cx - corners[k][0]) * fraction,
                corners[k][1] + (cy - corners[k][1]) * fraction) for k in CORNER_ORDER}


def unit_square_transform(corners: dict) -> tuple[float, ...]:
    """Perspective transform taking the four corners to (0,0) (1,0) (1,1) (0,1).

    So each corner the user showed lands exactly on its screen corner, even if
    the four points are not a perfect rectangle.
    """
    import numpy as np

    rows, rhs = [], []
    for key, (u, v) in zip(CORNER_ORDER, ((0, 0), (1, 0), (1, 1), (0, 1))):
        x, y = corners[key]
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        rhs.append(u)
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y])
        rhs.append(v)
    h = np.linalg.solve(np.array(rows, dtype=float), np.array(rhs, dtype=float))
    return tuple(float(v) for v in h)


def apply_transform(h: tuple[float, ...], x: float, y: float) -> tuple[float, float]:
    w = h[6] * x + h[7] * y + 1.0
    if abs(w) < 1e-9:
        w = 1e-9
    return (h[0] * x + h[1] * y + h[2]) / w, (h[3] * x + h[4] * y + h[5]) / w


def load_corners(path: Path = CALIBRATION_PATH, aspect: float | None = None):
    """Returns the saved corners, or None if there is no usable calibration.

    `aspect` is the current camera image's width / height. A calibration made
    with a narrower image (the old 4:3 view is the centre of the wide one) is
    converted so the same hand positions keep meaning the same thing.
    """
    try:
        import json
        data = json.loads(path.read_text(encoding="utf-8"))
        corners = {k: (float(data["corners"][k][0]), float(data["corners"][k][1])) for k in CORNER_ORDER}
        saved_aspect = float(data.get("aspect", LEGACY_ASPECT))
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        return None
    if aspect:
        corners = convert_corners(corners, saved_aspect, aspect)
    return None if check_corners(corners) else corners


def convert_corners(corners: dict, from_aspect: float, to_aspect: float) -> dict:
    """Corners recorded in a camera image of one shape, expressed in another
    (a narrower image is the centre of the wider one)."""
    if from_aspect <= 0 or to_aspect <= 0 or abs(from_aspect - to_aspect) <= 0.01:
        return corners
    k = from_aspect / to_aspect
    return {key: (0.5 + (x - 0.5) * k, y) for key, (x, y) in corners.items()}


def save_corners(corners: dict, path: Path = CALIBRATION_PATH, aspect: float | None = None) -> None:
    import json
    data = {"corners": {k: [round(corners[k][0], 4), round(corners[k][1], 4)] for k in CORNER_ORDER},
            "aspect": round(aspect or LEGACY_ASPECT, 4)}
    path.write_text(json.dumps(data), encoding="utf-8")


class CornerCalibration:
    """Asks for the four corners one by one; each is taken when the index
    fingertip has been held still for CALIB_HOLD_SECONDS."""

    def __init__(self, now: float):
        self.start = now + CALIB_READY_SECONDS
        self.step = 0                 # index into CORNER_STEPS
        self.step_t0: float | None = None
        self.points: dict = {}        # corners captured so far (raw, no inset)
        self.samples: deque = deque()
        self.progress = 0.0           # 0..1, how long the finger has been still
        self.hint = ""
        self.done = False
        self.result: dict | None = None
        self.error = ""

    @property
    def corner_name(self) -> str:
        return CORNER_STEPS[min(self.step, len(CORNER_STEPS) - 1)][1]

    def update(self, f: Features | None, frame_w: int, frame_h: int, now: float) -> str:
        self.progress = 0.0
        if self.done:
            return "IDLE"
        if now < self.start:
            self.hint = ""
            return f"GET READY {math.ceil(self.start - now)}"
        if self.step_t0 is None:
            self.step_t0 = now
        key, name = CORNER_STEPS[self.step]
        if now - self.step_t0 > CALIB_STEP_TIMEOUT:
            self.done = True
            self.error = f"no steady index finger was seen for the {name} corner"
            return "IDLE"
        if f is None or f.index < CALIB_INDEX_MIN:
            self.samples.clear()
            self.hint = "show your index finger"
            return "CALIBRATING"

        self.samples.append((now, f.tip_x / frame_w, f.tip_y / frame_h))
        while True:  # keep only the latest run of samples that stay close together
            xs = [s[1] for s in self.samples]
            ys = [s[2] for s in self.samples]
            if max(xs) - min(xs) <= CALIB_STILL and max(ys) - min(ys) <= CALIB_STILL:
                break
            self.samples.popleft()
        mean = (sum(xs) / len(xs), sum(ys) / len(ys))

        if any(math.dist(mean, p) < CALIB_MIN_SEPARATION for p in self.points.values()):
            self.samples.clear()  # still sitting on a corner that is already done
            self.hint = "now move to this corner"
            return "CALIBRATING"

        held = now - self.samples[0][0]
        self.hint = "hold still"
        self.progress = min(1.0, held / CALIB_HOLD_SECONDS)
        if held >= CALIB_HOLD_SECONDS:
            self.points[key] = mean
            self.step += 1
            self.step_t0 = now
            self.samples.clear()
            self.progress = 0.0
            if self.step == len(CORNER_STEPS):
                self.done = True
                self.error = check_corners(self.points)
                if not self.error:
                    self.result = inset_corners(self.points, CALIB_INSET)
        return "CALIBRATING"


# --------------------------------------------------------------------------
# Gesture logic
# --------------------------------------------------------------------------
class GestureEngine:
    def __init__(self, mouse, frame_size: tuple[int, int], scroll_only: bool = False,
                 invert: bool = False, relative: bool = False, corners: dict | None = None):
        self.mouse = mouse
        self.scroll_only = scroll_only
        self.invert = invert
        self.relative = relative   # True = trackpad style, False = calibrated corners -> all screens
        self.desktop = mouse.virtual_screen()
        self.set_frame_size(frame_size)
        self.set_corners(corners or DEFAULT_CORNERS)
        self.double_click_time = mouse.double_click_time()
        self.pinch = Debounce(2)
        self.point = Debounce(2)
        self.open = Debounce(4)                   # open hand, held for a moment
        self.dragging = False
        self.fy = OneEuro()                       # palm height, for scrolling
        self.ftx, self.fty = OneEuro(), OneEuro() # index fingertip, for the pointer
        self.gestures_paused = False                  # switched off / on by showing an open hand
        self.app_pos: tuple[int, int] | None = None   # where this app last left the pointer
        self.lost_since: float | None = None          # when the hand went out of view
        self.reset()

    def set_frame_size(self, frame_size: tuple[int, int]) -> None:
        self.frame_w, self.frame_h = max(frame_size[0], 1), max(frame_size[1], 1)
        self.px_to_screen = self.mouse.screen_width() / self.frame_w * CURSOR_GAIN
        self.fs = 640.0 / self.frame_w  # smoothing is tuned for a 640-wide image

    def set_corners(self, corners: dict) -> None:
        self.corners = corners
        self.transform = unit_square_transform(corners)

    def reset(self) -> None:
        """Forget everything (hand lost / paused). Never clicks; lets go of a drag."""
        if self.dragging:
            self.mouse.left_up()
        self.dragging = False
        self.armed = False            # this pinch came right after a click: hold = drag
        self.consumed = False         # this pinch already did its job (right click)
        self.hold_progress = 0.0      # 0..1 ring shown in the preview while a pinch is held
        self.last_click_t = -1e9
        self.drag_offset = (0.0, 0.0)
        self.open_since: float | None = None   # when the current open hand started
        self.open_raw = False
        self.open_raw_since: float | None = None
        self.open_used = False                 # this open hand has already done its switch
        self.pinch.reset()
        self.point.reset()
        self.open.reset()
        self.fy.reset()
        self.ftx.reset()
        self.fty.reset()
        self.pinching = False
        self.scrolled = False
        self.pinch_t0 = 0.0
        self.anchor_y = 0.0
        self.anchor_scale = 1.0
        self.wheel_acc = 0.0
        self.last_xy: tuple[float, float] | None = None
        self.last_target: tuple[int, int] | None = None
        self.recent: deque = deque()             # (time, x, y): where the fingertip pointed lately
        self.pointer: tuple[float, float] | None = None  # current (averaged) pointer position
        self.rem_x = self.rem_y = 0.0
        self.settle_until = 0.0
        self.last_t: float | None = None
        self.scroll_speed = 0.0

    def _open_hand(self, f: Features, pinching: bool, now: float) -> bool:
        """Tracks the open hand. Held for OPEN_HAND_HOLD_SECONDS it switches
        gestures off, or back on; the hand must stop being open (or leave the
        picture) before it can switch again."""
        raw = (not pinching and f.pinch > PINCH_OFF
               and min(f.index, f.middle, f.ring, f.pinky) > OPEN_HAND_MIN
               and f.facing >= OPEN_FACING_MIN and f.upright >= OPEN_UPRIGHT_MIN and f.spread >= OPEN_SPREAD_MIN)
        if raw and not self.open_raw:
            self.open_raw_since = now  # first picture in which the hand looked open
        self.open_raw = raw
        is_open = self.open.update(raw)
        if not is_open:
            self.open_since = None
            self.open_used = False
            if not self.pinching:
                self.hold_progress = 0.0
            return False
        if self.open_since is None:  # count from when the hand opened, not from when that was confirmed
            self.open_since = self.open_raw_since if self.open_raw_since is not None else now
        if not self.open_used:
            self.hold_progress = min(1.0, (now - self.open_since) / OPEN_HAND_HOLD_SECONDS)
            if now - self.open_since >= OPEN_HAND_HOLD_SECONDS:
                self.open_used = True
                self.hold_progress = 0.0
                self.gestures_paused = not self.gestures_paused
                self.app_pos = None  # the pointer stays where it is
        return True

    def update(self, f: Features, now: float) -> str:
        dt = 0.0 if self.last_t is None else min(now - self.last_t, 0.1)
        self.last_t = now
        self.lost_since = None
        if self.gestures_paused:
            # Switched off: only the open hand (to switch back on) is looked at.
            self.pinch.reset()
            self.point.reset()
            self._open_hand(f, False, now)
            return "GESTURES PAUSED" if self.gestures_paused else "OPEN HAND"
        fs = self.fs
        y = self.fy(f.palm_y * fs, now) / fs
        tx, ty = self.ftx(f.tip_x * fs, now) / fs, self.fty(f.tip_y * fs, now) / fs

        was_pinching = self.pinch.state
        raw_pinch = f.pinch < (PINCH_OFF if was_pinching else PINCH_ON) and (
            was_pinching or f.index > FIST_INDEX_MIN
        )
        pinching = self.pinch.update(raw_pinch)

        others = max(f.middle, f.ring, f.pinky)
        if self.point.state:
            raw_point = f.index > POINT_INDEX_OFF and others < POINT_OTHERS_OFF
        else:
            raw_point = f.index > POINT_INDEX_ON and others < POINT_OTHERS_ON
        pointing = self.point.update(raw_point and not pinching and f.pinch > PINCH_OFF)

        open_hand = self._open_hand(f, pinching, now)
        if self.gestures_paused:
            return "GESTURES PAUSED"

        if pinching:
            return self._pinch(f, y, tx, ty, now, dt)

        if self.pinching:  # pinch just released
            self.pinching = False
            self.hold_progress = 0.0
            self.settle_until = now + SETTLE_SECONDS
            self.last_xy = None
            if self.dragging:  # drop
                self.dragging = False
                self.mouse.left_up()
                self.drag_offset = (0.0, 0.0)
                self.recent.clear()
                return "IDLE"
            quick = self.armed or now - self.pinch_t0 <= CLICK_MAX_SECONDS
            if quick and not self.scrolled and not self.consumed and not self.scroll_only:
                self.mouse.click()
                self.last_click_t = now
                return "CLICK"

        if pointing and not self.scroll_only:
            if now >= self.settle_until:
                if self.relative:
                    self._move_relative(tx, ty)
                else:
                    self._move(f.tip_x, f.tip_y, now)
            return "MOVE"

        self.last_xy = None
        self.last_target = None
        if open_hand:
            self.app_pos = None  # parked: taking the hand away will not recentre the pointer
            return "OPEN HAND"
        return "IDLE"

    def no_hand(self, now: float) -> str:
        """Call for every frame without a hand."""
        if self.lost_since is None:
            self.lost_since = now
        gone = now - self.lost_since
        if gone > HAND_LOST_SECONDS and self.last_t is not None:
            self.reset()
        if RECENTER_SECONDS and self.app_pos is not None and gone >= RECENTER_SECONDS:
            # Only if the pointer is still exactly where the finger left it:
            # if the real mouse moved it since, it is not ours to move.
            if self.mouse.position() == self.app_pos:
                left, top, width, height = self.desktop
                self.mouse.move_to(left + (width - 1) // 2, top + (height - 1) // 2)
            self.app_pos = None
        return "GESTURES PAUSED" if self.gestures_paused else "NO HAND"

    def _put_pointer(self, target: tuple[int, int]) -> None:
        self.mouse.move_to(*target)
        self.last_target = target
        # read it back: Windows nudges positions that fall in a gap between monitors
        self.app_pos = self.mouse.position() or target

    def _pinch(self, f: Features, y: float, tx: float, ty: float, now: float, dt: float) -> str:
        if not self.pinching:
            self.pinching = True
            self.scrolled = False
            self.consumed = False
            self.hold_progress = 0.0
            self.pinch_t0 = now
            self.anchor_y = y
            self.anchor_scale = f.scale
            self.wheel_acc = 0.0
            self.scroll_speed = 0.0
            self.last_xy = None
            self.armed = not self.scroll_only and now - self.last_click_t <= DRAG_ARM_SECONDS
        held = now - self.pinch_t0

        if self.dragging:  # left button is down: the pointer follows the hand
            if self.relative:
                self._move_relative(tx, ty)
            else:
                self._move(f.tip_x, f.tip_y, now)
            return "DRAG"

        if self.armed:
            # Pinched again right after a click. Held: drag. Let go quickly: a
            # second click. The button goes down only after Windows' double-click
            # time has passed, so the drag is never mistaken for a double click.
            start_at = max(self.pinch_t0 + DRAG_HOLD_SECONDS,
                           self.last_click_t + self.double_click_time + 0.05)
            self.hold_progress = min(1.0, held / max(start_at - self.pinch_t0, 1e-3))
            if now >= start_at:
                self._start_drag(f, tx, ty)
                return "DRAG"
            return "PINCH"

        offset = (y - self.anchor_y) / self.anchor_scale  # + = hand moved down
        beyond = abs(offset) - SCROLL_DEADZONE
        if beyond > 0 and not self.consumed:
            self.scrolled = True
            self.hold_progress = 0.0
        if not self.scrolled:
            if not self.scroll_only and not self.consumed:
                self.hold_progress = min(1.0, held / RIGHT_CLICK_SECONDS)
                if held >= RIGHT_CLICK_SECONDS:
                    self.mouse.right_click()
                    self.consumed = True  # nothing more happens until the fingers open
                    self.hold_progress = 0.0
                    return "RIGHT CLICK"
            return "PINCH"
        if beyond <= 0:
            self.scroll_speed = 0.0
            return "SCROLL"

        speed = min(SCROLL_MAX, SCROLL_START_SPEED + SCROLL_GAIN * beyond ** SCROLL_EXPONENT)
        direction = 1.0 if offset > 0 else -1.0  # hand up -> page moves on (wheel down), like dragging it
        if self.invert:
            direction = -direction
        self.scroll_speed = speed * direction
        self.wheel_acc += self.scroll_speed * dt
        steps = int(self.wheel_acc / WHEEL_QUANTUM)
        if steps:
            self.mouse.wheel(steps * WHEEL_QUANTUM)
            self.wheel_acc -= steps * WHEEL_QUANTUM
        return "SCROLL UP" if direction > 0 else "SCROLL DOWN"

    def _start_drag(self, f: Features, tx: float, ty: float) -> None:
        self.dragging = True
        self.hold_progress = 0.0
        self.mouse.left_down()
        self.recent.clear()
        self.last_xy = (tx, ty)
        # From here the pointer moves by as much as the hand moves, starting
        # from where the pointer is now (not from where the pinched finger is).
        pos = self.mouse.position() or self.pointer
        self.pointer = (float(pos[0]), float(pos[1])) if pos else None
        if self.pointer is not None:
            u, v = apply_transform(self.transform, f.tip_x / self.frame_w, f.tip_y / self.frame_h)
            left, top, width, height = self.desktop
            self.drag_offset = (self.pointer[0] - (left + u * (width - 1)),
                                self.pointer[1] - (top + v * (height - 1)))

    def _move(self, x: float, y: float, now: float) -> None:
        """Pointer = average of where the fingertip pointed over the last
        POINTER_AVERAGE_SECONDS. Tremor averages out, and the quick slide of
        the fingertip when it bends to pinch only moves the pointer a little."""
        u, v = apply_transform(self.transform, x / self.frame_w, y / self.frame_h)
        if not self.dragging:
            u, v = min(1.05, max(-0.05, u)), min(1.05, max(-0.05, v))
        left, top, width, height = self.desktop
        self.recent.append((now, left + u * (width - 1) + self.drag_offset[0],
                            top + v * (height - 1) + self.drag_offset[1]))
        while now - self.recent[0][0] > POINTER_AVERAGE_SECONDS:
            self.recent.popleft()
        goal_x = sum(r[1] for r in self.recent) / len(self.recent)
        goal_y = sum(r[2] for r in self.recent) / len(self.recent)

        if self.pointer is None:
            px, py = goal_x, goal_y
        else:  # ignore what little tremor is left after averaging
            px, py = self.pointer
            dx, dy = goal_x - px, goal_y - py
            dist = math.hypot(dx, dy)
            if dist > POINTER_SLACK:
                px += dx * (dist - POINTER_SLACK) / dist
                py += dy * (dist - POINTER_SLACK) / dist
        px = min(float(left + width - 1), max(float(left), px))
        py = min(float(top + height - 1), max(float(top), py))
        self.pointer = (px, py)
        target = (round(px), round(py))
        if target != self.last_target:
            self._put_pointer(target)

    def _move_relative(self, x: float, y: float) -> None:
        if self.last_xy is not None:
            self.rem_x += (x - self.last_xy[0]) * self.px_to_screen
            self.rem_y += (y - self.last_xy[1]) * self.px_to_screen
            dx, dy = int(self.rem_x), int(self.rem_y)
            if dx or dy:
                self.mouse.move_by(dx, dy)
                self.rem_x -= dx
                self.rem_y -= dy
        self.last_xy = (x, y)


# --------------------------------------------------------------------------
# Global pause hotkey (Ctrl+Alt+H)
# --------------------------------------------------------------------------
def start_hotkey_thread(paused: threading.Event) -> None:
    def run() -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, WM_HOTKEY = 0x1, 0x2, 0x4000, 0x0312
        if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, 0x48):
            print("Note: Ctrl+Alt+H is taken by another program; use P in the preview window to pause.")
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                if paused.is_set():
                    paused.clear()
                else:
                    paused.set()

    threading.Thread(target=run, daemon=True).start()


def beep() -> None:
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_OK)
    except Exception:
        pass


# --------------------------------------------------------------------------
# Camera + preview
# --------------------------------------------------------------------------
class SharedCamera:
    """The camera opened the Windows "shared, read-only" way.

    Opened like this, Hand Mouse never takes the camera for itself: a video call
    can start or stop using it at any time and both keep getting pictures. The
    price is that Hand Mouse cannot choose the picture size; it gets whatever
    the app in control (or Windows) has set.

    Looks enough like cv2.VideoCapture for the main loop: read(), release(),
    isOpened(), get(width / height).
    """

    def __init__(self, index: int = 0):
        self._index = index
        self._lock = threading.Condition()
        self._frame = None
        self._seq = 0          # number of the newest frame
        self._seen = 0         # number of the last frame handed out by read()
        self._size = (0, 0)
        self._ok = False
        self.error: Exception | None = None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(10.0)

    def isOpened(self) -> bool:
        return self._ok

    def get(self, prop: int) -> float:
        return float(self._size[0] if prop == 3 else self._size[1] if prop == 4 else 0)  # 3/4 = cv2 width/height

    def read(self, timeout: float = 1.0):
        with self._lock:
            if self._seq == self._seen:
                self._lock.wait(timeout)
            if self._seq == self._seen or self._frame is None:
                return False, None
            self._seen = self._seq
            return True, self._frame

    def release(self) -> None:
        self._stop.set()
        self._thread.join(5.0)
        self._ok = False

    def _run(self) -> None:
        import asyncio
        try:
            asyncio.run(self._main())
        except Exception as exc:  # no camera, access denied, libraries missing...
            self.error = exc
        finally:
            self._ok = False
            self._ready.set()

    async def _main(self) -> None:
        import asyncio

        import numpy as np
        from winrt.windows.graphics.imaging import BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.capture import (MediaCapture, MediaCaptureInitializationSettings,
                                                 MediaCaptureMemoryPreference, MediaCaptureSharingMode,
                                                 StreamingCaptureMode)
        from winrt.windows.media.capture.frames import (MediaFrameReaderStartStatus, MediaFrameSourceGroup,
                                                        MediaFrameSourceKind)
        from winrt.windows.storage.streams import Buffer

        cameras = []
        for group in await MediaFrameSourceGroup.find_all_async():
            for info in group.source_infos:
                if info.source_kind == MediaFrameSourceKind.COLOR:
                    cameras.append((group, info))
                    break
        if self._index >= len(cameras):
            raise RuntimeError(f"camera {self._index} not found")
        group, info = cameras[self._index]

        settings = MediaCaptureInitializationSettings()
        settings.source_group = group
        settings.sharing_mode = MediaCaptureSharingMode.SHARED_READ_ONLY
        settings.streaming_capture_mode = StreamingCaptureMode.VIDEO
        settings.memory_preference = MediaCaptureMemoryPreference.CPU
        capture = MediaCapture()
        await capture.initialize_async(settings)
        reader = await capture.create_frame_reader_async(capture.frame_sources[info.id])
        if await reader.start_async() != MediaFrameReaderStartStatus.SUCCESS:
            capture.close()
            raise RuntimeError("the camera would not start")

        self._ok = True
        self._ready.set()
        last_stamp, buffer = None, None
        try:
            while not self._stop.is_set():
                frame = reader.try_acquire_latest_frame()
                if frame is not None:
                    try:
                        video = frame.video_media_frame
                        bitmap = video.software_bitmap if video is not None else None
                        stamp = frame.system_relative_time
                        if bitmap is not None and (stamp is None or stamp != last_stamp):
                            last_stamp = stamp
                            bgra = SoftwareBitmap.convert(bitmap, BitmapPixelFormat.BGRA8, BitmapAlphaMode.IGNORE)
                            w, h = bgra.pixel_width, bgra.pixel_height
                            if buffer is None or buffer.capacity < w * h * 4:
                                buffer = Buffer(w * h * 4)
                            bgra.copy_to_buffer(buffer)
                            pixels = np.frombuffer(memoryview(buffer), dtype=np.uint8, count=w * h * 4)
                            image = np.ascontiguousarray(pixels.reshape(h, w, 4)[:, :, :3])  # BGR, own copy
                            with self._lock:
                                self._frame, self._size = image, (w, h)
                                self._seq += 1
                                self._lock.notify_all()
                    finally:
                        frame.close()
                await asyncio.sleep(0.004)
        finally:
            try:
                await reader.stop_async()
            finally:
                capture.close()


def open_camera(cv2, index: int, shared: bool = True):
    """Opens the camera. Shared mode first (works alongside a video call); if
    that is not possible, the ordinary way, which takes the camera for itself."""
    if shared:
        cam = SharedCamera(index)
        if cam.isOpened() and cam.read(timeout=4.0)[0]:
            return cam
        cam.release()
    for backend in (cv2.CAP_DSHOW, cv2.CAP_ANY):
        cap = cv2.VideoCapture(index, backend)
        if cap.isOpened():
            # 1280x720 is this camera's full field of view; its 640x480 mode is
            # the same picture with the left and right sides cut off.
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_SIZE[0])
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_SIZE[1])
            cap.set(cv2.CAP_PROP_FPS, 30)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            ok, _ = cap.read()
            if ok:
                return cap
        cap.release()
    return None


STATE_COLORS = {  # BGR
    "IDLE": (160, 160, 160),
    "NO HAND": (90, 90, 90),
    "PAUSED": (90, 90, 90),
    "MOVE": (255, 170, 60),
    "PINCH": (60, 200, 255),
    "CLICK": (80, 80, 255),
    "RIGHT CLICK": (200, 80, 255),
    "DRAG": (60, 120, 255),
    "OPEN HAND": (200, 200, 120),
    "GESTURES PAUSED": (60, 160, 255),
    "SCROLL": (90, 220, 90),
    "SCROLL UP": (90, 220, 90),
    "SCROLL DOWN": (90, 220, 90),
}
CALIB_COLOR = (255, 80, 220)
# where the "put your finger here" marker is drawn, as fractions of the image
CORNER_MARKS = {"tl": (0.08, 0.10), "tr": (0.92, 0.10), "br": (0.92, 0.90), "bl": (0.08, 0.90)}


def outlined_text(cv2, frame, text: str, org: tuple[int, int], scale: float, color) -> None:
    cv2.putText(frame, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 4, cv2.LINE_AA)
    cv2.putText(frame, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, color, 2, cv2.LINE_AA)


BUTTON_KEYS = ("pause", "calibrate", "scroll", "quit")


def button_labels(paused: bool, calibrating: bool, scroll_only: bool) -> list[tuple[str, bool]]:
    """(text, highlighted) for each button, in BUTTON_KEYS order."""
    return [
        ("Resume" if paused else "Pause", paused),
        ("Cancel" if calibrating else "Calibrate", calibrating),
        ("Scroll only", scroll_only),
        ("Quit", False),
    ]


def button_at(x: int, y: int, width: int, height: int) -> str | None:
    """Which button a click at (x, y) hits, on a preview picture of this size
    whose bottom BUTTON_BAR_H rows are the button bar."""
    if not (0 <= x < width and height - BUTTON_BAR_H <= y < height):
        return None
    return BUTTON_KEYS[min(len(BUTTON_KEYS) - 1, x * len(BUTTON_KEYS) // width)]


def with_buttons(cv2, np, view, labels: list[tuple[str, bool]]):
    """The preview picture with the button bar added underneath."""
    h, w = view.shape[:2]
    bar = np.full((BUTTON_BAR_H, w, 3), 32, dtype=np.uint8)
    n = len(labels)
    for i, (text, on) in enumerate(labels):
        x0, x1 = i * w // n + 6, (i + 1) * w // n - 6
        fill = (150, 110, 40) if on else (70, 70, 70)
        cv2.rectangle(bar, (x0, 8), (x1, BUTTON_BAR_H - 8), fill, -1)
        cv2.rectangle(bar, (x0, 8), (x1, BUTTON_BAR_H - 8), (200, 200, 200), 1, cv2.LINE_AA)
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.72, 2)
        cv2.putText(bar, text, ((x0 + x1 - tw) // 2, (BUTTON_BAR_H + th) // 2),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.72, (255, 255, 255), 2, cv2.LINE_AA)
    return np.vstack((view, bar))


def draw_preview(cv2, frame, landmarks, connections, state: str, scroll_only: bool,
                 corners: dict | None = None, calib: CornerCalibration | None = None,
                 hold_progress: float = 0.0):
    h, w = frame.shape[:2]
    color = CALIB_COLOR if calib is not None else STATE_COLORS.get(state, (160, 160, 160))

    def to_px(p) -> tuple[int, int]:
        return int(p[0] * w), int(p[1] * h)

    if corners and calib is None:  # the pointer area: its corners are the corners of the screens
        quad_color = color if state == "MOVE" else (120, 120, 120)
        pts = [to_px(corners[k]) for k in CORNER_ORDER]
        for i in range(4):
            cv2.line(frame, pts[i], pts[(i + 1) % 4], quad_color, 2, cv2.LINE_AA)

    pts = None
    if landmarks:
        pts = [(int(lm.x * w), int(lm.y * h)) for lm in landmarks]
        for c in connections:
            cv2.line(frame, pts[c.start], pts[c.end], (220, 220, 220), 1, cv2.LINE_AA)
        for i in ((8,) if calib is not None else (4, 8)):
            cv2.circle(frame, pts[i], 6, color, -1, cv2.LINE_AA)

    cv2.rectangle(frame, (0, 0), (w - 1, h - 1), color, 6)

    if calib is None:
        if pts and hold_progress > 0:  # ring that fills while a pinch is held (right click / drag)
            cv2.ellipse(frame, pts[8], (22, 22), -90, 0, int(360 * hold_progress), (255, 255, 255), 4, cv2.LINE_AA)
        if state == "GESTURES PAUSED":
            (tw, th), _ = cv2.getTextSize(PAUSED_MESSAGE, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
            scale = 0.8 * min(1.0, (w - 24) / tw)
            (tw, th), _ = cv2.getTextSize(PAUSED_MESSAGE, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
            y0 = h // 2 - th
            frame[y0 - 14:y0 + 2 * th + 14] = frame[y0 - 14:y0 + 2 * th + 14] // 4  # dark band behind the text
            outlined_text(cv2, frame, PAUSED_MESSAGE, ((w - tw) // 2, h // 2 + th // 2), scale, color)
            return frame
        outlined_text(cv2, frame, state + ("  [scroll only]" if scroll_only else ""), (14, 36), 0.9, color)
        return frame

    for p in calib.points.values():  # corners already taken
        cv2.circle(frame, to_px(p), 9, (90, 220, 90), -1, cv2.LINE_AA)
    if state.startswith("GET READY"):
        outlined_text(cv2, frame, "CALIBRATION", (w // 2 - 110, h // 2 - 20), 1.0, color)
        outlined_text(cv2, frame, state, (w // 2 - 110, h // 2 + 25), 1.0, color)
        return frame
    key = CORNER_STEPS[min(calib.step, len(CORNER_STEPS) - 1)][0]
    mark = to_px(CORNER_MARKS[key])
    cv2.circle(frame, mark, 22, color, 3, cv2.LINE_AA)
    cv2.circle(frame, mark, 5, color, -1, cv2.LINE_AA)
    outlined_text(cv2, frame, f"{min(calib.step + 1, 4)}/4  INDEX FINGER:", (w // 2 - 150, h // 2 - 25), 0.8, color)
    outlined_text(cv2, frame, calib.corner_name, (w // 2 - 150, h // 2 + 15), 1.1, color)
    if calib.hint:
        outlined_text(cv2, frame, calib.hint, (w // 2 - 150, h // 2 + 50), 0.7, (255, 255, 255))
    if pts and calib.progress > 0:  # ring that fills while the finger is held still
        cv2.ellipse(frame, pts[8], (20, 20), -90, 0, int(360 * calib.progress), (90, 220, 90), 4, cv2.LINE_AA)
    return frame


def main() -> int:
    parser = argparse.ArgumentParser(description="Scroll and control the mouse with hand gestures.")
    parser.add_argument("--scroll-only", action="store_true", help="only scroll; never move the pointer or click")
    parser.add_argument("--invert", action="store_true", help="hand down scrolls down instead (joystick style)")
    parser.add_argument("--calibrate", action="store_true", help="start by calibrating the four corners of the pointer area")
    parser.add_argument("--relative", action="store_true", help="move the pointer trackpad-style instead of mapping the corners onto the screens")
    parser.add_argument("--no-preview", action="store_true", help="do not show the small camera window")
    parser.add_argument("--camera", type=int, default=0, help="camera number (default 0)")
    parser.add_argument("--exclusive-camera", action="store_true",
                        help="take the camera for Hand Mouse alone (the old way); video calls cannot use it at the same time")
    parser.add_argument("--show-numbers", action="store_true",
                        help="show the open-hand measurements (facing, upright, spread) in the preview, for tuning")
    parser.add_argument("--practice", action="store_true", help="show the preview and the detected gestures, but do not touch the mouse")
    parser.add_argument("--selftest", action="store_true", help="check camera + hand tracking for a few seconds, without touching the mouse")
    parser.add_argument("--seconds", type=float, default=0.0, help=argparse.SUPPRESS)  # auto-quit, for testing
    args = parser.parse_args()
    time_limit = args.seconds or (4.0 if args.selftest else 0.0)

    try:  # make pointer coordinates match real pixels on scaled displays
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

    import cv2
    import mediapipe as mp
    import numpy as np
    from mediapipe.tasks.python import vision

    if not MODEL_PATH.exists():
        print(f"Model file missing: {MODEL_PATH}")
        return 1

    landmarker = vision.HandLandmarker.create_from_options(
        vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL_PATH)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.6,
            min_hand_presence_confidence=0.6,
            min_tracking_confidence=0.6,
        )
    )
    connections = vision.HandLandmarksConnections.HAND_CONNECTIONS

    cap = open_camera(cv2, args.camera, shared=not args.exclusive_camera)
    if cap is None:
        print("Could not open the camera. Is another app (Teams, Zoom, Camera...) using it?")
        return 1
    frame_size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 640, int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 480)
    shared_mode = isinstance(cap, SharedCamera)

    mouse = NullMouse() if args.selftest else PracticeMouse() if args.practice else WinMouse()
    aspect = frame_size[0] / frame_size[1]
    view_size = (640, round(640 / aspect))  # the preview is drawn at this size
    saved_corners = load_corners(aspect=aspect)
    base_corners, base_aspect = saved_corners, aspect  # the calibration and the camera shape it is for
    engine = GestureEngine(mouse, frame_size, scroll_only=args.scroll_only, invert=args.invert,
                           relative=args.relative, corners=saved_corners)
    calib: CornerCalibration | None = None
    want_calibration = args.calibrate and not args.selftest and not args.relative
    paused = threading.Event()
    show = not (args.no_preview or args.selftest)
    announced = args.selftest

    if not args.selftest:
        start_hotkey_thread(paused)

    screen_w = mouse.screen_width()
    screen_h = int(ctypes.windll.user32.GetSystemMetrics(1)) or 1080

    def size_preview(big: bool) -> None:
        if show:  # larger while calibrating, so the instructions are easy to read
            pw = 640 if big else PREVIEW_WIDTH
            ph = round(pw * (view_size[1] + BUTTON_BAR_H) / view_size[0])
            cv2.resizeWindow(WINDOW, pw, ph)
            cv2.moveWindow(WINDOW, max(0, screen_w - pw - 30), max(0, screen_h - ph - 110))

    def start_calibration(now: float) -> CornerCalibration:
        engine.reset()
        size_preview(True)
        print(f"\nCALIBRATION. Starting in {CALIB_READY_SECONDS} seconds. You will be asked for four corners, in this order:\n"
              "  top right, top left, bottom right, bottom left.\n"
              "For each one, put the tip of your index finger there and hold it still for a second\n"
              "until you hear a beep. Go as far into the corner as your hand is still tracked\n"
              "(the white lines on your hand stay visible). Click Cancel to stop.")
        return CornerCalibration(now)

    clicks: list[tuple[int, int]] = []  # clicks on the preview window, in picture coordinates

    def on_mouse(event, x, y, flags, param) -> None:
        if event == cv2.EVENT_LBUTTONDOWN:
            clicks.append((x, y))

    def pending_actions(key: int) -> list[str]:
        """What the user asked for since the last frame, by button or by key."""
        actions = [{ord("p"): "pause", ord("c"): "calibrate", ord("m"): "scroll",
                    ord("q"): "quit", 27: "quit"}.get(key)]
        while clicks:
            x, y = clicks.pop(0)
            actions.append(button_at(x, y, view_size[0], view_size[1] + BUTTON_BAR_H))
        if cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
            actions.append("quit")
        return [a for a in actions if a]

    if show:
        cv2.namedWindow(WINDOW, cv2.WINDOW_NORMAL)
        size_preview(False)
        cv2.setWindowProperty(WINDOW, cv2.WND_PROP_TOPMOST, 1)
        cv2.setMouseCallback(WINDOW, on_mouse)

    t_start = time.monotonic()
    last_ts = -1
    read_failures = 0
    stats = {"frames": 0, "hand": 0, "brightness": 0.0}
    paused_frame = None
    fps_t0, fps_n, slow_warned = time.monotonic(), 0, False

    try:
        while True:
            now = time.monotonic()
            if time_limit and now - t_start > time_limit:
                break

            if paused.is_set():
                if cap is not None:
                    cap.release()
                    cap = None
                    engine.reset()
                    engine.app_pos = None  # no recentring across a pause
                    if calib is not None:
                        calib = None
                        size_preview(False)
                        print("Calibration cancelled.")
                    print("Paused (camera off).")
                if show:
                    if paused_frame is None:
                        blank = np.zeros((view_size[1], view_size[0], 3), dtype=np.uint8)
                        draw_preview(cv2, blank, None, connections, "PAUSED", False)
                        paused_frame = with_buttons(cv2, np, blank, button_labels(True, False, engine.scroll_only))
                    cv2.imshow(WINDOW, paused_frame)
                    actions = pending_actions(cv2.waitKey(100) & 0xFF)
                    if "quit" in actions:
                        break
                    if "pause" in actions:
                        paused.clear()
                    if "scroll" in actions:
                        engine.scroll_only = not engine.scroll_only
                        print(f"Scroll only: {'on' if engine.scroll_only else 'off'}")
                        paused_frame = None
                else:
                    time.sleep(0.15)
                continue

            if cap is None:
                cap = open_camera(cv2, args.camera, shared=not args.exclusive_camera)
                if cap is None:
                    print("Could not reopen the camera; still paused.")
                    paused.set()
                    continue
                print("Resumed.")
                fps_t0, fps_n = time.monotonic(), 0

            ok, frame = cap.read()
            if not ok:
                read_failures += 1
                if read_failures > 60:
                    print("The camera stopped sending images.")
                    return 1
                time.sleep(0.02)
                continue
            read_failures = 0

            frame = cv2.flip(frame, 1)  # mirror, so moving right moves right
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            ts = max(int((now - t_start) * 1000), last_ts + 1)
            last_ts = ts
            result = landmarker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)

            landmarks = result.hand_landmarks[0] if result.hand_landmarks else None
            features = None
            h, w = frame.shape[:2]
            if (w, h) != frame_size:
                # The camera now delivers a different picture size (this happens
                # when it is shared with another app). Adapt, and keep the
                # calibration meaning the same hand positions.
                frame_size, aspect = (w, h), w / h
                view_size = (640, round(640 / aspect))
                paused_frame = None
                engine.set_frame_size(frame_size)
                converted = convert_corners(base_corners, base_aspect, aspect) if base_corners else None
                engine.set_corners(converted if converted and not check_corners(converted) else DEFAULT_CORNERS)
                size_preview(calib is not None)
                print(f"Camera picture is now {w} x {h}.")

            fps_n += 1
            if now - fps_t0 >= 4.0:
                if fps_n / (now - fps_t0) < SLOW_CAMERA_FPS and not slow_warned and not args.selftest:
                    slow_warned = True
                    print(f"Warning: the camera is only giving {fps_n / (now - fps_t0):.0f} images per second, too few for "
                          "gestures. This usually means another app (a call?) is using it at the same time.")
                fps_t0, fps_n = now, 0
            if landmarks and result.hand_world_landmarks:
                features = extract_features(landmarks, result.hand_world_landmarks[0], w, h)
                stats["hand"] += 1

            if calib is not None:  # calibrating: take the corners, leave the mouse alone
                step_before = calib.step
                state = calib.update(features, w, h, now)
                if calib.step != step_before:
                    beep()
                    print(f"  {calib.step}/4 {CORNER_STEPS[step_before][1].lower()}: ok")
                if calib.done:
                    if calib.result:
                        engine.set_corners(calib.result)
                        try:
                            base_corners, base_aspect = calib.result, aspect
                            save_corners(calib.result, aspect=aspect)
                            print("Calibration saved: those four corners are now the corners of your screens.")
                        except OSError as exc:
                            print(f"Calibration is active, but could not be saved for next time: {exc}")
                    else:
                        print(f"Calibration not changed: {calib.error}. Click Calibrate to try again.")
                    calib = None
                    engine.reset()
                    size_preview(False)
                    state = "IDLE"
            else:
                was_off = engine.gestures_paused
                state = engine.update(features, now) if features else engine.no_hand(now)
                if engine.gestures_paused != was_off:
                    beep()
                    print(PAUSED_MESSAGE if engine.gestures_paused else "Gestures on again.")
            stats["frames"] += 1
            if not announced:  # printed after start-up so it lands below the library's log lines
                announced = True
                print(__doc__)
                if args.practice:
                    print("PRACTICE MODE: gestures are shown in the preview but the mouse is not touched.\n")
                left, top, dw, dh = engine.desktop
                if not engine.relative:
                    print(f"Pointer area: {'calibrated' if saved_corners else 'NOT calibrated yet (using a default)'}, "
                          f"mapped onto all screens ({dw} x {dh} pixels). Click Calibrate under the preview to set it.")
                if isinstance(cap, SharedCamera):
                    print("Camera: shared mode. A video call can use the camera at the same time.")
                else:
                    print("Camera: exclusive mode. Other apps cannot use the camera while Hand Mouse runs.")
                print("Running. Use the buttons under the preview; closing this window also quits.")
                if want_calibration:
                    calib = start_calibration(now)
            if args.selftest:
                stats["brightness"] += float(frame.mean())

            if show:
                shown = None if (engine.relative or engine.scroll_only) else engine.corners
                view = frame if (w, h) == view_size else cv2.resize(frame, view_size, interpolation=cv2.INTER_AREA)
                draw_preview(cv2, view, landmarks, connections, state,
                             engine.scroll_only, shown, calib, engine.hold_progress)
                if args.show_numbers and features:
                    fingers = min(features.index, features.middle, features.ring, features.pinky)
                    outlined_text(cv2, view, f"straight {fingers:.2f}  facing {features.facing:.2f}  up {features.upright:.2f}  "
                                             f"spread {features.spread:.0f}", (12, view.shape[0] - 14), 0.6, (255, 255, 255))
                cv2.imshow(WINDOW, with_buttons(cv2, np, view, button_labels(False, calib is not None, engine.scroll_only)))
                actions = pending_actions(cv2.waitKey(1) & 0xFF)
                if "quit" in actions:
                    break
                if "pause" in actions:
                    paused.set()
                if "scroll" in actions:
                    engine.scroll_only = not engine.scroll_only
                    print(f"Scroll only: {'on' if engine.scroll_only else 'off'}")
                if "calibrate" in actions and not engine.relative:
                    if calib is None:
                        calib = start_calibration(now)
                    else:
                        calib = None
                        engine.reset()
                        size_preview(False)
                        print("Calibration cancelled.")
    except KeyboardInterrupt:
        pass
    finally:
        engine.reset()  # lets go of the mouse button if a drag was in progress
        if cap is not None:
            cap.release()
        landmarker.close()
        if show:
            cv2.destroyAllWindows()

    if args.selftest:
        elapsed = max(time.monotonic() - t_start, 1e-6)
        n = max(stats["frames"], 1)
        print(f"camera={frame_size[0]}x{frame_size[1]} mode={'shared' if shared_mode else 'exclusive'} "
              f"frames={stats['frames']} fps={stats['frames'] / elapsed:.1f} "
              f"hand_frames={stats['hand']} brightness={stats['brightness'] / n:.0f}/255")
    return 0


if __name__ == "__main__":
    sys.exit(main())
