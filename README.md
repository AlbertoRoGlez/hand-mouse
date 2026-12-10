# Hand Mouse

Scroll and control the Windows mouse with hand gestures through a webcam.
Built for reading long documents without reaching for the mouse, and for
moving the pointer across several monitors.

Everything runs locally. Camera frames are analysed in memory and are never
saved or sent anywhere.

## Gestures

Show one hand to the camera.

| Gesture | Action |
|---|---|
| Pinch thumb + **index** finger, hold, move the hand up / down | Scroll down / up. The further from where you pinched, the faster |
| Pinch thumb + **index** finger, quick, and release | Left click (two quick pinches = double click) |
| Pinch thumb + **index** finger and hold still about 0.7 s | Right click |
| Close thumb, **index and middle** finger together (three-finger pinch) and move the hand | Drag: move a tab or a window, select text. Open the fingers to drop |
| Move your hand, in any relaxed shape with thumb and index finger apart | Pointer follows the point midway between the tips of thumb and index finger (the white dot in the camera picture), across all screens |
| Open hand shown to the camera (palm facing it, fingers up and spread, **thumb stretched out to the side**), held 1 s | Switches gestures off; the preview shows "Gestures paused (open hand to resume)". Close or lower the hand, then show the open hand for 1 s again to switch them back on |
| Hand taken away without opening it first, for 4 s | Pointer returns to the centre of the desktop |

Scrolling goes to the window under the mouse pointer.

The open hand only counts when it is clearly shown to the camera, like a "stop"
or "high five". A hand that is merely open, such as one you rest your head on,
is ignored.

## Buttons

The Hand Mouse window has five buttons. Click them with the mouse or with a
pinch.

| Button | Action |
|---|---|
| Pause / Resume | Stop and restart gesture control. The camera is off while paused |
| Calibrate | Set the pointer area (see below); becomes Cancel while calibrating |
| Scroll only | On: only scrolling works, no pointer movement or clicks |
| Status bar / Show camera | Switch between the camera picture and a small status bar |
| Quit | Close the app |

Keyboard equivalents: `Ctrl+Alt+H` pauses and resumes from anywhere. With the
Hand Mouse window selected, `P` pause, `C` calibrate, `M` scroll only,
`V` status bar / camera, `Esc` quit.

## Status bar

You do not have to watch your own camera. The Status bar button shrinks the
window to a small bar with two lines: what Hand Mouse is doing ("No hand in
view", "Moving the pointer", "Scrolling down", "Click", "Gestures paused (open
hand to resume)"...) and how it is running (images handled per second, with a
warning when that is too few for gestures). A thin line fills while a pinch or
the open hand is being held. Calibrating brings the camera picture back for as
long as it takes.

Drag the window wherever you like. The view you chose and the position of the
window are saved in `settings.json` and used again on the next start.

## Using it during a video call

Hand Mouse opens the camera in Windows' shared, read-only mode, so a video call
can use the camera at the same time, whichever of the two starts first. In
shared mode Hand Mouse cannot choose the picture size; it adapts to whatever the
call sets and keeps the calibration.

It also helps to turn on Settings > Bluetooth & devices > Cameras > (your
camera) > Advanced camera options > "Allow multiple apps to use camera at the
same time".

Hand Mouse keeps reading your hands during a call, so gestures you make while
talking can click or scroll. Use Scroll only or Pause if that gets in the way.

`--exclusive-camera` goes back to taking the camera for Hand Mouse alone.

## Calibration

Click Calibrate. The app asks for four corners in turn: top
right, top left, bottom right, bottom left. Point at each one with your index
finger, as you do to move the pointer, and hold still for a second until it
beeps. The white dot between thumb and index finger is the point that counts. Those four points become
the four corners of the whole desktop (all monitors). The result is saved to
`calibration.json` and reused on the next start.

## Setup

Requires Windows, Python 3.13 and a webcam.

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Then double-click `Hand Mouse.bat`, or run:

```
.venv\Scripts\python.exe hand_mouse.py
```

No internet connection is needed after setup.

## Options

| Option | Effect |
|---|---|
| `--practice` | Show the preview and detected gestures without touching the mouse |
| `--no-log` | Do not write `hand_log.csv` (see below) |
| `--scroll-only` | Only scroll; never move the pointer or click |
| `--invert` | Hand down scrolls down (joystick style) |
| `--calibrate` | Start with the corner calibration |
| `--relative` | Move the pointer trackpad-style instead of mapping the corners onto the screens |
| `--status-bar` | Start with the status bar instead of the camera picture |
| `--camera-view` | Start with the camera picture, even if the status bar was used last time |
| `--no-preview` | Do not show any window |
| `--camera N` | Use camera number N (default 0) |
| `--exclusive-camera` | Take the camera for Hand Mouse alone; calls cannot use it at the same time |
| `--selftest` | Check camera and hand tracking for 4 seconds |
| `--show-numbers` | Show the live hand measurements (thumb-index gap, index straightness, open-hand facing / up / spread), for tuning |

## Tuning

Speeds, hold times and sensitivities are constants at the top of
`hand_mouse.py`, each with a comment. The ones most likely to need changing:

- `SCROLL_GAIN`, `SCROLL_DEADZONE` for scroll speed and how far the hand must move before scrolling starts
- `POINTER_POINT` for which point of the hand the pointer follows: `"pinch"` (midway between thumb and index tips, so the pointer barely moves when the two close to click) or `"index"` (the index fingertip). Calibrate again after changing it
- `POINTER_AVERAGE_SECONDS` for pointer steadiness against lag. The average shortens to `POINTER_FAST_SECONDS` by itself while the hand is travelling (`TRAVEL_SPEED_ON`), so the pointer keeps up on long moves and is steady for clicks
- `POINT_PINCH_MIN` for how close thumb and index may come before the pointer stops following and waits (a pinch starts at `PINCH_ON`)
- `POINTER_STEADY` for how small a fingertip movement the pointer does not follow at once (in hand lengths; 0.02 is about 2 mm). Larger keeps the pointer still under a shakier hand; smaller lets it follow tinier movements
- `POINTER_CREEP_SECONDS` for how quickly the pointer glides to a small adjustment inside that steady zone (shorter = sooner, but more of a shaking hand shows; 0 = small adjustments are ignored)
- `POINTER_DIRECTED_SECONDS` for how long a movement must keep going one way before the steady zone lets go and the pointer stops trailing behind (0 = it always trails by the zone)
- `GRAB_ON` for how close the second fingertip must be for a three-finger pinch (raise it if a drag is taken for a click or a scroll, lower it if a click or a scroll is taken for a drag), `GRAB_MIDDLE_MIN` for how straight the middle finger must be to count, and `GRAB_JOIN_SECONDS` for how long after the first finger the second may arrive
- `SCROLL_PINCH_OFF`, `SCROLL_RELEASE_SECONDS`, `SCROLL_LOST_SECONDS` for how hard it is to end a scroll by accident (the same idea as the drag settings below)
- `DRAG_PINCH_OFF`, `DRAG_RELEASE_SECONDS`, `DRAG_LOST_SECONDS` for how clearly and how long the fingers must open (or the hand be out of sight) before a drag ends
- `RIGHT_CLICK_SECONDS`, `OPEN_HAND_HOLD_SECONDS` for the hold times
- `RECENTER_SECONDS` for the return to centre (0 turns it off)
- `OPEN_FACING_MIN`, `OPEN_UPRIGHT_MIN`, `OPEN_SPREAD_MIN`, `OPEN_THUMB_MIN` for how clearly the open hand must be shown (lower `OPEN_THUMB_MIN` if pausing is hard, raise it if a relaxed hand pauses by itself)

## Tests

The gesture logic is tested with simulated hand data; no camera is needed.

```
.venv\Scripts\python.exe tests\test_engine.py
.venv\Scripts\python.exe tests\test_calibration_view.py
.venv\Scripts\python.exe tests\test_buttons.py
.venv\Scripts\python.exe tests\test_open_hand.py
```

## Credits

Hand tracking uses [MediaPipe](https://github.com/google-ai-edge/mediapipe)
Hand Landmarker. The model file `models/hand_landmarker.task` is distributed by
Google under the Apache License 2.0.

## The log

While it runs, the app writes what it saw to `hand_log.csv` next to the script: for every picture the
state it chose and a dozen numbers (finger distances, how straight each finger is). No pictures, and it
never leaves the computer. It is there so that the thresholds can be tuned from a real hand when a
gesture is misread. Each run starts a new file and keeps the one before as `hand_log.old.csv`; a file
holds about 20 minutes. Start with `--no-log` to switch it off.
