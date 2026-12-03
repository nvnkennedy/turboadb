# TurboADB

**An Android ADB + scrcpy device toolkit for automotive/embedded Android
(Android Automotive OS / IVI head units) and general Android work.**

TurboADB wraps Google's `adb` and `scrcpy` behind one robust, structured layer
you can drive three ways from a single install:

1. **Python API** — `import turboadb` for scripts and test frameworks.
2. **CLI** — `turboadb …`, fully argument-driven (argparse).
3. **Desktop GUI** — `turboadb-gui`, a full PyQt5 app shipped as a prebuilt
   Windows `.exe` (PyQt5 baked in) so it runs even where PyQt5 has no wheel
   (e.g. Windows ARM64) — **no PyQt5 install required**.

Every action returns a structured result (`CommandResult` / `TransferResult` /
`StreamResult`), with a **safe mode** that returns an `OperationResult` instead
of raising, and a typed exception hierarchy (`ADBError` base). All blocking work
can run on background threads, so it never blocks or crashes the caller.

---

## Table of contents

- [Install](#install)
- [The GUI](#the-gui)
- [Quick start (API)](#quick-start-api)
- [Connecting — USB vs network (Wi-Fi / Ethernet)](#connecting--usb-vs-network-wifi--ethernet)
- [Running shell commands](#running-shell-commands)
- [Live logcat (continuous logs)](#live-logcat-continuous-logs)
- [File transfer (push / pull)](#file-transfer-push--pull)
- [App management](#app-management)
- [Media — screenshot & screen record](#media--screenshot--screen-record)
- [Port forwarding (forward / reverse)](#port-forwarding-forward--reverse)
- [scrcpy mirroring (the visual session)](#scrcpy-mirroring-the-visual-session)
- [Embedding the GUI in your own program](#embedding-the-gui-in-your-own-program)
- [Automotive (Android Automotive OS / IVI)](#automotive-android-automotive-os--ivi)
- [Result objects & error handling](#result-objects--error-handling)
- [CLI reference](#cli-reference)
- [API map](#api-map)
- [Building the GUI exe & releasing](#building-the-gui-exe--releasing)
- [License](#license)

---

## Install

```bash
pip install https://github.com/NVNKENNEDY/turboadb/releases/download/v6.8.0/turboadb-6.8.0-py3-none-any.whl
```

That gives you the Python API, the `turboadb` CLI and `turboadb-gui`. On Windows
the wheel bundles the GUI executable, so `turboadb-gui` works without PyQt5. To
run the GUI from the Python package instead, install the optional GUI dependency:
`pip install "turboadb[gui] @ https://github.com/NVNKENNEDY/turboadb/releases/download/v6.8.0/turboadb-6.8.0-py3-none-any.whl"`. TurboADB is published on GitHub Releases, not on PyPI; the standalone executable is on the same release.

TurboADB needs Google's **platform-tools (`adb`)** and, for mirroring,
**`scrcpy`**. It auto-detects them on your `PATH`, in the Android SDK, or in
common install locations. If they're missing, **let TurboADB fetch them for you**:

```bash
turboadb fetch-tools     # installs adb and scrcpy
turboadb doctor          # shows where adb / scrcpy were found
```

**It's automatic, too.** TurboADB ships neither tool. The first time you run it,
it installs what is missing: through **winget** on Windows (`Google.PlatformTools`
and `Genymobile.scrcpy`, no administrator prompt), and where there is no winget or
it fails, from Google and GitHub into a per-user cache (`~/.turboadb/tools/`).
Disable with **`TURBOADB_AUTO_FETCH=0`** (for offline/CI/locked-down machines),
then install manually with `turboadb fetch-tools`.

- **GUI:** installs automatically on launch (progress bar), or use
  **Tools ▾ → Download and reinstall ADB and scrcpy** in the top bar to refresh.
- **Python:** `turboadb.fetch_tools()` (explicit) or it happens on first device use.

> Why not at `pip install` time? Wheels don't run code on install, and
> downloading during install breaks offline/CI/proxy setups and can hang pip.
> A first-run install (the Playwright model) gives the same "just works" result.

- `adb`: <https://developer.android.com/tools/releases/platform-tools>
- `scrcpy`: <https://github.com/Genymobile/scrcpy>
  (Windows: `winget install scrcpy` · macOS: `brew install scrcpy` · Linux: `apt install scrcpy`)

Override detection any time with `ADBConfig(adb_path=..., scrcpy_path=...)`,
the `TURBOADB_ADB` / `TURBOADB_SCRCPY` environment variables, or the GUI's
Settings dialog.

---

## The GUI

```bash
turboadb-gui            # or: python -m turboadb.gui   (from source)
turboadb-shortcut       # make a Desktop shortcut (Windows)
```

A tabbed, multi-device workspace:

- **Tabbed multi-device sessions** — each device opens in its own tab; tabs are
  closable, movable, and there's a **`+`** new-tab button.
- **Sidebar device manager** — saved targets **plus a LIVE `adb devices`** list
  that auto-refreshes; a **Quick connect** filter box; right-click context menu
  (New / Open / Edit / Duplicate / Delete). Double-click a live device to open it.
  Connected devices are saved as targets automatically (Settings → Startup).
- **Top bar** with the global actions — **Connect**, **ADB server** and **Tools**
  — plus theme, log panel, settings and help icons. The device list hides with
  the ‹ button in its header (or Ctrl+B) and comes back from the › bar on the
  window's left edge; it also hides itself while a device screen is showing. A
  device page has no header row: **Screen ▾**, **Screenshot**, **Reboot ▾** and
  **More ▾** (split view, device health, build details, root and mount, go
  wireless, bugreport) sit at the right end of its section tabs. Icons are colour-coded per
  section and follow the theme.
- **Per-device panels (tabs):**
  - **Terminal** — the Android shell, or **PowerShell** / **CMD** on this PC
    (TurboADB's adb first on PATH, `ANDROID_SERIAL` set), each under a boxed
    two-line welcome banner (the Android one shows the device type). Type
    straight into the terminal; **one Enter runs the command**
    (reliable cooked line-editing, with Up/Down history and Ctrl+C). The
    Android shell runs on a device terminal (`adb shell -t -t`), so output
    streams and Stop sends a real Ctrl+C that keeps the shell, as it does
    inside an `adb shell` typed in PowerShell / CMD. Full
    **native text selection + copy/paste**, **save output to file**, a right-click
    menu (Copy / Paste / Save / Send-key: Tab/Esc/Ctrl-C/D/Z…), scrollback, and
    **auto-reconnect** — after a reboot or unplug it detects the dropped shell and
    reconnects when the device comes back.
  - **Logcat** — live viewer with level, history, tag, regex filter and
    highlight, a Crashes preset, pause, clear, save, and **instant stop**.
  - **Files** — **This PC** and **Device** panes with **Push** / **Pull**, drag
    and drop, open in the PC's own apps (a device file's saves go back to the
    device), new folder / file, a built-in editor, copy / paste, rename, delete
    (Recycle Bin locally, Shift+Delete for good), and a **Transfers** panel:
    overall progress, speed and time left, plus each file's size, progress and
    error, with Retry failed and a copyable report. **New tab** (Ctrl+Shift+T)
    opens more Files tabs on the same device. Rows use the system's own file
    icons. Select with a drag beside the names or Ctrl+A; a refused change
    offers **adb root**, **disable-verity** and **remount**, then retries.
  - **Apps** — install (incl. split APKs), list, uninstall, clear, start, stop.
  - **Device Control** — the device screen (Start screen, or open it in a
    separate window) beside a control centre: Back / Home / Recents, power,
    notifications and settings; volume and **media** (via the active media
    session); one tile each for Wi-Fi / Bluetooth / Mobile data / Airplane /
    Hotspot with On and Off; screen on/off, battery and reboot; **app & web
    shortcuts** (open any URL, web-search, launch Browser / YouTube / Spotify /
    Maps / Play Store / Gallery / Calculator / Camera); and a **text-send box
    that types into the device's focused field** — a keyboard for head units /
    devices with no on-screen keyboard.
  - **Phone** — a **dialler** with a keypad (call / end / answer / open in dialler)
    and a live call-state pill, colour-coded **recent calls** with call back, and
    **SMS messages** with a compose box that opens a draft in the device's
    Messages app, all over adb.
  - **Webcam** — a host USB / laptop camera, local or on a remote Windows PC.
  - **IVI Displays** (cars and multi-display devices) — every display side by
    side and controllable, each stopped until you start it (or Start all, which
    starts them one after another), with Stop all / Rescan, and Maximize /
    Restore on each display.
  - **More ▾ → Root and mount** — `adb root`, `remount`, **Make files
    writable…** (root, disable-verity and remount with the reboots they need),
    `mount -o remount,rw /`,
    `disable-verity` (auto sync + reboot prompt).
  - **Screen** — scrcpy as it runs when started by hand, with a named display picker, shown
    inside Device Control (Windows) or in a separate window from the **Screen ▾**
    menu.
- **Tools ▾ → Check for updates…** updates TurboADB from GitHub Releases when a newer
  version exists (then refreshes adb/scrcpy and restarts); otherwise it checks
  adb/scrcpy and downloads **only if a newer version exists**.
- A dark, color-coded **log dock** at the bottom. With it closed, every action
  still shows in the status bar and a small toast, and errors show a large red
  toast with an alert sound.
- **Settings** (persisted to `~/.turboadb/settings.json`, applied live):
  theme, terminal font + size, default scrcpy video and audio options,
  adb/scrcpy/ffmpeg paths, logcat format, startup behaviour, and the screen
  renderer (scrcpy, or ADB screencap for builds where scrcpy can't run). The
  default pair is Graphite (dark) and Porcelain (light): layered neutral surfaces
  with soft text. Ocean/Sky, Dusk/Lavender, Evergreen/Meadow, Black/White,
  Slate/Mist (cool blue-grey), Night/Paper (warm reading), Mocha/Latte and High
  contrast (dark and light) are extra pairs; the toolbar toggle switches
  between your last dark and last light theme, and terminal and log views stay
  dark in every theme. The status bar is coloured by state (connected, errors,
  warnings, the ADB server and devices).
- **Crash-proof:** a startup-failure native popup + crash log, a global
  exception hook that logs and shows a non-fatal popup, and clean thread
  shutdown when a tab closes.

The window/app icon is an automotive **speedometer** fused with the **Android
robot** and a terminal prompt.

---

## Quick start (API)

```python
from turboadb import ADBHandler, ADBConfig

# USB: the only attached device (or pass serial="..." to pick one)
with ADBHandler() as dev:
    print(dev.shell("getprop ro.build.version.release").text)
    dev.push("app.apk", "/data/local/tmp/app.apk")
    dev.install("app.apk", grant_perms=True)

    # live logs, with a regex match + tee to a file
    dev.logcat(tag="ActivityManager", match=r"ANR|FATAL",
               on_line=print, save_to="boot.log", stop_on_match=True)

    dev.screenshot("shot.png")
    dev.mirror(max_size=1280)            # launch scrcpy
```

The raw adb path is always available at `dev.adb_path`, and any adb command is a
call away: `dev.adb("shell", "wm", "size")`.

---

## Connecting — USB vs network (Wi-Fi / Ethernet)

**USB (local):**

```python
from turboadb import ADBHandler, ADBConfig, list_devices

for d in list_devices():
    print(d)                              # serial, state, model…

with ADBHandler(ADBConfig(serial="emulator-5554")) as dev:
    ...
```

**Network (remote head unit / IVI on the bench LAN):**

```python
# Enable TCP mode once while on USB, then connect wirelessly:
with ADBHandler() as usb:
    usb.tcpip(5555)

with ADBHandler(ADBConfig(host="192.168.1.50", port=5555)) as hu:
    print(hu.shell("getprop ro.build.characteristics").text)
```

**Remote machine (device plugged into another PC — e.g. an RDP/bench host):**

Drive a device that's physically attached to a *different* machine by talking to
that machine's adb server — you see and control the devices attached over there,
with your local files used for push/pull.

```bash
# 1) ON the machine with the device, expose its adb server once:
adb -a nodaemon server start          # listens on all interfaces (port 5037)

# 2) From your machine, point TurboADB at it:
turboadb devices --adb-host 192.168.1.20            # 'adb devices' THERE
turboadb -s SERIAL --adb-host 192.168.1.20 shell -- getprop ro.product.model
turboadb -s SERIAL --adb-host 192.168.1.20 logcat --match "ANR|FATAL"
```

```python
from turboadb import ADBHandler, ADBConfig, remote_devices

print(remote_devices("192.168.1.20"))          # devices on that machine
with ADBHandler(ADBConfig(adb_server_host="192.168.1.20", serial="SERIAL")) as dev:
    print(dev.shell("getprop ro.product.model").text)
    dev.logcat(match="ANR|FATAL", on_line=print)
    dev.mirror()                               # scrcpy via the remote server
```

In the **GUI**: **Connect ▾ → Connect to a device…** → **Remote** — enter the
machine's IP, press **Scan devices there**, pick a device, and it opens a full
tab (Terminal / Logcat / Files / Device Control / Apps …) driven through that
server. Tick **Save this target** to keep it in the sidebar. (Keep it on a
trusted network/VPN — the adb server is unauthenticated; or tunnel 5037 over SSH.)

**Android 11+ wireless pairing:**

```python
dev = ADBHandler(ADBConfig(host="192.168.1.50", port=5555))
dev.pair("192.168.1.50", 37123, "482913")    # host:pairing_port + code
dev.connect()
```

`connect()` auto-runs `adb connect host:port` for network targets, waits for the
device, and verifies it's `device` (not `unauthorized`/`offline`) with a clear,
actionable error if not. A device that has not authorised this PC yet is waited
for (up to `connect_timeout`) while you accept its "Allow USB debugging?" prompt.

---

## Running shell commands

```python
res = dev.shell("pm list packages -3")
print(res.ok, res.exit_code, res.duration)
for line in res.lines:
    print(line)

dev.shell("settings put global development_settings_enabled 1", check=True)
dev.shell("svc power stayon true", su=True)      # as root, through the device's su

# an interactive shell session (used by the GUI terminal, usable in scripts)
sh = dev.open_shell()
sh.send_line("top -n 1")
import time; time.sleep(1)
print(sh.read().decode(errors="replace"))
sh.close()
```

---

## Live logcat (continuous logs)

Stream logcat **live, line by line**, cleanly formatted, with regex matching,
match callbacks, stop-on-match, and tee-to-file — plus tag/priority filters and
buffer selection.

```python
# tag + minimum priority, collect ANR/FATAL, save everything, stop on first hit
res = dev.logcat(tag="ActivityManager", priority="I",
                 match=r"ANR|FATAL", on_match=lambda l: print("HIT:", l),
                 save_to="session.log", stop_on_match=True,
                 buffers=["main", "system", "crash"], clear_first=True)
print(res.lines, "lines,", len(res.matches), "matches")

# arbitrary streaming command + a stop event from another thread
import threading
stop = threading.Event()
dev.logcat(on_line=print, stop_event=stop)       # stop.set() to end

dev.logcat_clear()                                # adb logcat -c
```

`fmt=` sets the `-v` format (default `threadtime`); `dump=True` does `-d`
(dump current buffer and exit); `tag="A, B"` takes several tags (each exact,
everything else silenced); `filterspecs=[...]` passes explicit `TAG:LEVEL`
specs as logcat takes them (add `"*:S"` to silence the other tags);
`package=`/`pid=` keep one app's lines (Android 7+). Lines are ANSI/control-char
cleaned by default (`clean=True`). If adb logcat itself fails before printing a
line, `logcat()` raises `ADBCommandError` with adb's message; a later failure is
on the result (`res.exit_code`, `res.stderr`), and `grep=` never hides it.
`ADBHandler.logcat_args(...)` returns the argument list without running
anything.

---

## File transfer (push / pull)

Files **and** folders, with a live percent callback (the GUI shows a progress
bar):

```python
dev.push("local_dir/", "/sdcard/local_dir", on_progress=lambda p: print(p, "%"))
dev.pull("/sdcard/Download", "out/", on_progress=print)

tr = dev.push("big.bin", "/data/local/tmp/big.bin")
print(tr.human_size, tr.human_speed, tr.duration)   # 12.0 MB 48.0 MB/s 0.25
```

---

## App management

```python
dev.install("app.apk", replace=True, grant_perms=True)        # adb install -r -g
dev.install_multiple(["base.apk", "split_config.en.apk"])     # split APKs
dev.uninstall("com.example.app", keep_data=False)

dev.list_packages(third_party=True)              # -> ["com.foo", ...]
dev.clear_app("com.example.app")                 # pm clear
dev.start_app("com.example.app")                 # launcher intent
dev.start_activity("com.example.app/.MainActivity")
dev.stop_app("com.example.app")                  # am force-stop
dev.grant("com.example.app", "android.permission.CAMERA")
dev.revoke("com.example.app", "android.permission.CAMERA")
print(dev.current_activity())                    # foreground component
```

---

## Media — screenshot & screen record

```python
dev.screenshot("shot.png")                       # exec-out screencap -p
png_bytes = dev.screenshot()                     # raw PNG bytes if no path

# record on-device, then pull it (stop early with a stop_event)
dev.screen_record("clip.mp4", time_limit=20, size="1280x720", bit_rate="8M")
```

---

## Port forwarding (forward / reverse)

Stoppable handles (`adb forward` / `adb reverse`):

```python
fwd = dev.forward("tcp:9222", "localabstract:chrome_devtools_remote")
# ... use 127.0.0.1:9222 on the host ...
fwd.close()                                       # adb forward --remove

with dev.reverse("tcp:8000", "tcp:8000"):         # device reaches your PC:8000
    ...
print(dev.list_forwards())
```

---

## scrcpy mirroring (the visual session)

Launch real-time screen mirroring + control — the visual analog of opening a
remote desktop for a host:

```python
from turboadb import ScrcpyOptions

sess = dev.mirror(max_size=1280, bit_rate="8M", stay_awake=True)
# ... a scrcpy window is now mirroring & controlling the device ...
sess.stop()

# full control via ScrcpyOptions (crop is great for IVI displays):
opts = ScrcpyOptions(crop="1920x1080:0:0", display_id=0,
                     record="drive.mp4", turn_screen_off=True)
dev.mirror(opts)
```

---

## Embedding the GUI in your own program

The whole TurboADB app can live inside a window of your own program and be driven
from it through a small control API (JSON over HTTP on 127.0.0.1, with a token):
PyQt5, PySide6, PyQt6, Qt C++, Python Tk, wxPython, C# WinForms and WPF, Win32,
Delphi or Electron. It runs as a process of its own, fills the area you give it,
follows its size, keeps its dialogs in front of your window and closes with it.
It has been tested inside PyQt5, PySide6, PyQt6, Tk, wxPython, WinForms, WPF,
plain Win32 and Electron programs.

```python
from turboadb.embed_qt import TurboADBWidget      # PyQt5, PySide6, PyQt6 or PySide2

view = TurboADBWidget(hide=("menubar",))
view.started.connect(lambda: view.client.open("R58M12345", page="files"))
layout.addWidget(view)
```

From another language, start `TurboADB-x.y.z-win64.exe --embed-into <window handle>
--api-port 0 --handshake-file <file>` and call the API. [EMBEDDING.md](https://github.com/NVNKENNEDY/turboadb/blob/main/EMBEDDING.md) has the
whole API, and examples for Python, Delphi and C#.

## Automotive (Android Automotive OS / IVI)

```python
with ADBHandler(ADBConfig(host="192.168.1.50")) as hu:
    info = hu.device_info()
    print(info["manufacturer"], info["model"], "Android", info["android_version"])
    if hu.is_automotive():
        print("This is an Android Automotive OS head unit.")

    # head units expose several displays (center stack, cluster, passenger):
    for d in hu.list_displays():
        print("display", d["id"], d["size"])
    hu.mirror(display_id=2)                  # mirror a specific IVI display

    # the head unit's sound as car playback, as its own batch files start scrcpy
    # (--audio-source=playback --audio-dup --require-audio):
    hu.mirror(ScrcpyOptions().use_automotive_audio())
```

`device_info()` includes an `automotive` flag and a `kind` from `device_kind()`:
`automotive` (the Android Automotive feature or build characteristic),
`headunit` (ordinary Android with no telephony and a landscape display), `tv`,
`watch`, `tablet` or `phone`, with the evidence in `kind_reason`. Both car kinds
set `automotive`, so you can branch IVI-specific flows; the GUI forwards such a
screen's sound as car playback and shows the type in the terminal banner.

**In the GUI**, automotive devices (and any device with several displays) get an
**IVI Displays** tab that shows every discovered display side by side.
Each tile is a real, controllable screen with Start / Stop, Separate window,
Screenshot and Record. Every display starts stopped — opening the tab, a rescan
or a newly found display never starts one — so start the ones you need, or
**Start all** to start them one after another; **Maximize** shows one display (Esc restores), and **Start all**, **Stop all** and
**Rescan** sit at the top (**Device Control → Options → All displays** opens it).
The Device Control display picker lists every display with its name and size as
soon as the device connects. The screen starts scrcpy as it runs when it is
started by hand: its own video, renderer and audio defaults (audio is on or off;
a head unit's is car playback). If a mirror fails, the log window shows scrcpy's
own error and the exact command.

**Why scrcpy sometimes fails on IVI — and what TurboADB does about it**

| Symptom on a head unit                    | TurboADB's fix                                   |
|-------------------------------------------|--------------------------------------------------|
| Black screen / wrong screen mirrored      | `list_displays()` + `display_id=` to pick the right one |
| "Could not open video stream" / encoder error | scrcpy's own error is shown; scrcpy retries at a smaller size by itself; `video_codec="h264"` when you want to try it |
| Audio capture is unavailable on Android <11 | TurboADB continues with video; disable Audio or use an Android 11+ device |
| Bandwidth/lag over Wi-Fi                   | `max_size=`, `bit_rate=`, `max_fps=`             |

---

## Result objects & error handling

Every operation returns a structured result:

| Result          | Key fields / props                                              |
|-----------------|----------------------------------------------------------------|
| `CommandResult` | `.ok`, `.exit_code`, `.stdout`, `.stderr`, `.duration`, `.text`, `.lines` |
| `TransferResult`| `.size_bytes`, `.duration`, `.files`, `.human_size`, `.human_speed` |
| `StreamResult`  | `.lines`, `.matches`, `.matched`, `.saved_to`                  |
| `OperationResult`| `.success`/`bool`, `.value`, `.error`, `.unwrap()` (safe mode) |

**Raise mode (default)** — great for test automation:

```python
try:
    dev.shell("false", check=True)
except ADBError as exc:
    print("failed:", exc)
```

**Safe mode** — great for GUIs (never throws):

```python
dev = ADBHandler(cfg, safe=True)
res = dev.install("app.apk")
if res:                      # OperationResult is falsy on failure
    print("ok:", res.value)
else:
    print("error:", res.error)
```

Exception hierarchy (catch `ADBError` for everything):
`ADBNotFoundError`, `ADBConnectionError`, `ADBTimeoutError`,
`ADBNotConnectedError`, `ADBCommandError`, `ADBTransferError`,
`ADBInstallError`, `ScrcpyError`. A command that runs out of time keeps what it
printed: `ADBTimeoutError.result` is its `CommandResult` (exit code -1).

---

## CLI reference

The complete reference, with every option and example, is at
<https://github.com/NVNKENNEDY/turboadb/blob/main/CLI.md> and
<https://nvnkennedy.github.io/turboadb/cli.html>.

```
turboadb doctor                      # is adb / scrcpy installed?
turboadb fetch-tools [--adb-only|--scrcpy-only --force]   # download into the cache
turboadb upgrade-tools [--check]     # update adb/scrcpy only if a newer version exists
turboadb devices                     # list attached/known devices
turboadb info        [-s S]          # device identity / build / automotive flag
turboadb state | serialno | ip | wait [SECONDS]   [-s S]
turboadb targets list | add NAME usb|network|remote ADDRESS [SERIAL] | remove NAME | export F | import F
turboadb shell       [-s S] [-- CMD…] [--su --all --batch FILE --keep-going]   # no CMD: interactive
turboadb adb         [-s S] -- ARGS…     # any adb command for this device
turboadb logcat      [-s S] [--tag T --priority I --filter TAG:LEVEL --crashes --grep RE --match RE --save F --clear --dump --tail N]
turboadb logcat-clear[-s S]
turboadb push        [-s S] LOCAL REMOTE
turboadb pull        [-s S] REMOTE LOCAL
turboadb ls [PATH] | mkdir PATH… | touch PATH… | rm [-r] PATH… | mv [-f] SRC DST | cp SRC DST | stat PATH   [-s S]
turboadb edit        [-s S] PATH [--editor "code --wait"]   # edit a device text file locally
turboadb install     [-s S] APK [APK…] [--grant --downgrade --no-replace --test]
turboadb uninstall   [-s S] PKG [--keep-data]
turboadb packages    [-s S] [--third-party --system --enabled --disabled --path] [FILTER]
turboadb clear       [-s S] PKG
turboadb start|stop  [-s S] PKG
turboadb start-activity [-s S] PKG/.Activity [--action A --data URI --es K V --ei K V --ez K V]
turboadb activity | grant PKG PERM | revoke PKG PERM   [-s S]
turboadb displays    [-s S] [--method auto|adb|scrcpy]
turboadb screenshot  [-s S] PATH [--display N]
turboadb record      [-s S] PATH [--time-limit 30 --size 1280x720 --bit-rate 8M --display N --continuous]
turboadb forward     [-s S] LOCAL REMOTE [--no-wait] | --list | --remove SPEC | --remove-all
turboadb reverse     [-s S] REMOTE LOCAL [--no-wait] | --list | --remove SPEC | --remove-all
turboadb scrcpy      [-s S] [--display-id N --automotive-audio --max-size 1280 --bit-rate 8M --record F --log F --wait …]
turboadb connect     HOST:PORT
turboadb restart-server               # kill+start adb server (device-not-visible fixes)
turboadb disconnect  [HOST:PORT]
turboadb tcpip       [-s S] [PORT]
turboadb pair        HOST:PAIRPORT CODE
turboadb wireless    [-s S] [PORT]           # USB device -> Wi-Fi adb in one step
turboadb discover    [--connect]             # find wireless-debugging devices (mDNS)
turboadb reboot      [-s S] [recovery|bootloader|fastboot|sideload] [--wait --wait-timeout 180]
turboadb root | unroot | mount-rw [PATH]   [-s S]
# device controls (same as the GUI's Device controls panel):
turboadb key         [-s S] KEY… [--longpress --display N]   # home|back|recents|vol_up|play_pause|…
turboadb text        [-s S] [--display N] hello world        # type into the focused field
turboadb tap         [-s S] [X Y] [--display N]
turboadb swipe       [-s S] X1 Y1 X2 Y2 [--ms 200 --display N]
turboadb scroll      [-s S] up|down|left|right [--display N]
turboadb media       [-s S] play-pause|next|previous|stop
turboadb brightness  [-s S] 0.6 | --get | --level N | --step N
turboadb notifications [-s S] expand|collapse
turboadb wifi|bluetooth|airplane|hotspot|mobile-data|screen  [-s S] on|off
turboadb open        [-s S] youtube.com | youtube|maps|spotify|browser|play-store
turboadb search      [-s S] weather today
turboadb settings | camera | gallery | calculator | close-apps   [-s S]
turboadb battery | health [--full -o F] | build-info [--full -o F] | getprop [NAME]   [-s S]
turboadb bugreport   [-s S] [PATH]
turboadb remount | disable-verity [--reboot] | enable-verity [--reboot]   [-s S]
turboadb tap-burst X Y [--count N] [--rate R] [--duration S] [--method auto|input|events]
turboadb touch-device | access | make-writable | stop-server                  [-s S]
# phone:
turboadb dial NUMBER | call NUMBER | answer | end-call | call-state   [-s S]
turboadb call-log [--limit N] | sms [--limit N] | send-sms NUMBER message…  [-s S]
turboadb phone-support [-s S]          # telephony + the dialler / call / SMS apps it has
# sharing and maintenance:
turboadb serve [--startup-task | --uninstall-startup | --status | --stop]   # share this PC's devices
turboadb deploy-serve HOST [HOST…] -u USER [--ssl --test --password-stdin]  # turboadb[winrm]
turboadb self-update [--check]        # upgrade TurboADB, then adb/scrcpy
turboadb shortcut                     # desktop / Start-menu shortcut (Windows)
turboadb gui                          # launch the desktop GUI
```

`-s` accepts a USB serial, a `host:port` network target, or `@NAME` for a saved
target. `--timeout` also sets how long a push or pull may go without progress,
and `--scrcpy-path` picks the scrcpy executable. Add `--json` for machine-readable output. Examples:

```bash
turboadb -s 192.168.1.50:5555 shell -- dumpsys power | findstr mWakefulness
turboadb logcat --tag ActivityManager --priority I --match "ANR|FATAL" --save boot.log
turboadb install base.apk split_config.en.apk --grant
turboadb screenshot dash.png
turboadb scrcpy --max-size 1280 --bit-rate 8M
```

Other console scripts: `turboadb-gui`, `turboadb-docs`, `turboadb-shortcut`.

---

## API map

```
turboadb
├── ADBHandler(config=ADBConfig|None, *, serial=, safe=, quiet=, log_callback=)
│   ├── connect() / disconnect() / is_connected / get_state() / wait_for_device()
│   ├── tcpip(port) / connect_tcp(host, port) / pair(host, port, code)
│   ├── reboot(mode) / root() / unroot() / remount()
│   ├── getprop(name?) / device_info() / device_kind() / is_automotive()
│   ├── shell(cmd, su=, check=) / shell_many() / open_shell() -> ShellSession
│   ├── iter_lines(args) / stream(args, …) / logcat(…) / logcat_clear()
│   ├── push(local, remote, on_progress=) / pull(remote, local, on_progress=)
│   ├── install() / install_multiple() / uninstall() / list_packages()
│   ├── clear_app() / start_app() / start_activity() / stop_app()
│   ├── grant() / revoke() / current_activity()
│   ├── keyevent(name|code) / input_text(text) / tap() / swipe()
│   ├── set_wifi() / set_bluetooth() / set_airplane() / set_hotspot() / screen_on/off()
│   ├── remount() / mount_rw() / disable_verity() / enable_verity()
│   ├── screenshot(path?) / screen_record(path, …)
│   ├── forward(local, remote) / reverse(remote, local) -> ForwardHandle
│   ├── list_forwards() / remove_all_forwards()
│   ├── list_displays()  ·  mirror(options?|**opts) -> ScrcpySession
│   └── adb(*args)  ·  adb_path  ·  serial
├── ADBConfig / ScrcpyOptions
├── Device / list_devices() / first_online()
├── launch_scrcpy() / ScrcpySession
├── find_adb() / find_scrcpy() / adb_available() / scrcpy_available() / diagnose()
├── fetch_tools() / download_platform_tools() / download_scrcpy() / tools_dir()
├── CommandResult / TransferResult / StreamResult / OperationResult / strip_ansi
└── ADBError + ADBNotFoundError / ADBConnectionError / ADBTimeoutError /
    ADBNotConnectedError / ADBCommandError / ADBTransferError /
    ADBInstallError / ScrcpyError
```

---

## Building the GUI exe & releasing

```bash
python scripts/make_icon.py        # (re)generate the icon
python scripts/build_exe.py        # -> dist/TurboADB-<version>-win64.exe
# release.py bundles that exe into the wheel (building it when dist/ has none):
python scripts/release.py patch    # bump -> test -> exe -> build -> twine check -> upload
```

`turboadb-gui` runs from the installed package when PyQt5 is available
(`turboadb[gui]`) and otherwise starts the executable bundled in the wheel
(`turboadb/bin/turboadb-gui.exe`). The same executable is attached to the GitHub
Release, whose page shows that version's section of `CHANGELOG.md`
(`python scripts/release_notes.py` prints it). Pushing a `v*` tag builds the exe,
the wheel and the source archive (about 60 MB each, because both carry the exe)
and attaches them to that release. `scripts/release.py` builds the same files
locally; it supports `--rebuild-exe` to rebuild the executable first, and
`--no-exe` for a lean package.

---

## Troubleshooting (incl. Remote Desktop / RDP)

**Running TurboADB on a machine you reach over RDP**

- **adb works over RDP** — it's just a local process on the RDP host. But a device
  plugged into *your* laptop is **not** visible on the remote host unless USB is
  redirected. Easiest path — in the GUI use **Connect ▾ → Connect to a device…**
  → **Network** (or `turboadb connect HOST:5555`):
  - **Network adb** (recommended for IVI/head units): on the device do
    `adb tcpip 5555` once over USB, then connect by IP from the RDP host — no USB
    redirection needed. Android 11+: **Connect ▾ → Pair device (Android 11+)…**.
  - If a device is plugged into the remote host but shows offline/missing, use
    **Connect ▾ → Restart ADB server** (or `turboadb restart-server`) — that clears
    the common adb-version-mismatch that hides devices.
  - Or enable **USB redirection** in your RDP client (mstsc → Local Resources →
    More → your device).
- **scrcpy over RDP** runs as scrcpy does by itself, at the display's full size. If
  it cannot use the session's graphics (scrcpy says it could not create its
  renderer), tick **Options → Software rendering**, or open it in a separate window.

**"scrcpy won't work" on a head unit** → pick the right display from the display
picker in Device Control (see the automotive table above); the log window shows
scrcpy's own error and the exact command, the same scrcpy you can start by hand.

**adb not found / outdated** → `turboadb doctor` shows what's resolved;
`turboadb upgrade-tools` updates to the latest only if newer; set
`TURBOADB_AUTO_FETCH=0` to stop automatic downloads.

## License

Copyright © 2026 Naveen Daniel Kennedy. TurboADB is free software under the
[GNU General Public License version 3](https://github.com/NVNKENNEDY/turboadb/blob/main/LICENSE), with no warranty. The Windows app
contains PyQt5 (GNU GPL v3) and Qt (GNU LGPL v3); see the
[third-party notices](https://github.com/NVNKENNEDY/turboadb/blob/main/turboadb/licenses/THIRD-PARTY-NOTICES.md).
