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
| Pinch thumb + index, hold, move the hand up / down | Scroll down / up. The further from where you pinched, the faster |
| Quick pinch and release | Left click (two quick pinches = double click) |
| Pinch and hold still about 0.7 s | Right click |
| Quick pinch, then pinch again and hold, then move | Drag / select text; let go to drop |
| Point with the index finger, other fingers curled | Pointer follows the fingertip, across all screens |
| Open hand shown to the camera (palm facing it, fingers up and spread), held 1 s | Switches gestures off; the preview shows "Gestures paused (open hand to resume)". Close or lower the hand, then show the open hand for 1 s again to switch them back on |
| Hand taken away without opening it first, for 4 s | Pointer returns to the centre of the desktop |

Scrolling goes to the window under the mouse pointer.

The open hand only counts when it is clearly shown to the camera, like a "stop"
or "high five". A hand that is merely open, such as one you rest your head on,
is ignored.

## Buttons

Under the camera preview there are four buttons. Click them with the mouse or
with a pinch.

| Button | Action |
|---|---|
| Pause / Resume | Stop and restart gesture control. The camera is off while paused |
| Calibrate | Set the pointer area (see below); becomes Cancel while calibrating |
| Scroll only | On: only scrolling works, no pointer movement or clicks |
| Quit | Close the app |

Keyboard equivalents: `Ctrl+Alt+H` pauses and resumes from anywhere. With the
preview window selected, `P` pause, `C` calibrate, `M` scroll only, `Esc` quit.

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
right, top left, bottom right, bottom left. Put the tip of your index finger on
each one and hold it still for a second until it beeps. Those four points become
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
| `--scroll-only` | Only scroll; never move the pointer or click |
| `--invert` | Hand down scrolls down (joystick style) |
| `--calibrate` | Start with the corner calibration |
| `--relative` | Move the pointer trackpad-style instead of mapping the corners onto the screens |
| `--no-preview` | Do not show the camera preview window |
| `--camera N` | Use camera number N (default 0) |
| `--exclusive-camera` | Take the camera for Hand Mouse alone; calls cannot use it at the same time |
| `--selftest` | Check camera and hand tracking for 4 seconds |
| `--show-numbers` | Show the open-hand measurements (facing, up, spread) in the preview, for tuning |

## Tuning

Speeds, hold times and sensitivities are constants at the top of
`hand_mouse.py`, each with a comment. The ones most likely to need changing:

- `SCROLL_GAIN`, `SCROLL_DEADZONE` for scroll speed and how far the hand must move before scrolling starts
- `POINTER_AVERAGE_SECONDS` for pointer steadiness against lag
- `RIGHT_CLICK_SECONDS`, `DRAG_HOLD_SECONDS`, `OPEN_HAND_HOLD_SECONDS` for the hold times
- `RECENTER_SECONDS` for the return to centre (0 turns it off)
- `OPEN_FACING_MIN`, `OPEN_UPRIGHT_MIN`, `OPEN_SPREAD_MIN` for how clearly the open hand must be shown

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
