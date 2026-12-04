# Changelog

All notable changes are recorded here. Versions follow
[semantic versioning](https://semver.org/).

## 7.1.1

### Fixed

- **A head unit's IVI Displays page no longer sets the window's minimum
  height.** Its display tiles, two rows of them, were the minimum height of
  TurboADB's whole window as soon as a head unit's tab was open: about 720 px
  for the page alone (6.8.0: 734 px), so with the menus, the toolbar and the
  status bar the window could not fit a 1366 × 768 screen. The tiles now scroll
  when the window is shorter (or narrower) than they need, and the window's
  minimum is that of a phone's tab: 676 × 340 of TurboADB's pixels inside a host
  program, measured with a head unit's tab open.
- **A running display's screen stays inside the page while it scrolls.**
  scrcpy's window lies over its tile in a window of its own; it is now cut to
  the part of the tile that shows, hidden while the tile is out of sight, and
  whole again once the tile is back in view.

### For a program that holds TurboADB

- Nothing changes in the control API, its events, the page and part names or
  `turboadb.embed` / `turboadb.embed_qt`. The `min_size` event reports the
  smaller minimum (676 × 340 at 100 % with a head unit's tab open; 7.1.0:
  676 × 723).

## 7.1.0

### Changed

- **The menu bar has its own row again, with the toolbar under it.** 7.0.0 put
  the menus and the toolbar in one thin row; now the menu bar has its normal
  height and the toolbar sits on a row of its own, starting with Connect ▾ as
  the ribbon did. Everything else of 7.0.0's layout stays. On a 1366 × 768
  screen a page gets 1340 × 607 pixels (6.8.0: 1076 × 578).
- **TurboADB is installed from PyPI**: `pip install turboadb`, or
  `pip install "turboadb[gui]"` for the GUI's Python code. The README (which is
  also the PyPI page), the package's README, the website and the CLI reference
  say so; 7.0.0's said it was not on PyPI. Each GitHub Release keeps the same
  wheel and the Windows app.
- The README's version notes are short again.

### Fixed

- **Device Control in split view** (More ⋯ › Split view): its controls column
  was cut off at the pane's right edge when the pane was narrower than the
  screen and the controls need (a half of a 1366 px window). Its pane now gets
  that width, and the pane beside it gives way while it keeps 300 px. Where
  there is no such room (a narrow window or host area, or a pane dragged
  narrow) the controls fold and the screen gets the pane; the sliders button
  shows them again by making the screen smaller, so nothing is cut off.

### For a program that holds TurboADB

- Nothing changes: the parts, their names (`ribbon` / `toolbar`, `sidebar` /
  `tree`), the control API and its events are those of 7.0.0. With the menu bar
  hidden the toolbar keeps its row, as in 6.x. The minimum size did not grow.

## 7.0.0

### Changed

- **A new look, and more room for the pages**: TurboADB now works like a
  session manager with a tree of sessions and tabs. Every feature, menu item,
  shortcut, page and CLI command of 6.8.0 is still there, and a program that
  holds TurboADB keeps working unchanged (see "For a program that holds
  TurboADB" below).
- **One top row for the menus and the toolbar.** The ribbon is now a compact
  toolbar beside File, View, Themes, Device, Tools and Help (30 px instead of
  78 px). It keeps the ribbon's three menus (Connect ▾, ADB server ▾, Tools ▾)
  and its right-hand buttons (light / dark, log, settings, help), and adds one-click
  New target, Discover (Wi-Fi devices), Pair and Run on all, which stay in the
  menus too. Below 1180 px of window width its buttons show their icons only.
- **A session tree instead of the two sidebar boxes**: Connected, Saved targets
  and Recent, each a branch that opens and closes. Search / quick connect, + and
  « are at its top as before, the device rows keep the serial and state on a
  second line, and the saved targets' right-click menu is the same.
  - **Folders for saved targets** (new): right-click a target › Move to folder ›
    New folder…, or an existing one; a click opens or closes a folder;
    right-click a folder to rename or remove it (its targets stay). The folder is
    the `folder` field of the target in `sessions.json`; older files load as
    they are, and Export / Import keep it.
  - **Recent** (new): the last eight devices and terminal sessions opened, with
    when; a double-click opens one again.
- **The tree folds to a 26 px rail while a device tab is open**, so the page
  gets the window's width; the rail shows each connected device's icon and
  state (a click opens it), and › or Ctrl+B brings the tree back. The pin in the
  tree's header keeps it open instead (it then folds only while a device screen
  shows, as before). Closing the last device tab brings a folded tree back.
- **Device tabs show what the device is and its state**: a phone, head unit,
  tablet, TV, emulator or terminal session icon (from `ro.build.characteristics`
  and the serial) with a dot (green connected, amber connecting or waiting, red
  failed), and the open tab has a stripe in the device's colour. The tree and
  the rail remember a device's kind for the next time.
- **Slimmer rows**: device tabs 32 px, the page row 32 px (each page underlined
  in its own colour), the status bar 27 px. Screenshot, Reboot ▾ and More ▾ are
  icon buttons beside Screen ▾, so every page fits the row (6.8.0 hid Phone and
  IVI Displays behind scroll arrows on a 1366 px screen).
- **Page toolbars on one row**: the Terminal's Copy, Paste, Save, Clear, Restart
  shell and Restart ADB, Logcat's Crashes, Clear and Save, and Files' New folder,
  New file, Open, Edit, Copy, Paste and Rename are icons with their name as tooltip
  (and accessible name); Files' shortcut hint line is behind the ? in its folders
  row.
- On a 1366 × 768 screen a page now gets 1340 × 647 pixels instead of 1076 × 578.
- **New icons**: one two-tone set, a soft wash of each icon's colour under its
  outline; each page and device kind keeps one colour everywhere.

### Added

- **Work area (F11, or ⛶ beside the tabs)**: only the device tabs and their
  pages; F11 or ⛶ again brings back what showed before.

### For a program that holds TurboADB

- Nothing to change. `turboadb.embed`, `turboadb.embed_qt`, the handshake, every
  control API request and event, and the page names are those of 6.8.0.
- The part names stay: `ribbon` hides the toolbar and `sidebar` the session tree.
  `toolbar` and `tree` name the same parts (`--hide`, `POST /v1/ui`,
  `set_ui(...)`), and `GET /v1/ui` reports both names.
- With the menu bar hidden and the toolbar shown, the toolbar has the top row to
  itself; with both hidden there is no top row.
- The window's minimum size did not grow: Device Control still needs 720 × 348
  of TurboADB's pixels (900 × 435 device pixels at 125 %); a `min_size` event
  says so as before.
- A host that leaves the tree shown sees it fold to the rail when a device tab
  opens, as `set_ui(sidebar=False)` on `tab_opened` already did; `set_ui(sidebar=True)`
  shows it again.

## 6.8.0

### Changed

- **The screen starts scrcpy as it runs when it is started by hand.** An
  embedded screen could stop updating its picture while touches still reached
  the device, where a scrcpy started by hand on the same head unit ran
  smoothly: TurboADB asked for things scrcpy does not do by itself. The
  screen's scrcpy now gets only the device's serial, the display picked in the
  display list (none for the default display), the window flags that let
  Device Control find and place its window (`--window-title`,
  `--window-borderless`, `--window-x/-y` off screen until it is placed, and
  `--raw-key-events`, without which digits and punctuation typed into an embedded
  window never reach the device),
  and the audio. Gone: `--render-driver=opengl` (and the switches to scrcpy's
  default renderer and to software rendering when a renderer failed), the 16M
  bit rate and the head units' 16M cap, the Displays tab's shared bit rate and
  the restart of a maximized display "at full quality", `--stay-awake` by
  default (Settings › scrcpy › Keep device awake is now off until ticked), and
  the IVI **Compatibility mode** (H.264, audio off): the Options checkbox, the
  Screen ▾ entry "Open screen in compatibility mode" and the retry
  "retrying with IVI-compatible video". A failed start is tried once more with
  the very same command, then scrcpy's own error is shown. Options › Software
  rendering and the UHID keyboard stay, as boxes the user ticks.
- **Audio is on or off.** On for a head unit (Android Automotive or an
  infotainment head unit, as TurboADB detects it): exactly
  `--audio-source=playback --audio-dup --require-audio`, as the head units'
  own batch files start scrcpy (6.7.0 added `--audio-buffer=50`, which is
  scrcpy's own default anyway: no longer given). On for any other device: no
  audio option at all, scrcpy's default. Off: `--no-audio`. Changing it while
  a screen runs starts that screen again by itself, in place (the same display
  and window, in a second or two), from the speaker button, Options or
  Settings › scrcpy › Audio (every open screen); a screen started before the device was
  known to be a head unit is started again with its car audio. The audio
  source list (Options and Settings) and Settings › scrcpy's audio codec, bit
  rate, latency, PC playback buffer and "Keep sound playing" are gone.
- **Recording is scrcpy's own `--record`.** Record starts the running screen
  again with `--record <file>.mp4` (video and sound in one MP4, as scrcpy
  records), and Stop recording closes that scrcpy, so it finishes the MP4, and
  starts the screen again without it: one scrcpy, one encoder on the device.
  With no screen running, Record starts the screen recording. The second,
  windowless scrcpy that recorded beside a live screen is gone, and with it its
  fallback to the device's `screenrecord`; with the ADB screencap renderer the
  device still records (`screenrecord`), as no scrcpy runs there.
- **Settings › scrcpy** keeps the screen renderer, Keep device awake, Turn
  device screen off and Audio. Max size, Video quality (bit rate) and Video
  codec are gone; a value an older settings file holds for them, or for the
  audio options above, is read and ignored.
- **The log says one line a start:** the scrcpy and the adb that run and the
  audio options, e.g. `scrcpy 3.3.4 (…\scrcpy.exe) with adb 36.0.0
  (…\adb.exe), audio: --audio-source=playback --audio-dup --require-audio`.
  The Remote Desktop and software-rendering tips are no longer logged.
- **The CLI follows the same rule.** `turboadb scrcpy` adds nothing that is
  not asked for: `--stay-awake` is now an option (it was on unless
  `--no-stay-awake`), and `--compat` is still accepted from older scripts but
  changes nothing (a note says so). `--automotive-audio` is the three options
  above. `turboadb audio` and `AudioCapture` record with the same three
  options, plus `--no-video --no-window --no-control` as before; their output,
  events and exit codes are unchanged. In Python, `ScrcpyOptions()` now adds
  no option (`stay_awake` defaults to False), `AUTOMOTIVE_AUDIO_ARGS` holds the
  three options, and `ADBHandler.mirror(compat=…)` is accepted and ignored.

### Fixed

- **Settings › adb & scrcpy (versions, updates)… opens in front of Settings,
  and can be used while Settings is open.** It opened as a window of the main
  window, behind the modal Settings dialog, so nothing in it could be clicked
  until Settings was closed (also with TurboADB embedded in another program's
  window). Opened from Settings it is now Settings' own window; when Settings
  closes it stays open, the main window's again. Opened from the main window's
  menus it is as before: one window, brought to the front.

## 6.7.0

### Changed

- **The newest adb and scrcpy run, also over a path set in Settings.** A path
  in Settings › Tools used to run as it was, so an update of TurboADB's own
  copy never took effect and an older scrcpy kept running. Now the newest
  release of that copy and TurboADB's own (its tools folder's, winget's) runs,
  read from the executables; the Settings one wins a tie. Settings › Tools ›
  **Use exactly this copy** keeps the Settings one whatever else is newer (and
  the automatic update then leaves it alone). Why the Settings copy does not run
  is logged once and shown by `turboadb version` / `tools status` (`note`,
  `pinned`). `TURBOADB_ADB` / `TURBOADB_SCRCPY` still run as they are.
- **A device tab starts the scrcpy Settings names now.** A tab kept the scrcpy
  path it was opened with, so after Settings named another one its screen went
  on starting the old scrcpy while `turboadb audio` used the new one. Every
  screen start now asks which scrcpy runs. A changed tool path is logged as
  "scrcpy path" (it read "screen options"), with the copy that runs from the
  next start.
- **A head unit's screen forwards its sound.** Compatibility mode, on by itself
  for head units, forwarded audio only for the source "Car playback
  (automotive)"; with the default source ("Whole device output") a screen had no
  sound and said nothing. On a head unit (automotive, or in Compatibility mode)
  the device's sound is now captured as car playback, exactly
  `--audio-source=playback --audio-dup --require-audio --audio-buffer=50`; the
  microphone and the other sources are used as chosen. Every start says in the
  log what audio it asked scrcpy for, with the arguments, or why it has none. A
  device that refuses audio still gets its screen without it.

### Fixed

- **scrcpy updates where GitHub's API is blocked or its limit is used up.**
  Only `api.github.com` was asked, and a corporate network that shares GitHub's
  limit for unsigned requests (60 an hour) among everyone, or blocks that host,
  left scrcpy at its old release with "could not reach scrcpy's GitHub
  releases". scrcpy's newest release is now also read from github.com's release
  page, whose redirect names it; the zip and `SHA256SUMS.txt` are downloaded
  from that release's own addresses and verified as before. After GitHub says
  when its limit resets, its API is not asked again before then.
- **The Windows network settings.** On Windows, what Python's own client cannot
  reach (a proxy from a configuration script or automatic detection, a proxy
  that asks for this account's sign-in) is read once more the way Windows goes
  out: Windows PowerShell's .NET client with the system proxy, signed in to as
  this Windows account; no password is handled. For Google's list, scrcpy's
  release and the downloads. Off with `TURBOADB_SYSTEM_FETCH=0`.
- **winget is the other way to update.** Where winget is installed, a copy that
  came from winget (`Google.PlatformTools`, `Genymobile.scrcpy`) is updated by
  winget when winget has the newest release, and so is a tool whose newest
  release Google or GitHub could not name (GitHub's API limit used up, say).
  When winget fails and Google / GitHub answered, their download is used. The
  update says where it came from (`via`: `google`, `github`, `winget`), what
  each source named as the newest (`latest_by_source`) and why one could not
  (`source_errors`), with a `note` such as "GitHub: … - updated through
  winget"; `tools status` shows the same. `update` accepts winget's agreements
  as it updates; the automatic update never does, and never runs winget while
  the adb server runs from the copy winget would replace.
- **`turboadb tools doctor`** says why updates can or cannot reach Google and
  GitHub from a PC, reading only: for GitHub's API, scrcpy's release page, the
  host GitHub serves release files from and Google's platform-tools list, the
  name lookup, a direct connection to port 443, the TLS handshake and its
  certificate, the answer to Python's client and to the Windows network
  settings (status, GitHub's API requests left and when they reset, the proxy
  used), the proxy settings (environment, WinINET with its configuration
  script, WinHTTP), winget, and a verdict. `--json` for a program.
- **Why an update could not find the newest release is said**: an HTTP status,
  GitHub's limit and when it resets, a proxy that asks for a sign-in, a name
  that could not be looked up, a certificate a proxy replaced, a timeout, for
  each way tried. In the update's result (`error`), in the adb & scrcpy window,
  and in `turboadb tools status` (`latest_error`; `error` carries it too when
  the copy itself is fine).
- **An embedded screen that stays black is started again once.** scrcpy reached
  the device and its window was embedded, yet no picture came (the start with
  the log panel open on a head unit): the screen counted as started and was
  left black. After 8 s without a picture it is started again, once; a screen
  still black after that is left running, said once.
- **scrcpy's log is kept when a screen goes wrong**: a screen that stayed black,
  a start that showed no window, and a screen that ended by itself (the device
  went away, scrcpy stopped). The copy goes to `~/.turboadb/logs` (the newest
  10) and the log line names it; the session logs themselves are deleted when
  the next screen starts.

## 6.6.0

### New

- **adb and scrcpy keep to their newest releases by themselves.** Once a day
  TurboADB asks Google (platform-tools) and scrcpy's GitHub releases for the
  newest release and installs it into `~/.turboadb/tools`, the place it can
  always write to, also inside a program that holds it whose own
  folder is read-only. The window does it at start and looks every hour (also
  embedded in another program's window); `turboadb scrcpy` and `turboadb audio`
  do it before they start. After a check that could not reach Google or GitHub
  it tries again an hour later. Off with Settings › Tools › "Keep adb and
  scrcpy up to date by themselves", or `TURBOADB_AUTO_FETCH=0`. A path set on
  purpose (`TURBOADB_ADB`, `TURBOADB_SCRCPY`, Settings › Tools) is left as it is.
- **An update never stops the adb server.** The new copy is verified (Google's
  manifest checksum, scrcpy's `SHA256SUMS`) and swapped in while the server and
  any scrcpy keep running from the old one: Windows lets the folder of a running
  program be moved aside. No device tab, shell, logcat, shared server or test
  run of a program that holds TurboADB loses its adb; the server runs the new adb from its next start, every new
  adb command and scrcpy at once. The window's Upgrade no longer pauses the
  device tabs for it.
- **The newest copy is the one that runs.** Of the copies TurboADB keeps
  (winget's and its tools folder's), the newer release runs, read from the
  executables themselves; an older one is never used. A copy TurboADB does not
  keep up to date (on PATH, in the Android SDK, bundled in the package) is used
  only while it has none of its own, and never silently: the first use is logged
  with where it came from.
- **`turboadb update [adb|scrcpy|all]`**, with `--check` (only say whether a
  newer release exists) and `--force`; **`turboadb version [adb|scrcpy|turboadb]`**:
  the releases the executables report and where they are; **`turboadb tools
  status`**: the adb and scrcpy that run, their releases, the newest ones, every
  other copy on the PC with its release, the running adb server and the
  automatic update. Python: `update_tool`, `check_tool`, `auto_update`,
  `tools_report`, `tool_version`, `locate`.
- **Every scrcpy start names the scrcpy and adb that run**, with their releases:
  in the log (`turboadb.scrcpy`), in the session log's header, in the window's
  log at each screen start (also embedded), and on `ScrcpySession`
  (`scrcpy_path`, `scrcpy_version`, `adb_path`, `adb_version`, `command`).
- **The head units' playback audio.** `turboadb scrcpy --automotive-audio` is
  exactly `--audio-source=playback --audio-dup --require-audio --audio-buffer=50`,
  the configuration confirmed on head units, with codec, bit rate and
  buffers left to scrcpy; written out, `turboadb scrcpy --audio-source=playback
  --audio-dup --require-audio --audio-buffer=50` gives the same command
  (`--require-audio` is new). The window's audio source "Car playback
  (automotive)" is the same (`ScrcpyOptions.use_automotive_audio`,
  `AUTOMOTIVE_AUDIO_ARGS`).
- **`turboadb audio`: the device's playback audio, with no window and no
  video**, for a program that holds TurboADB. WAV (raw 48 kHz 16-bit stereo:
  `level` events and the samples on a local TCP port, `--pcm-port`, as it
  records) or Opus (scrcpy's own codec, nothing added to the four options).
  `--json` prints one event a line (`starting` with the scrcpy and adb that run
  and the whole command, `started`, `receiving`, `level`, `log`, `warning`,
  `failed` with scrcpy's own error, `ended`); a line `stop` on stdin, the end of
  a stdin pipe, Ctrl+C or `--duration` ends it, and the file is always finished.
  scrcpy runs in the kill-on-close job, so it ends with the command. In Python:
  `turboadb.audio.AudioCapture`, or `ADBHandler.capture_audio()`, with
  `on_event` and `on_pcm`.
- **`turboadb audio --pcm-out -`: raw PCM on stdout** (s16le, 48 kHz stereo, or
  `--rate` / `--channels`), every message and `--json` event on stderr: what
  a program that reads one command's stdout needs. Closing its
  stdin, or the reader going away, ends it cleanly, and scrcpy with it.
  `--pcm-out FILE` writes the samples to a file; `pcm_out=` in Python.
- **Nothing piles up on disk however long a capture runs.** scrcpy records into
  a pipe TurboADB owns (a named pipe on Windows, a FIFO elsewhere) instead of a
  WAV that grew by about 11 MB a minute; TurboADB writes `--out` itself. A scrcpy
  that cannot open the pipe makes the capture start again with a file it reads
  as it grows (`warning` event `pipe-unavailable`; `TURBOADB_AUDIO_PIPE=0`).
  Events are written by a thread of their own, so a program that reads them
  late never stalls the samples.
- **The "adb & scrcpy" window**: the one place the window shows and updates
  the tools it drives, from Tools ▾, the menu bar's Tools menu, the ADB server
  menu and Settings › Tools. For each: the copy in use, where it came from, its
  release and the newest, the state (up to date / newer one out / an older copy
  set on purpose runs / not found), every other copy on the PC and the adb
  server; Update or Reinstall, Update all, a progress bar and the real error
  under its tool, Check now, the automatic update on or off, Open tools folder
  and Copy details. "Check for updates…" hands adb and scrcpy over to it after
  TurboADB itself (no more progress box and "reinstall?" questions), and
  "Download and reinstall ADB and scrcpy…" is gone.
- **Machine-readable for another program's Updates page**: `turboadb tools
  status --json` has a `tools` list, each with `name`, `path`, `source`,
  `version`, `latest`, `state`, `error` and `copies`; `turboadb update --json`
  prints one event a line (`checking`, `progress` with the percentage, a
  `result` per tool, `done`).
- **The sidebar shows each device's serial.** Connected devices show the serial
  and state under the name, saved targets the serial (or host:port) under
  theirs, on a line of their own that a narrow sidebar never cuts off; the
  quick filter finds a saved target by its serial too.

### Changed

- **`turboadb scrcpy` says it started only once scrcpy really has**: its server
  reached the device and it was still running a moment later. Otherwise it
  prints scrcpy's own error line and output and exits `1`, `4` when it is the
  audio (car playback needs Android 13) and `124` when scrcpy did not reach the
  device in time (`--start-timeout`). It used to print "scrcpy launched" at once.
  scrcpy's output goes to stderr; `--json` prints one line, `started` or
  `failed` (with `--wait` then `ended`) instead of `{"ok": true, "result":
  {"pid": N}}` (`result.pid` is still there).
- **Compatibility mode keeps audio asked for on purpose.** On a car the screen
  starts in Compatibility mode, which turned audio off whatever was chosen; now
  "Car playback (automotive)" (or `--automotive-audio`, `--audio-source`) stays
  on. Audio is a stream of its own, so the video profile is unchanged; the
  other audio sources stay off there as before. A screen whose device refuses
  the audio (scrcpy ends with `--require-audio`) starts again without audio, and
  the log says why.
- **Updates come from the publishers**: `upgrade-tools`, the window's Upgrade and
  `self-update` compare with Google's and GitHub's newest release (winget's lags
  by days) and install it into TurboADB's tools folder. A first install
  (`fetch-tools`) still goes through winget.
- `--audio-buffer` is written `--audio-buffer=N`, scrcpy's own form.
- `doctor --json` also has `adb_release`, `adb_source`, `scrcpy_release` and
  `scrcpy_source`.

## 6.5.0

### New

- **No adb.exe outlives a crashed host.** Every adb client TurboADB starts (each
  command, stream, transfer and interactive shell of `ADBHandler`, and the device
  list, `adb version`, `start-server` and `kill-server`) runs in a Windows job
  object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` and
  `JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK`: started suspended, put into the job,
  then resumed, it ends with the program that holds TurboADB, also when that
  program crashes. The adb server a client starts leaves the job and is never
  ended with it (it is shared with every other tool), and the server started
  directly for sharing (`adb -a nodaemon server`) is never in it.
- **Every blocking call can be cancelled.** `adb()`, `shell()`, `push`, `pull`,
  `install`, `install_multiple`, `uninstall`, `reboot`, `root`, `unroot`,
  `remount`, `wait_for_device`, `wait_for_boot`, `get_state`, `logcat`, `stream`,
  `iter_lines`, `bugreport` and `ui_dump` take `cancel=`: a `threading.Event` or
  a callable returning a bool, looked at every 0.1 s. On cancel the adb client,
  and only it, ends at once, and the call raises `ADBCancelledError` (a stream
  returns with `cancelled=True`). A timeout ends the client the same way and is
  reported the same way everywhere: `ADBTimeoutError`, `timed_out=True` and exit
  code 124 (`TIMEOUT_EXIT_CODE`) on the result; in safe mode
  `OperationResult.timed_out` / `.cancelled`.
- **Device problems as kinds.** `ADBHandler.device_problem(text)` (and
  `turboadb.device_problem`) gives `"no-device"`, `"not-found"`,
  `"unauthorized"`, `"offline"`, `"more-than-one"`, `"no-permissions"` or `""`;
  every `ADBError`, a failed `CommandResult` and a failed `OperationResult` have
  it as `.device_problem`. `unauthorized` and `more-than-one` mean "can't tell",
  never "the device is off".
- **Boot waiting a test can rely on.** `wait_for_boot(timeout=180, *, stable=2,
  interval=1.0, cancel=None)` returns `{"ok", "seconds", "state",
  "boot_completed", "first_seen", "timed_out", "cancelled"}`: done once the
  device is listed as `device` and `sys.boot_completed` is 1, `stable` reads in
  a row; `first_seen` is when the device was listed again. After `reboot()`, a
  read from the boot before it does not count (the device is often still up for
  a moment): it waits for a new kernel boot id.
- **`ui_dump(display_id=None, *, tries=3, timeout=45, cancel=None)`**: the UI tree
  as `uiautomator dump` writes it, tried again on "could not get idle state" and
  "null root node"; with `display_id`, one display's part of the dump of every
  window.

### Changed

- **adb's output is read as UTF-8, and a line that is not valid UTF-8 in the OEM
  code page.** On a German Windows adb's messages and Windows' around them are
  cp850: "Zeitüberschreitung" arrived as "Zeit?berschreitung". Reading never
  fails, and `stdout` is never None.
- **`get_state(cancel=None, timeout=5)` never hangs.** It reads the device list
  (`adb devices`), which never waits for a device: adb's own `get-state` could.
- `wait_for_boot` returns that dict instead of True, and no longer raises
  `ADBTimeoutError`: check `result["ok"]`.
- A command that times out has exit code 124 and `timed_out=True` on its result
  (it was -1). A stream ended by its timeout has exit code 124 and
  `timed_out=True` (its exit code was None); `StreamResult.failed` stays False.
- A cancelled call raises `ADBCancelledError`, which is an `ADBConnectionError`
  and an `ADBTransferError` as well (a cancelled connect or shell raised the one,
  a cancelled push or pull the other). A `wait_for_device` that times out raises
  `ADBDeviceTimeoutError`: an `ADBTimeoutError`, and an `ADBConnectionError` as
  before.

### Tests

- A fake adb, a Python script behind an `adb.exe` launcher (pip's console-script
  launcher), that really runs as a separate process: the job (a client is in it,
  what it starts is not, it ends with a host that is killed while the server
  lives on), cancel and timeout for every call listed above, the decoding, the
  device problems, boot waiting, `get_state` and `ui_dump`.

## 6.4.0

### New

- **A program that holds TurboADB learns how much room it needs.** Some pages
  need more room than others: Device Control about 900 × 435 pixels on a
  display scaled to 125%. `GET /v1/ui` now has the window's minimum size
  (`min_width`, `min_height` in TurboADB's pixels, `min_width_px`,
  `min_height_px` in device pixels, `pixel_ratio`), and a `min_size` event
  says when it changes. `TurboADBWidget` has a `minimum_changed(width,
  height)` signal in the program's own pixels, and with `follow_minimum=True`
  it makes that its minimum size, so the program's layout makes room instead
  of cutting TurboADB off. A new minimum counts once it has held for 0.3 s:
  TurboADB's minimum jumps for a moment as it starts.

### Fixed

- **The Connect dialog follows the devices while it is open.** Its USB page
  listed what one scan found when the dialog opened, and again only on
  Refresh: a phone that rebooted with the dialog open went offline, dropped
  off the list and never came back to it. The page now lists this PC's
  devices at once, as the window knows them, and follows every change the
  window's device tracker sees (plugged in, unplugged, rebooting, allowed).
  A device you picked stays picked while it is away, shown as not
  connected, so Connect still means that device; a scan that finished after
  a newer change is not shown over it, and Refresh keeps your pick.
- **An embedded TurboADB in an area smaller than its minimum is no longer
  resized again and again.** Qt keeps a window at least at its minimum size,
  so the window never became the area's size, and TurboADB asked for it again
  every 120 ms for as long as it ran (8 times a second, measured inside a
  host). It now asks for what Qt can set, once for each change of the area.
  The window still sticks out of an area that is too small; the host can now
  make room (see above).

## 6.3.0

### Faster

- **The window keeps answering while logcat floods.** A busy device's logcat
  was put on screen line by line, every line of every repaint, which took the
  window for up to a third of a second at a time with one device, and over
  half of its time with four, so clicks and keys waited. A repaint now spends
  at most 12 ms: under a flood the newest lines that fit go on screen, a line
  says how many were skipped, and the saved log still has every line. The
  view keeps no undo history of the log either.
- **Terminals flooding together share the window's time.** Each terminal drew
  for up to 30 ms a tick, so several devices' terminals streaming at once left
  nothing for a click or a key. Together they now take at most 9 ms of each
  15 ms tick, and a tick's output is one edit of the terminal's text.
- **Opening a device terminal no longer holds the window.** The Android
  terminal started `adb shell` on the window's thread, and while other
  programs started too (a device connecting, more terminals opening) Windows
  took up to a fifth of a second for it: each time a device connected, a
  terminal session opened, Stop or Restart shell reopened the shell, or the
  device came back. adb now starts on a thread of its own: the terminal is
  ready at once, a line typed meanwhile goes to the shell as soon as it is
  open, and a shell closed meanwhile is ended as soon as it is.
- **PowerShell and CMD start the same way.** Their shell starts on a thread
  of its own; what is typed while it starts goes to it once it runs, Stop
  and closing wait for it there, and a shell that cannot start says why.
- **A device connects with half the wait.** Device Control was built away
  from the window and then moved into a card, a splitter, its page and the
  device tab; each move applied the stylesheet again to every one of its
  widgets, which took longer than building them. It is now built where it
  goes, and connecting holds the window for about 100 ms instead of 170.
  The Logcat, Files, Apps, Phone and Webcam pages are built in their place
  too when first shown (Files: 110 ms instead of 135).
- **Opening a PC folder in Files no longer freezes the window.** Windows was
  asked for each row's icon while the folder was drawn: a second for
  Downloads, every time. The icons are now fetched on a thread of their own,
  only for the rows on screen, newest folder first; a row shows its glyph
  until its icon is in, and a folder on a network drive that stopped
  answering holds up no other icon. Device file types are fetched the same
  way.
- **Resizing Device Control is twice as quick.** Each change in its number of
  columns moved every section to a new parent, which applied the stylesheet
  again to all of their buttons; the sections now stay where they are.
- **The device screen no longer opens scrcpy's log twice a second** while it
  runs, when the log has not changed. Opening it is what a virus scanner
  slows down.

## 6.1.0

### New

- **TurboADB inside your own program.** `--embed-into <window handle>` puts the
  whole app into a window of another program: PyQt5, PySide6, PyQt6, Qt C++, Tk,
  wxPython, C# WinForms and WPF, Win32, Delphi, Electron or anything else with a
  window handle. It fills that area, follows its size and its DPI awareness, keeps
  its dialogs in front of the program's window, and closes when the area goes.
  Its **control API** (JSON over HTTP on 127.0.0.1, with a token) lets that program
  list devices, open one on a page, start its screen, run device commands, show
  or hide parts of the window, open TurboADB's dialogs and follow what happens.
  `turboadb.embed` does this for any Python program, and
  `turboadb.embed_qt.TurboADBWidget` is a ready widget for PyQt5, PySide6, PyQt6
  and PySide2. EMBEDDING.md has the API, code for each framework, and what was
  tested: PyQt5, PySide6, PyQt6, Tk, wxPython, WinForms, WPF, Win32 and Electron
  hosts.
- **The Webcam page is there when you want it.** Device tabs have no Webcam page
  until **View → Webcam page in device tabs** is ticked, and the choice applies
  to open tabs at once. **View → Open webcam** works as before.

### Fixed

- **Automatic adb and scrcpy updates never use winget's `--force`.** It removes
  the installed copy first, so an update winget had nothing newer for could
  leave no adb or scrcpy at all. Only a reinstall you ask for uses it.
- **A winget that leaves a helper running** no longer holds first-run setup or
  an update past its time limit.
- **A self-update says when the adb and scrcpy refresh did not report back**,
  and how to update them yourself, instead of saying nothing. It also waits long
  enough for both, and brings any new package the window needs.
- **Deploying serve** no longer reports a failure when the host's pip could not
  fetch the wheel but serve started, and no longer replaces a newer TurboADB on
  the host with the deploying PC's older one.
- **Zoom**: Fill the window with an upright phone no longer makes the scroll bars
  flicker for ever, and zoom follows a device turned while it shows.
- **Try again** after a failed screen start uses your Options, not the compat
  mode the automatic retries chose.
- **Wireless discovery** no longer loses every device over one name it cannot read.
- **The webcam zooms by wheel notches**: a sideways scroll no longer zooms out,
  and a touchpad no longer jumps from one end to the other.

## 6.0.2

### Changed

- **TurboADB is now under the GNU General Public License version 3.** Releases up to
  6.0.1 published its own code under the MIT License, and those releases stay under
  it. The About window gives the copyright, the licence and that there is no warranty.

### New

- **The app carries the licence texts** of what it contains, and the About window
  links to the third-party notices.

## 6.0.1

### Fixed

- **Remote Desktop keeps the display's full resolution.** Over Remote Desktop,
  TurboADB forced software rendering, 30 fps and a video 1920 wide, which turned a
  7200-wide head unit into a 1920x314 strip. It now starts the way scrcpy does by
  itself, whatever the session, and scrcpy reduces the size only if the device's
  encoder cannot take it. If the session's graphics really cannot draw, TurboADB
  switches to software rendering, still at full size.
- **Actual pixels (1:1) is right with hardware decoding.** It used the display's
  size where the video was smaller than the display.

### New

- **Fill the window** in the zoom menu: a very wide display uses the full height
  and scrolls sideways.

## 6.0.0

### New

- **Zoom on the device screen.** The − and + buttons beside the screen (or Actual
  pixels, 1:1) make the picture larger, and scroll bars move around it, so a small
  bar on a big display can be read. The renderer really draws the extra pixels,
  and clicks and touches still land in the right place. It works for scrcpy and
  for ADB screencap.
- **Zoom in the webcam view.** A slider, the mouse wheel, and dragging to move
  around; double-click goes back. Snapshots and recordings keep the whole picture.

### Changed

- **TurboADB is published on GitHub Releases only, no longer on PyPI.** Check for
  updates and `turboadb self-update` read the newest release from GitHub, and a
  pip install updates itself from the wheel attached to that release. To install
  with pip, use the wheel's address on the release page.
- **Only you move a screen to ADB screencap or a separate window.** When scrcpy
  cannot start, a question offers Try again, Switch to ADB screencap, Open in a
  separate window and Show log. The automatic retries change the video only.

### Fixed

- **Large screens and head units start the way scrcpy itself does.** TurboADB
  forced a renderer that switched scrcpy to software decoding, three times the
  CPU on an idle 2560x1600 display and far more once it moves, where scrcpy on
  its own decodes in hardware. Only a tall phone screen still uses that renderer.
  5.0.0's higher bit rate for big displays is gone, and the head-unit profile no
  longer caps the frame rate, forces a forward tunnel or keeps the device awake;
  it asks for at most 16M.
- **A late first picture no longer ends the screen.** scrcpy that has reached the
  device keeps running however long the first picture takes, and you are asked
  what to do once it is overdue. It used to be killed after 25 seconds, or shown
  as a blank window of its own.
- **`adb remount` and `mount` work more often, and say why when they cannot.**
  `adb root` is now waited for until adbd has really restarted, which caused the
  occasional "error: closed". Both get root first where the build allows it, and
  `mount` falls back to `adb remount` for partitions it cannot change.
- **Updating TurboADB says what it could not update.** If adb or scrcpy cannot be
  updated along with it, TurboADB is still updated, and you are told what to run.
- **Tab in the Android shell reads the line as the shell does.**
  - Names with spaces complete, whether typed with backslashes or inside quotes,
    and go on the line escaped so the command still works.
  - After `;`, `|`, `&&` or `(` the next word completes as a command, and after
    `>` or `<` as a file.
  - Tab after a space lists the folder.
  - Shell built-ins such as `cd` and `export` are offered as commands.
  - The list shows only the last part of a path, `data/` rather than `/data/`.

## 5.0.0

### New

- **adb and scrcpy install themselves through winget.** TurboADB ships neither.
  The first run on Windows installs both together (`Google.PlatformTools` and
  `Genymobile.scrcpy`), with a progress bar and no administrator prompt, and
  Upgrade goes through winget too. Where there is no winget, or it fails, the
  tools come from Google and GitHub as before, so a version winget lists but its
  publisher has withdrawn does not leave you without one.

### Fixed

- **Tab completes a path typed as the first word.** In the Android shell, `/da`
  and Tab offered commands such as `dalvikvm` and `date`. A first word with a
  slash in it is now a path, as in any shell, and offers `/data/` and
  `/data_mirror/` (issue #1).
- **Downloads survive a server's bad moment.** A brief error from GitHub or
  Google is tried again by itself. If it keeps failing, the message says so and
  that nothing was changed.

- **Changing pages is immediate, and shows nothing of the previous page.** One
  click between Terminal, Device Control, Files, Phone and the others used to
  repaint the whole window four to six times, with parts of the old page showing
  in between. A page now changes in one step, about ten times faster. The tab
  underline moves with the page instead of sliding after it.
- **scrcpy's picture appears and goes with its page.** The window scrcpy is shown
  in no longer makes the widgets around it native windows of their own, and a
  page change no longer waits for scrcpy to answer.
- **Maximize view is really big.** It now fills the whole window (menu,
  toolbars, tab rows and status bar go too; Restore or Esc brings them back).
  It used to leave a phone's picture the same size, with wider black bars.
- **Large displays stay sharp.** The compatibility profile that head units use
  no longer reduces the video: it stays at the display's own resolution (scrcpy
  lowers it itself only if the device's encoder refuses). The default 16M bit
  rate rises with the pixels above 1080p, up to 50M; a rate you pick in Settings
  is kept. Remote Desktop keeps up to 1920 pixels instead of 1280.
- **The Displays tab shares its bit rate by size.** A large centre display no
  longer gets the same share as a small cluster, and a maximized display restarts
  once at full quality.
- **The log says what the device really encodes** (`screen video: 2560x1600`).
- **The picture follows a resize at once**, not at the next half-second check.
- **Start installs scrcpy when it is missing.** If the check at launch failed
  or has not finished, Start installs scrcpy, shows the progress and opens the
  screen, instead of ending in "could not find scrcpy".

## 4.0.0

### New

- **A faster terminal that never stalls on output.** Plain output is drawn
  about four times as fast. A flood of short lines (`yes`, `seq`) no longer
  makes the terminal stutter or run far behind. A line that never ends
  (minified JSON, base64) no longer freezes the window: after 4,096 characters
  it continues on the next line, and Copy gives it back in one piece.
- **Input methods in the terminal.** Text being composed with an input method
  (Japanese, Chinese, Korean) shows in the line, underlined, while you type it.
- **Closing TurboADB waits for a recording.** When a screen recording is
  running or still being saved, a dialog names the file and waits for it, with
  **Close without saving** as the way out, instead of losing the recording.
- **The standalone app tells you about new versions.** The exe and a source
  checkout are told when a newer TurboADB is out (at launch, on the version
  chip and by **Check for updates**), with how to get it.
- **`--timeout` reaches the long commands.** `install`, `cp` and `rm` follow
  it (a longer value extends them, `0` lifts the limit), and a large APK gets
  more time by itself, also from the Apps page.
- **Recording into a folder.** `turboadb record FOLDER` saves
  `recording-DATE-TIME.mp4` there; recordings started at the same moment each
  get a file of their own.
- **Remote webcam recording sets itself up.** Record offers the one-time
  ffmpeg download for this PC (or says how to install it) instead of "ffmpeg
  isn't ready yet."

### Changed

This is a release of fixes and hardening across the terminals, Files,
mirroring, the command line and the Windows app. It is a major version because
of the first item below: some commands and API calls now report failures they
used to pass over.

- **Failures are reported as failures**, on the command line and in the API:
  - `turboadb devices` exits 3 when adb is missing and reports an adb server
    that cannot start with the reason, instead of "No devices found";
    `list_devices()` raises `ADBNotFoundError`, as documented.
  - An install or uninstall counts as done only when adb ends well and the
    package manager answers `Success`: an APK named `SuccessFactors.apk` that
    was refused is no longer reported as installed.
  - `call_state()` reports a device that could not be asked as an error;
    "unknown" now only means the device answered without a call state.
  - An adb that cannot be started (locked, quarantined, mid-update) is an
    `ADBError` from push, pull, logcat, streams and interactive shells too.
  - `turboadb touch-device --json` exits 1 when no touchscreen is found, as it
    does without `--json`.
  - `turboadb shortcut` writes nothing and exits 1 where nothing could start
    the app (no PyQt5 and no bundled app), and says what to install.
  - `turboadb serve --uninstall-startup` exits 1 and says so when the startup
    task could not be removed; `uninstall_serve_task()` raises.
- **Programs are taken only from known places**, never from the folder a
  command is run in: adb and scrcpy (nor from `\usr` or `\opt` of the current
  drive on Windows), ffmpeg for the webcam, the editor of `turboadb edit`, and
  Windows' own netsh, schtasks, PowerShell and rundll32. Name a program you
  keep in the current folder with its folder (`--adb-path .\adb.exe`,
  `--editor .\myedit.cmd`).
- **Terminal behaviour.** Tabs line up at 8-column tab stops. A page break
  (form feed) in output is a line feed: only the Command Prompt tab's `cls`
  clears on one, so a batch file's `cls` run from the PowerShell tab leaves an
  empty line (PowerShell's own `cls` / `Clear-Host` clears as before).
  Selected text can no longer be dragged out of the terminal (Copy remains).
  In CMD, `ls` runs your own `ls` when one is on the PATH and becomes `dir`
  only when there is none.
- **Stop is more patient with a shell that is busy with itself.** A PowerShell
  whose prompt takes a moment to come back (oh-my-posh, posh-git, a .NET call
  that has to finish) gets three seconds before it is replaced; a second Stop
  still replaces it at once.
- **Files leaves names Windows cannot address alone.** A PC file or folder
  whose name ends in a dot or a space (made by WSL, Git Bash or a Linux drive)
  is not acted on, with a message saying why.
- **The log panel keeps what it shows.** Its view holds 20,000 lines (it was
  80,000), and **Save log…** has every one of them.
- **The app bundled in the wheel runs from `~/.turboadb/gui`**, not from the
  temp folder, and replaces a damaged copy by itself.
- **Each remote webcam stream uses a port of its own** (28100–28115; all used
  28100). Open that range in a firewall between the PCs to view more than one.
- **The sharing startup task runs a protected copy of adb** under Program
  Files that only administrators can change, and warns when the Python it runs
  can be changed without administrator rights.
- **Android Automotive: Clear data, grant and revoke act on the driver's
  app**, not on the hidden system user.

### Fixed

#### Terminals

- **Stop leaves a program that answered running.** In PowerShell and CMD a
  `python` or `node` prompt shows KeyboardInterrupt and stays, instead of
  being ended a second and a half later.
- The Stop button in PowerShell and CMD drops the rest of a multi-line paste,
  as Ctrl+C always did.
- Typing `exit` in `su`, `sh` or `run-as` inside an `adb shell` in PowerShell
  or CMD leaves only that shell: Stop, Tab and typed text keep going to the
  device.
- Android shell: lines typed before the first prompt run in the order typed,
  and Stop drops the ones that have not run yet.
- CMD output on Chinese, Japanese and Korean Windows is no longer garbled
  where a long listing is read in pieces.
- Opening the Command Prompt tab no longer runs a `grep` that happens to lie
  in the folder TurboADB was started from.
- Restart shell and closing a tab end commands that a Command Prompt left
  running after `exit` (for example `start /b ping -t`).
- **Colours on lines with emoji or in Turkish casing.** Output such as
  `faıled` or `PERMİSSİON DENİED` is coloured like any other error instead of
  raising an error and losing the lines after it, and word and prompt colours
  sit in the right place on lines with emoji.
- An emoji in the line you type, or in the folder shown in the prompt, no
  longer leaves stray characters or lets output land inside your line.
- Progress lines with emoji or accents no longer eat what you are typing, and
  progress bars and spinners redraw in place in Arabic and Hebrew lines.
- Output lines that merely start like a cmd or PowerShell prompt are no longer
  drawn as one, and keep their word colours.
- Garbage output full of unfinished escape strings or absurdly long numbers no
  longer freezes the terminal (a full-screen program's screen included) or
  loses output.

#### Files

- **Device Delete and Rename can no longer land in another folder** when the
  device pane changes folder (after an adb root retry) while their dialog is
  open: the action is cancelled and the log says so.
- The built-in editor asks before saving over a device file that something
  else changed since it was opened.
- A folder pasted or dropped into its own subfolder through a junction, a
  link, a `subst` or a mapped drive is refused instead of nesting into itself.
- Delete to the Recycle Bin works for names with an emoji.
- After a device delete that was partly refused, "make writable and try
  again" deletes what is left instead of failing on the items already gone.
- On devices before Android 7, a New folder, New file, Paste, Rename or Delete
  that the device refused is reported as an error and adb root / remount is
  offered, instead of "OK".
- Pulling a hundred files or more on Windows shows bytes done, speed and time
  left again.
- Saving a PC file in the built-in editor keeps its "downloaded from the
  Internet" mark, its own permissions and its creation time.
- Pasting PC items into the folder they are already in says so instead of
  "OK", and two items of the same name copied together no longer replace each
  other.
- Saving a file back to the device checks for room first; if the write is cut
  short anyway, the complete copy stays on the device and the message names it.
- Dragging one Files pane shut no longer leaves the other with a tall header
  and footer and half its list.

#### Screen, recording and webcam

- Closing a tab whose embedded screen has stopped responding, or bringing back
  a minimized separate scrcpy window that has hung, no longer freezes
  TurboADB.
- Recording beside a live screen over an existing file no longer takes the old
  file for the new recording: a recorder that writes nothing falls back to
  recording on the device, and the old file is never reported as saved.
- Record pressed while the screen is still starting or closing is no longer
  lost to another request: it no longer sticks on "Starting recording…", and
  Stop cancels it at once.
- A display picked while the screen is still starting or switching is the one
  that starts, and the picker stays with the display that is on screen.
  Changing the renderer meanwhile keeps that display, or the separate window
  that was asked for, and brings no screen back after Stop.
- A display removed by Rescan while its recording is still being saved keeps
  the recording: it is reported, and quitting waits for it.
- Two webcam views of the same remote PC no longer end each other's stream.
- Listing displays through scrcpy keeps to its timeout on Windows and no
  longer shows "no displays" when adb's output has characters outside the
  system code page.
- The display list no longer includes scrcpy's own display while a screen is
  mirrored.

#### Devices, displays and Phone

- **Keys go to the display they are meant for.** Back, Home, the other keys
  and typed text for the centre display of a multi-display head unit (its
  tile, Device Control showing the default display, keys typed on the screen
  itself, and right-click Back / middle-click Home on a screencap screen) go
  to that display, not to whichever screen was touched last.
- Restart ADB and a tools update no longer trip over a tab whose device is
  away or whose Phone page is open: nothing asks adb while the server is down,
  and the tab reconnects once it is back.
- The call state covers every SIM: a call or ring on the second SIM shows.
- The Phone page no longer shows a red "No telephony" after the phone
  rebooted or was unplugged: it keeps asking, and loads again once the device
  is back. Opened while the device was busy, it asks again what the device
  offers instead of treating a head unit as a phone for the session. Its
  "unavailable" warnings give adb's reason (for example "device offline").
- End on the Phone page no longer puts an idle device to sleep: with no call
  in progress nothing is sent.
- A network device TurboADB connected is disconnected again when its tab
  closes, also after a reconnect or a first connect that failed.
- A head unit that was still starting when its tab opened is asked again a
  moment later instead of being treated as a phone for the session.

#### Command line and engine

- On Windows a folder pull of a large file shows progress again and is no
  longer ended as stalled while it is copying; a push or pull involving a very
  large folder no longer spends its time measuring sizes.
- `turboadb uninstall PKG --keep-data` works: it asks the device's package
  manager, since adb refuses `-k`.
- A failed push or pull says why (for example "Read-only file system") instead
  of adb's "1 file pushed" summary, so the offer to make the device writable
  appears again.
- `turboadb bugreport NAME` without `.zip`, or into an existing folder,
  reports the file that was saved instead of failing after the capture.
- A pull into a folder that already holds files reports only what it copied.
- On Windows, pulling a file whose name has a character Windows forbids (a
  `:`, say) saves it under a valid name and says so, instead of hiding the
  data in an NTFS stream. A destination typed with a trailing dot or space is
  saved as Windows reads the name, and `turboadb edit` opens a device file
  whose ending Windows cannot store.
- On devices before Android 7, `turboadb mkdir`, `touch`, `cp`, `mv`, `rm` and
  the same API calls report a change the device refused as an error instead of
  done, and a folder that cannot be listed as an error instead of an empty
  folder.
- `turboadb shell --batch FILE` reads files saved as "UTF-8 with BOM" or
  UTF-16 (Notepad, Windows PowerShell's `Out-File` and `>`).
- Renaming a device file or folder to its own name in other letters (`a.txt`
  to `A.txt`) works on `/sdcard`, also for a folder with `turboadb mv`.
- On Linux and macOS `ShellSession.read()` returns at once when the shell has
  printed nothing.

#### Shortcuts and the Windows app

- **Shortcuts on an install without PyQt5 open the app.** With the plain
  `pip install turboadb`, the Desktop and Start-menu shortcuts and the taskbar
  pin start TurboADB through `turboadb-gui` instead of TurboADB.exe (which
  cannot run there) or a temporary copy of the app. They open the new version
  after `pip install -U turboadb` and keep working when the temp folder is
  cleaned. Coming from 3.0 or 3.1, start TurboADB once with `turboadb-gui`:
  that repairs the Desktop and Start-menu shortcuts and the pin, also while
  the old copy of the app is still on disk.
- A taskbar pin made of TurboADB's window rather than of its shortcut follows
  the taskbar's light or dark mode and starts TurboADB again.
- Started from its shortcut or a taskbar pin, TurboADB picks up an updated
  TurboADB or Python (TurboADB.exe is rebuilt and the new version starts), and
  `TURBOADB_NO_LAUNCHER=1` applies there too.
- The shortcuts can be created for a user folder or path containing a
  typographic apostrophe (O’Brien) when Windows falls back to PowerShell.
- TurboADB.exe copies in `~/.turboadb/launcher` that belong to deleted virtual
  environments or removed checkouts are removed (about 6 MB each).

#### Sharing, tools and updates

- **Stop sharing says when sharing will come back.** It and
  `serve --uninstall-startup` say when the SYSTEM startup task is still
  installed because removing it needs Administrator, instead of reporting that
  none was installed.
- Sharing this PC's devices ends on a warning when the Windows firewall may
  keep other machines out (no Administrator rights, a Public network), and the
  Connect dialog keeps the share's result on a line of its own and logs it.
- Deploy to a host that has Python and TurboADB but no adb downloads adb there
  first, and the deploy log shows a host's warning in full.
- Starting a shared server from the Connect dialog with "at login" ticked no
  longer says the server could not start when only the login auto-start could
  not be set up: the dialog shows the share, with the warning.
- A downloaded adb that cannot run on the machine (ARM Linux, musl, NixOS) is
  no longer installed over a working system adb, and none is downloaded where
  Google provides none: there a first launch announces no download, and Check
  for updates says adb and scrcpy are the system's.
- Check for updates no longer closes the device tabs' shells or pauses Logcat
  when adb and scrcpy are already current; after a tools update, the newly
  installed adb and scrcpy are the ones used and reported in the same run.
- TurboADB still stops its own adb server on exit after a second
  `adb start-server` ran while that server was slow to answer, and a shared
  adb server that does not start in time is stopped instead of coming up later
  unannounced.

#### App, Logcat and settings

- **Logcat no longer slows TurboADB down while its page is hidden** or the
  window is minimised during a live capture; every line is still captured and
  saved.
- A Filter or Highlight pattern whose repeats can share a run of one character
  (such as `\s*\s*x` or `/+\s*/+x`) is matched as plain text, so a log line
  with thousands of spaces, dashes or slashes no longer freezes the window.
- A `settings.json` or `sessions.json` saved with a UTF-8 byte order mark
  (PowerShell's `Set-Content -Encoding UTF8`) is read instead of being
  replaced by defaults.
- A failed scan in the Connect dialog no longer makes the dialog wider than
  the screen, and a name typed there that another saved target already has no
  longer replaces that target silently.
- Closing TurboADB while "Run a command on ALL devices" is running ends those
  commands at once.
- The first launch on a PC without adb shows "Downloading ADB…" instead of a
  warning and a red "ADB unavailable" before the automatic download starts.
- The sidebar's device status dots take the new theme's colours as soon as the
  theme is switched.

## 3.1.0

### New

- **Colour that means something in the terminals.** In the Android shell,
  PowerShell and CMD, the words that say what happened stand out: errors,
  denials and blocks in red (**Permission denied**, **Read-only file
  system**, **not found**, **Connection refused**, **blocked**, **Failure
  [INSTALL_FAILED_…]**, an exception's name), warnings in amber
  (**Warning**, **deprecated**, **retrying**) and successes in green
  (**Success**, **connected to**, **1 file pushed**, **0 errors**). Only those
  words are coloured: a file named `error.log`, a folder like `/data/fail` or a
  setting such as `granted=true` stays as it is.

### Changed

- **A calmer terminal.** Everything else keeps the terminal's plain colour.
  `ls` and `grep` are no longer made to colour their output, logcat colours
  only its warning, error and fatal lines (the Logcat tab still colours every
  level), and the prompt — the device's, TurboADB's own and PowerShell's or
  CMD's — is one quiet blue, red only for a failed command's exit status
  (`1|`) and a root shell's `#`.

### Fixed

- **Push and Pull line up in Files.** The two buttons are the same size, one
  right above the other and centred between the PC and device lists. The lists
  start and end at the same height even when one side's header wraps onto a
  second line (the PC side also has the drive list) or a pane is dragged
  narrower, and both header rows stay on one line in a window half a
  1920-pixel screen wide.

## 3.0.0

### New

- **A status bar in colour.** The bar at the bottom shows what is going on at
  a glance: a green **Connected** with the device's name, a blue note when a
  device is attached but not open, and every message with its kind — a red
  **Error** or amber **Warning** on a tinted banner, a green tick when
  something is done. Chips on the right show the ADB server (green ready,
  amber starting, a solid red pill when it is unavailable), the devices
  (green when all are online, amber when one is waiting for authorisation)
  and the version, which turns blue when a newer TurboADB is out. Click a chip
  for what belongs to it: the ADB server menu, the device list, updates.
- **Eight more themes, in dark and light pairs.** **Ocean** and **Sky** (navy
  and a crisp blue-white), **Dusk** and **Lavender** (violet), **Evergreen**
  and **Meadow** (green), and **High contrast** in dark and light, the most
  readable of all. Pick one in **Themes** or **Settings → Themes**; the
  existing ten stay as they were.
- **TurboADB is TurboADB on Windows.** Task Manager lists it as **TurboADB**
  with its own icon instead of "Python", and pinning it to the taskbar keeps
  the TurboADB icon and name and starts TurboADB again (a pin used to start a
  bare Python). The icon follows Windows' mode: a dark icon on a dark taskbar,
  a light one on a light taskbar, switching as soon as you change the mode —
  the window's, the pin's and the Start-menu and Desktop shortcuts'. The app
  runs in TurboADB.exe, a copy of your Python's `pythonw.exe` that TurboADB
  keeps in `~/.turboadb/launcher` and refreshes when Python or TurboADB
  change; it uses the same Python and packages as before, and
  `TURBOADB_NO_LAUNCHER=1` runs it the old way.
- **Open files in their apps from the Files tab.** Double-click, Enter or the
  new **Open** button opens a file in the app Windows has for it (Photos,
  Notepad, Media Player, a PDF reader…), and **Open with…** lets you pick the
  app. A device file opens as a copy on this PC, copied with the usual
  progress and Cancel, and every time you save it in that app it goes back
  to the device, keeping its permissions. If the device file changed in the
  meantime, TurboADB asks before replacing it. Programs are never started
  (`.exe`, `.msi`, shortcuts, `.apk`), scripts (`.bat`, `.ps1`, `.sh`,
  `.py`) open in TurboADB's editor so they can't run by accident, and so do
  text files no app opens, such as `build.prop`. **Edit** (F4) still opens
  the built-in editor.
- **Full-screen programs run in the terminals.** `top`, `watch`, `vi`, `less`
  and other programs that draw on the whole screen now redraw in place in the
  Android shell and in an `adb shell` typed in PowerShell or CMD, instead of
  printing frame after frame. Every key goes straight to the program (arrows,
  Esc, function keys, Ctrl+letters; `q` quits `top` without Enter), and when
  it ends its last frame stays and the prompt comes back; `vi` and `less` give
  back the screen as it was. Resizing the window resizes the program's screen
  on the device. `adb shell top` typed in PowerShell or CMD gets a device
  terminal by itself.
- **Colour in device shells.** The device prompt is coloured (exit status,
  host, path, `$` or `#`), `ls` and `grep` show their colours where the
  device's tools can (Android 16's `ls` too, which colours only output that
  does not go to a terminal), and `adb logcat` lines in any terminal are coloured by
  priority, as in the Logcat tab. Output that brings colours of its own keeps
  them.
- **Logcat App filter.** Show one app's lines by package name or process id
  (Android 7 and later). `turboadb logcat` has matching `--package` and `--pid`
  options.
- **Android shell setting.** **Settings → Appearance → Android shell** chooses
  between the new device terminal and the old plain-pipe mode.
- **History limit.** Terminal and Logcat history files stay under 1 GB each
  (`history_limit_mb` in settings.json, `0` for no limit); a save says how much
  was dropped.
- **`turboadb doctor` checks the adb server.** It shows the running server's
  release, protocol and executable, warns when it belongs to another adb, and
  warns when the TurboADB you are running isn't the one installed.
- **Deploy dialog Recent menu** with your deploy and Connect history.

### Changed

- **The Android shell runs on a real device terminal.** The device prints its
  own prompt, pipelines such as `logcat | grep` or `| sed` show their output as
  it comes, and programs that wait for input (`read`, `su`, `top`) work.
  **Stop** sends a real Ctrl+C, so `ping` prints its summary and the shell
  stays open; a command that ignores it gets a fresh shell in the same folder
  after three seconds. A device or adb that can't give a terminal falls back to
  the old mode by itself.
- **Stop in PowerShell and CMD works like Ctrl+C in a console window.** It used
  to close the whole shell and open a new one, losing your variables, modules
  and history, and `ping` never printed its summary. Now `ping` prints its
  statistics, a script or batch file stops, and the same shell shows its prompt
  again. A command that ignores Ctrl+C has its processes ended; only if that
  fails too, or you press Stop again, is the shell replaced. Stop never types
  anything for you, so it can't answer a waiting question such as `-Confirm`.
- **PowerShell in TurboADB follows the PC's script execution policy**, like a
  normal PowerShell window.
- **Every IVI display starts stopped.** Only a display's own **Start**, or
  **Start all**, starts it; a display you stop stays stopped across rescans,
  and a newly found display arrives stopped. On Linux and macOS each display
  now shows inside its tile.
- **Closing a device tab no longer disconnects a device someone else is
  using.** A network connection is dropped only when TurboADB made it and the
  last tab using it closes, never on a remote or shared adb server.
- **"Close ADB and scrcpy when TurboADB closes" stops only what TurboADB
  started.** An adb server started by Android Studio, a script or a terminal
  keeps running; turning the setting off also leaves separate scrcpy windows
  open.
- **Sharing opens the firewall on Domain and Private networks only.** The
  status line names a Public network you're on and warns that the adb server
  has no password; **Stop sharing** removes the rules.
- **Remote webcam** only runs ffmpeg from folders only administrators can write
  (`C:\Program Files\TurboADB\ffmpeg`), and checks a copied ffmpeg first.
- **The deploy dialog** starts with only the last deploy's hosts and asks
  before deploying to several hosts.
- **A transfer fails only after it stops moving.** A push or pull times out
  after 10 minutes without progress (`--timeout` / `transfer_timeout`), not
  after 10 minutes in all, so big copies over slow links finish (a push to a
  device without `stat`, Android 5 and older, still ends after 10 minutes in
  all). `--timeout 0` means no limit.
- **`turboadb shell -- CMD` and `turboadb adb -- ARGS` stream their output** as
  it arrives and no longer stop after 60 s; `--json` still collects it.
- **Logcat's Filter ignores case**, like Highlight and the CLI's `--grep`; the
  new **Aa** button matches case. Text that isn't a valid regular expression is
  searched as plain text with a hint.
- A `--adb-path`, `--scrcpy-path`, `adb_path` or `TURBOADB_ADB` that doesn't
  exist is now an error instead of silently using another adb: nothing is
  downloaded for it, the CLI exits 3 naming it, and `doctor` names it. The
  window warns and uses its Settings or managed adb, and a stale Settings path
  falls back with a warning.
- `text`, `search` and `send-sms` refuse options written after the words
  instead of typing them; use `--` to type such words.
- Install APK lists `.apk` files only, explains why app bundles can't be
  installed directly, and asks whether several APKs are separate apps or parts
  of one app.
- Restart ADB server refuses to kill a remote adb server it could not start
  again, and says to restart it on that machine.
- Sizes and speeds read the same everywhere (`12.0 MB`, `48.0 MB/s`).

### Fixed

#### Terminals

- **Ctrl+W in a terminal deletes a word again, instead of closing the device
  tab.** The window's shortcuts won over the terminal, so Ctrl+W closed the
  whole tab (shells, logcat, transfers) without asking. The terminal now
  keeps the keys it uses, the window keeps its others (Ctrl+T, Ctrl+B, F1…),
  and a full-screen program such as nano or vi gets every key.
- **Non-English text reaches an `adb shell` started in CMD intact.** It was
  re-encoded for the Windows console on its way, so `echo café` arrived
  garbled.
- **The PowerShell terminal no longer says "Cannot load PSReadline module"
  when TurboADB was started from PowerShell 7** (a Windows Terminal or VS
  Code tab). It inherited PowerShell 7's module folders and loaded its
  PSReadLine, which Windows PowerShell can't use, and a command sent while
  it started could be lost; it now gets Windows PowerShell's folders only,
  as PowerShell 7 itself does.
- **An unfinished title sequence no longer hides the rest of the output**,
  and odd escape sequences can't stall or break a terminal.
- **Ctrl+C and Stop stop the output at once.** After a logcat flood, lines
  kept scrolling for seconds after Ctrl+C, so logcat looked as if it had not
  stopped. Output that was not on screen yet is now skipped (one line says
  how much; **Save…** still has all of it), the device's `^C` and its prompt
  show straight away, and a flood never gets more than about a second ahead
  of the view.
- **The Android shell's terminal is exactly as wide as the view.** The device
  was told a width that ignored the scroll bar, so a full-width `ls` row
  wrapped and its columns went out of line. Progress bars that redraw their
  line in place now show correctly too.
- **Ping, logcat and other long-running commands stream in every terminal.**
  In PowerShell and CMD, Python tools held their output until they ended, and
  `adb logcat | findstr …` or `| grep …` showed nothing until the command
  stopped. Python now runs unbuffered, `| grep` gets `--line-buffered`, and a
  simple `| findstr word` runs `find` in CMD and `Select-String` in PowerShell.
- **No more extra blank lines in PowerShell and CMD.** Enter pressed while a
  command ran, every command inside a typed `adb shell`, `pause`, Stop and
  reconnect notices, and `cls` / `Clear-Host` all added blank lines. The only
  blank lines left are the ones the shell prints itself.
- **Typing while output streams no longer scrambles it**, and a line typed
  before a shell is ready, or while a command runs, shows once.
- Answers typed into a running program (`set /p`, `Read-Host`, `input()`) are
  left alone instead of being swallowed or rewritten, and `Read-Host` shows its
  prompt.
- Stopping or closing a terminal no longer takes down the adb server a command
  typed there had started.
- The Android shell never freezes the window when the device stops reading
  input, shows one prompt after Stop or a reopen, says so when a reopen fails,
  and no longer stays paused after a failed ADB restart.
- After a resize or font change, the next command in the Android shell and in
  PowerShell uses the new width.
- `adb` typed in the PowerShell/CMD terminals of a device on a remote adb
  server reaches that server.
- Tab completion no longer freezes the window on slow or network folders and
  works in quoted paths with spaces.
- Send key offers only keys that do something in that terminal; Clear brings
  the Android shell's prompt back; command history keeps the last 1000 lines.
- Terminal scrollback no longer shows stray "(B", "7" or "=" characters.

#### Logcat

- **A slow Filter or Highlight pattern can no longer freeze the window.** A
  pattern such as `\w+.*\w+Exception` took seconds per screenful and minutes
  to re-mark a long capture. Patterns that slow are now matched as plain text
  (with a note), and highlighting works in short slices.
- **Logcat keeps every line.** While the page was hidden, or during a burst,
  the oldest lines were dropped before they were saved, so Save and the Filter
  missed most of a busy capture. Every line is now saved first, the Filter runs
  before the on-screen limit, and a new filter searches the whole capture.
- Tag, Level and App apply during a capture (it restarts where it left off),
  several tags (`A, B`) work, Highlight changes apply to lines already shown,
  and level colours work in every logcat format.
- Logcat says when it failed, and a live capture resumes after a reboot, an ADB
  restart or a reconnect.
- Filters that could freeze the window, such as `(a|aa)+`, are matched as
  plain text; "Live from now", "Last N + live" and the Crashes preset work on
  Android 4 and older.
- `turboadb logcat`: an invalid `--match` is reported instead of a traceback,
  Ctrl+C prints the match count, output reaches a pipe line by line, a failing
  logcat exits 1 with adb's error, and `--tail 0` is refused.

#### adb and devices

- **Updating the tools or TurboADB no longer trips over open device tabs.**
  They pause and reconnect as they do for Restart ADB; before, their shells
  started a stray adb server that kept the tools folder locked and outlived
  TurboADB.
- **Restart ADB keeps a shared server shared** (it came back on this PC only,
  and other machines lost the devices), waits its turn while a share, tools
  download or update is running, and leaves tabs on another machine's adb
  server alone.
- **Discover Wi-Fi devices updates a saved target** when wireless debugging
  moves to a new port, instead of adding one more each time.
- **Fewer adb processes.** A cold start could launch up to three
  `adb start-server` at once; they now share one. The Phone page no longer runs
  six adb commands in parallel, connecting skips needless round trips, and a
  hard-stopped scrcpy takes its adb helpers with it.
- A first wireless connect to a device that has never seen this PC waits while
  you accept "Allow USB debugging?" instead of failing with "failed to
  authenticate".
- Remote adb servers given by an IPv6 address work, for devices, mirrors, `adb`
  typed in PowerShell/CMD, Wi-Fi discovery, deploy and the remote webcam.
- A "remote" adb server that is really this PC is treated as local everywhere.
- Wireless-debugging devices are shown as network devices; disconnecting one
  says adb can't end that connection instead of claiming it did.
- Connecting with no adb installed downloads platform-tools, and a local adb
  server that fails to start says why.
- The ADB status recovers after a slow first start, and unplugging the last
  device updates the list within about two seconds.
- TurboADB follows `ANDROID_ADB_SERVER_PORT` everywhere, warns when the running
  adb server is a different version, and never stops a server another program
  started at the same moment.
- A device whose details didn't arrive right after connecting is asked again,
  so a busy head unit still gets its IVI Displays tab.
- Text typed into a device is never written to the log; only its length is.
- `shell --su` works on userdebug and eng head units, and runs without `su`
  when adbd is already root.
- Tap bursts tap the right spot on a rotated display, no longer fail on slow
  head units, and fall back to `input` when the touchscreen refuses events.
- `forward` / `reverse` with `tcp:0` show the port adb picked and can remove
  the rule again; `adb remount` says when a reboot is still needed.

#### Files

- **Saving a device file can no longer lose it.** `adb push` deletes a file
  before writing it, so a save from the editor or `turboadb edit` that was cut
  off halfway (a loose cable, a full disk) left no file at all, and a saved
  file got adb's owner. The copy now goes next to the file and is written over
  it on the device, so the file keeps its owner, permissions and SELinux label,
  and a failed save leaves it as it was.
- **A name ending in a line break is no longer taken for its neighbour.** A
  script with Windows line endings can create `out\r` beside `out`; Delete,
  Edit or Paste on the odd row acted on `out`. Such names are now refused with
  a message, as other names that can't be matched exactly are.
- **A Shift-drag from Explorer no longer deletes your files.** A drop is always
  a copy.
- Folders with thousands of entries appear up to three times faster, and
  selecting in them no longer stalls.
- Transfers show real progress while copying, and a pull that is cancelled or
  times out no longer leaves a cut-off file that looks complete.
- Retrying a folder transfer no longer nests the folder (`/sdcard/logs/logs`).
- Rename and Move work on head units older than Android 11, and never move an
  item into a folder of the same name, or into the folder a link of that name
  points to.
- Renaming a PC item accepts only a name, asks before replacing a file and
  never replaces a folder.
- A push or pull this PC refused (a locked file, Program Files) is reported as
  such, without offering adb root.
- The built-in editor saves PC files safely, and the editor and
  `turboadb edit` keep a device file's permissions.
- Paste and `turboadb cp` follow the same rules: links are copied as links, and
  an item of another kind is never overwritten.
- F5 works with two Files tabs side by side; Desktop and Downloads open the real
  folders, including a OneDrive Desktop; device rows show icons on Linux.
- Closing a Files tab stops a device paste or delete after the current item,
  Cancel also drops a transfer still being prepared, and a cancelled transfer
  says what it left behind.

#### Screens, recording and webcam

- **A scrcpy window that stops responding no longer freezes TurboADB.**
- A display that keeps failing to start is no longer retried forever, and a
  display you can't see is not retried behind your back.
- OpenGL is only turned off when scrcpy reports it can't use it.
- Recording a display no longer takes or mutes the device's audio, several
  recordings stopped at once all finish playable, and continuous recording no
  longer loses the time spent saving each part.
- `record` on Linux and macOS stops cleanly on Ctrl+C, and a terminal's Stop
  no longer interferes with stopping a recording.
- Webcam: a stream that ends is reported (and a recording saved) instead of
  freezing, changing Source during a scan works, and camera names with accents
  are listed correctly.

#### App, settings and sharing

- **An error in a background task no longer crashes TurboADB**; it is logged
  and shown once.
- **Saved targets keep saving with one damaged entry in the file**: the file is
  kept aside as `.corrupt-<date>` and the good targets are written back, as a
  manual save already did.
- **Check for updates no longer freezes the window** the first time it runs.
- **The Connect dialog never stays at "scanning…"** after a second scan was
  asked for while one was queued.
- **Saved targets and settings survive other windows and typos.** A window left
  open no longer writes back an old list of targets, and a `sessions.json` or
  `settings.json` that can't be read is kept as `….corrupt-<date>` before it is
  rewritten.
- Closing TurboADB leaves no shells or adb server behind and no longer hangs
  behind a share, restart or several scrcpy windows.
- Share and Stop sharing pause and reconnect the device tabs' shells and
  logcat, won't start during another adb server task, and the Share question
  names the firewall scope. The login auto-start runs the same adb.
- `serve --startup-task` and remote deploy report failure when the startup task
  never starts its server, and the task's server accepts your devices.
- Updating adb and scrcpy restarts a shared server once, including servers
  shared on other ports; a failed upgrade restores the old tools.
- "Run a command on ALL devices" runs on all devices at once.
- Self-update (CLI and window) installs exactly the version PyPI offers, says
  "already up to date" when nothing is newer, and refuses source checkouts
  with the reason.
- `--json` prints a single JSON document for every command (a failure still
  prints one `ERROR:` line), and a command that timed out includes its partial
  output with `"timed_out": true`.
- `turboadb gui` opens straight away, `start-activity` no longer fails on the
  word "error", `edit --editor "code --wait"` works on Windows, and
  `turboadb info` prints aligned lines.
- Opening a second TurboADB no longer deletes the first one's terminal and
  logcat history, and a missing adb path in Settings is reported in the log.
- The Phone page keeps a recipient you typed across refreshes, and the Apps
  filter ignores surrounding spaces.
- Build reports keep fingerprints and dates whole; the start page's "Open
  target" opens Wi-Fi devices without a duplicate tab.

## 2.5.0

### New

- **A transfer history in Files.** Copying a mix of big and small files used to
  show one bar for the current file and a queue count. A **Transfers** panel
  under the panes now shows an overall bar and a live summary ("Pushing 24 of
  57 · 1.2 GB of 2.9 GB · 18.4 MB/s · about 1:32 left"), the running file with
  its own bar and Cancel, and under **Details** a table of every item: status,
  name, direction, size, progress, speed, time, and the destination or adb's
  exact error. Show **All**, **Active**, **Failed** or **Done**; **Retry
  failed**, **Clear finished**, **Copy report** and **Save report…** are one
  click away, and right-clicking a row retries it, opens its folder in the
  other pane, or copies its paths or error. Progress counts **bytes** once the
  sizes are known, so one 4 GB video among 99 photos no longer reads 99 % when
  only the photos are done. Sizes are measured in the background (on the PC
  for a push, with `stat`/`du` on the device for a pull), and no transfer waits
  for them.
- **More than one Files tab on the same device.** **New tab** in the Files
  toolbar, **Ctrl+Shift+T**, **More ▾ → New Files tab**, or right-clicking a
  Files tab opens another one (up to eight). It starts in the same device and PC
  folders as the tab it came from. Each tab has its own listings, selection,
  transfer queue and history. **Files 2**, **Files 3**… sit next to the first
  one and close with their × or a middle-click (a tab that is still copying
  asks first). Split view can show two of them side by side.
- **Another terminal session in one click.** **More ▾ → New terminal
  session**, or right-clicking the **Terminal** tab, opens a second terminal
  tab for the device, with its own Android shell, PowerShell and Command Prompt.
  Before, you had to open the same device again and answer a question.
- **Files shows the system's own icons.** Rows in Files used flat outline
  icons. They now show what Explorer (or Finder, or your Linux desktop's icon
  theme) shows. On the PC side that means the folder icon, special folders such
  as Downloads, each program's own icon, and a shortcut's target. On the device
  side each file gets the icon of its type. A symbolic link gets a small link
  badge, and an APK the PC has no application for gets an Android badge. Where
  the system has no icons of its own, the previous icons stay.

### Changed

- **Bulk file operations report once.** Copying, pushing or pasting hundreds of
  files used to flash one notification per file and leave the last file name
  on screen, with nothing saying the job had finished. Now a single line
  reports the outcome ("Pushed 57 items", "Pushed 56 of 57 items - 1 failed").
  Each file still goes to the log, and a failure is still reported on its own.
- **Lighter on long sessions.** A tap burst no longer keeps every line the
  device prints. Reading SMS stops at the requested limit instead of splitting
  the whole inbox first. Open terminals do less work each time they poll.
  Starting a mirror no longer repeats slow host-name lookups: they are
  remembered for 30 seconds. The adb tool cache no longer grows without limit.
- **GitHub Releases come with notes.** A release page used to list only the
  exe, the wheel and the source package. It now carries that version's
  changelog entry, install instructions and a link to the full list of
  changes. A version with no changelog entry stops the release before it is
  built.

### Fixed

- **Copying to the clipboard now says so.** Terminal copy, the Phone tab's
  **Copy number** and **Copy message**, and the report dialog's **Copy
  summary** confirm with "Copied 3 lines", "Copied the phone number" or
  "Nothing to copy". Before, a copy that worked looked exactly like one that did
  nothing.
- **Installing an APK reports its result.** The package list refresh that
  follows an install replaced the install message within milliseconds, so the
  notification read "1 packages". The result now stays and names the APK.
- **Pasting on the device screen says so.** Ctrl+V on the mirror or the
  screencap view types the clipboard on the device, not in this window. It now
  confirms "Pasted 12 characters to the device", or warns that the clipboard is
  empty.
- **The screencap view could freeze for good.** adb writes notes to stderr
  while it streams, and once about 64 KB piled up, adb stopped sending frames
  without any error. That output is now read as it arrives, and adb's final
  message is still shown when a capture ends.
- **A clock change no longer ends a stream early or makes it run forever.**
  Logcat, streams and screen recordings now time their limits with a steady
  clock rather than the time of day. The time of day can jump with an NTP
  correction, a DST change or a manual change.
- A stream that never sends a newline (a binary dump, a stuck device) can no
  longer use up memory: a line is cut off at 4 MB.
- A transfer that timed out at the very end now raises TurboADB's own
  `ADBTimeoutError` instead of Python's `subprocess.TimeoutExpired`, so
  `safe=True` and `except ADBError` catch it.
- Two background tasks starting at the same time could each download
  platform-tools into the same folder. adb is now looked up once.
- **Startup launchers refuse unsafe paths.** An adb or Python path with a
  quote, a line break or a `%` could break the command line that the Startup
  launcher and the SYSTEM task run. That path is now refused with a clear
  message. `&`, `^`, spaces and non-English letters are still accepted. The
  remote webcam's ffmpeg path is cleaned before it goes into PowerShell, as the
  camera name already was.
- `turboadb scrcpy --audio-dup` with an `--audio-source` other than playback
  stopped scrcpy from starting. The option only exists for the playback source,
  so it is now left out in that case. On its own it still works, and scrcpy
  picks the playback source for it.
- After **Make files writable** retried refused transfers, **Retry failed**
  still listed the same files and would have copied them a second time.
- The Linux CI job failed because one test built a Windows-only path.
- Errors raised while handling another error now keep the original cause in
  the traceback.

## 2.3.0

### New

- **Make device files writable.** When the device refuses a change (permission
  denied, a read-only file system), TurboADB asks which of **adb root**, **adb
  disable-verity** and **adb remount** to run, runs them with any reboot they
  need, and then tries your change again. A terminal that is refused offers the
  same in a toast, and **More ▾ → Root and mount → Make files writable…**
  opens it at any time. Also on the command line (`turboadb make-writable`,
  `turboadb access`) and in Python (`make_writable()`, `access_status()`).
- **Every terminal follows adb root.** After `adb root` or `adb unroot` — from
  the menu or typed in PowerShell or Command Prompt — the Android shell
  reconnects and shows the new prompt (`#` as root), and a PowerShell or CMD tab
  that was inside `adb shell` opens it again in the same device folder. Device
  reboots restore those adb shells too.
- **Rapid tap bursts, on the command line and in Python.** `turboadb tap-burst
  540 1200 --count 5000` taps a point thousands of times for a soak or stress
  test. The whole burst runs as one loop **on the device**, so no tap waits for
  the PC, and where the adb shell may write to the touchscreen the taps go
  straight to it with `sendevent` instead of starting a JVM per tap. `--rate`
  caps taps per second and `--duration` taps for a while instead of counting;
  `turboadb touch-device` shows the touchscreen and whether it is writable.
- **Closing TurboADB closes ADB and scrcpy.** Any scrcpy window it opened is
  closed and the adb server is stopped, so nothing of TurboADB's keeps running
  (and keeps the device busy) after the window is gone. A server shared with
  other machines (`turboadb serve`) is left alone, and **Settings → Startup**
  turns the whole thing off. `turboadb stop-server` does the same by hand.
- **Files works like a file manager.** Drag beside the names to select a block
  of files, **Ctrl+A** selects all, **Enter** opens, **Backspace** goes up,
  **Ctrl+Shift+N** makes a folder and **Esc** clears the selection. On Windows
  **Delete** now moves to the Recycle Bin and **Shift+Delete** deletes for good;
  on the device both delete. Each pane says what it holds ("3 folders, 12 files
  · 2 selected (14.3 MB)") and an empty folder says so.

### Changed

- **Clearer warm colours.** Folder icons (now softly filled), warnings, the
  terminal's yellow, Logcat's W lines and search highlights were a dull tan;
  they are a clear amber now, still checked for contrast in every theme.
- Dates, sizes and permissions in Files no longer end in "…": the columns are
  measured from the font, and on a narrow window Type and then Owner step aside
  so the names keep the room.

### Fixed

- **The GitHub release build could hang.** The bundled exe has no console, so
  writing its self-test result to stderr raised and PyInstaller showed an error
  dialog no one could click; the job waited 6 hours. The exe no longer writes to
  a missing stream, and the workflow gives the step and the job time limits.
- Clicking **Up**, **Refresh** or a pane button in Files no longer takes the
  keyboard away, so Ctrl+A, Delete and F2 keep working afterwards.
- A right-click menu in a file list opens where you clicked (it was one header
  height too low).
- **A rare crash while device work was being cleaned up.** A finished
  background worker could be deleted twice — once by Python, once by the delete
  Qt still had queued — and the second one landed on freed memory, taking the
  app down with no error. Workers are now held until Qt has really deleted
  them, and the Files page no longer keeps a reference cycle with its tables.
- **Settings says what you changed.** Pressing OK always logged "Settings
  saved — theme: Graphite", whatever you had come to change, as if TurboADB had
  swapped your theme; it now names the settings you actually changed ("terminal
  font size", "screen renderer: screencap"), and says so when nothing changed.
- **Settings dropdowns are pickers again.** Terminal font, video quality and
  audio bit rate took a text caret, so a click landed inside the box and a
  half-typed value could stand as the setting. They choose from their list now;
  a value the list doesn't offer (an older or hand-edited setting) is still
  shown and kept. The Connect and target dialogs still take typed hosts and
  serials, as they must.
- **No more "Unable to set geometry" warnings** from the small activity toast.
  A longer message was measured while the toast was still fixed at the previous
  message's size, so Windows was asked for a window shorter than its own text
  and refused it.
- **The desktop tests now pass on Linux CI.** Three of them drove a real
  PowerShell or cmd.exe, which an Ubuntu runner has not got; they skip there or
  use a stand-in shell, so the Linux desktop-test job is green again.

## 2.2.2

### New

- **ADB screencap renderer** for builds where scrcpy can't run: **Settings →
  scrcpy → Screen renderer**, or **Options → Renderer** on one screen. It finds
  the display through `dumpsys display`, streams frames through one long-lived
  adb connection (compressed on the device, a few frames a second), and supports
  tap, drag, long-press, scrolling and typing. Record uses the device's own
  `screenrecord`, so recording works without scrcpy too. scrcpy stays the
  default renderer.
- **Controls on every IVI display:** each tile in the Displays tab has Back,
  Home, Recents, volume, mute, power and screenshot, sent to that display.
- **Calmer themes:** Black and White (a soft near-black and a paper white with
  softened text), plus two new pairs, Slate / Mist (cool blue-grey) and Night /
  Paper (a warm reading pair). Plum / Rose, Forest / Sage and Deep teal / Mint
  were removed; a saved one switches to Graphite or Porcelain. Tab headers have a
  subtle divider, and links, tab scroll arrows and progress text are readable in
  every theme.
- **Saved targets fill themselves:** every device you connect is saved as a
  target, named after the device and never twice (Settings → Startup to turn it
  off).
- Device Control's keys and typing go to the display its screen shows.

### Changed

- Terminals and Logcat use a 12 pt font by default (was 10 pt). A saved 10 pt,
  the old default, moves to 12 pt once; any other size you chose is kept.

### Fixed

- **Device Control on laptop screens:** the screen's toolbar is one row, the
  device picture is larger, the frame-rate label no longer covers it, and the
  controls sit in capped, balanced columns instead of stretching across the
  window. A "Saving the MP4…" line no longer stays after the recording is saved.
- **Maximize works:** in Device Control it hides the controls so the screen
  fills the tab; on an IVI display it shows that display alone. Esc restores.
  The show/hide controls button stays usable while maximized: it brings the
  controls back without leaving Maximize view, and Restore keeps your latest
  choice.
- **Stop inside `adb shell` in PowerShell or Command Prompt** stops only the
  command running on the device and keeps you in adb shell, in the same folder.
  It used to close adb shell and drop you back to the PC prompt. If the device
  command ignores Ctrl+C (or adb stops answering), Stop again reopens adb shell
  in that folder. Command Prompt's copyright banner no longer repeats after Stop.
- **Toasts:** every action shows its toast again (a rate limit hid a second one
  within 4 seconds), short messages no longer wrap onto two lines, long ones
  wrap without clipping, and toasts never overlap or leave the screen. Text
  typed into a device through "Type into the device" is no longer echoed into
  the log or a toast.
- The light line above the Screen / Screenshot / Reboot / More buttons is gone,
  and the Screen button no longer glares in dark themes.
- **Pasting several lines into a terminal** (Android shell, PowerShell,
  Command Prompt) runs each line once, in order, after the previous one
  finishes. Pasted commands were echoed twice in CMD and PowerShell, `cd` and
  history were lost in the Android shell, text typed before the cursor was
  dropped, and a multi-line PowerShell block waited for an extra blank line.
- **Call history on Android Automotive:** the Phone tab queries as the driver's
  user (a car's user 0 is a headless system user) and, when no phone is
  connected over Bluetooth, shows "No phone connected" instead of an error.
- **Theme toggle:** the sun/moon button switches between your last dark and
  your last light theme — from Slate it goes to Porcelain and back, instead of
  to Slate's paired theme. Its arrow lists every theme, and the menus mark the
  current one.
- **IVI displays:** keys typed on a display whose screen could not take keyboard
  focus went to whichever display Android considered focused; they now go to
  that display. Several live displays share a video bit-rate budget, so they no
  longer saturate the USB link together.
- **Fewer adb processes:** a device tab connects with one probe instead of five
  commands, opens its Android shell only when the Terminal is shown, builds
  Logcat, Files, Apps, Phone and Webcam when first opened, and runs at most two
  background adb commands at once. An idle tab starts 4 adb processes in its
  first minute instead of 8, and connecting finishes about three times faster.
- **Less memory:** the first device tab costs about 15 MB instead of 24 MB, and
  each further tab about 3 MB instead of 5 MB; three live screencap screens peak
  20 MB lower.
- Screenshots of a secondary display use its physical display id, which
  `screencap` needs on Android 10 and later.

### Code review

A code-review pass over the whole codebase: correctness fixes, safer downloads,
and CI that actually runs the desktop tests.

### Fixed — device files and commands

- Paths keep their spaces: `turboadb rm "/sdcard/dup "` deleted `/sdcard/dup`,
  because the path normaliser stripped whitespace while the listing preserved
  it. This affected `rm`, `mv`, `cp`, `stat`, `chmod` and the Files tab.
- `touch` can no longer empty an existing file (its fallback truncated it).
- The Files tab deletes through the engine, so it inherits the batching and the
  refusals (`/`, and a folder without "delete folders") the CLI already had; a
  large selection no longer builds one over-long command.
- "New folder" / "New file" reject a name that would escape the folder shown
  (`/etc/x`, `../..`) — the rename dialog already did.
- `ls` keeps names intact on devices whose date column is localised.
- Device commands work on a shell that colourises its output.
- A failed `getprop`, `battery` or `dumpsys` is reported instead of returning a
  blank device identity or an empty build report.
- Taps and scrolls no longer fall back to guessed phone coordinates when the
  screen size can't be read — they say so instead, which matters on head units.
- `am` results are judged by what the device printed: launching an app that was
  already in the foreground counts as success, while a refusal that exits 0
  (`start-activity`, `stop`, `settings`) is now an error.
- `logcat --save ~/boot.log` and `record ~/clips/drive.mp4` expand `~` and
  create the folder, as screenshots already did.
- The device identity no longer shifts a field on builds with no manufacturer
  property.

### Fixed — command line

- `-s @saved-name` now works for `devices`, `discover` and `shell --all`;
  `shell --all` no longer sends locally listed serials to a remote adb server.
- `--json` produces exactly one JSON document everywhere: `pair`, `disconnect`,
  `restart-server` and `scrcpy` honour it, `health --full` / `build-info --full`
  emit `{"ok": true, "report": …}`, `disable-verity --reboot` no longer prints
  two documents, and `record --continuous` reports every part in one object and
  exits non-zero when a part fails.
- The setup commands (`doctor`, `fetch-tools`, `upgrade-tools`, `self-update`,
  `shortcut`, `gui`, `deploy-serve`) accept `--json` before or after the name.
- `fetch-tools --adb-only --scrcpy-only` is refused instead of downloading
  nothing; `serve` reports its failures on stderr.
- `--scrcpy-path` is honoured before deciding to download scrcpy, and `serve`
  never auto-downloads tools — under a system task that installed a second adb
  on port 5037, the classic cause of devices dropping out on Windows.
- `deploy-serve` takes `--password-stdin` or `$TURBOADB_DEPLOY_PASSWORD`, so an
  admin password need not appear in the process list or shell history, and it
  deploys to several hosts in parallel with an overall time budget.
- `edit`, `record --continuous` and logcat filtering moved into the engine
  (`edit_file`, `screen_record_continuous`, `logcat(grep=…, crashes=…)`), so the
  app and the CLI share one implementation.

### Fixed — desktop app

- Closing the window no longer lets finishing background work restart the device
  poll or open dialogs on a closed window.
- Failures reach you: ADB, device-scan, pairing, sharing and deploy errors now
  raise a toast and a status-bar line instead of only a hidden log entry, and a
  burst of errors shows one popup rather than ten.
- Cancelling the Settings dialog fully reverts a previewed theme (icons and
  status dots kept the cancelled palette).
- Rescanning displays no longer stops the screens that are running when the scan
  comes back empty; a display that fails twice retries inside its tile instead of
  opening a stray window, and reports "Show log" in the tile rather than stacking
  dialogs.
- The Displays tab starts screens with the same patience the panel itself uses,
  keeps a tile alive until its screen has really stopped, and slows its polling
  while the tab is hidden.
- Ctrl+C in the PowerShell / Command Prompt tabs no longer freezes the window
  while the process tree is killed.
- The terminal keeps split characters whole, the logcat worker's buffer is
  bounded, the on-screen skip marker survives editing the filter, and the
  scrollback fallback can no longer grow without limit if the log file fails.
- A screen recording and an embedded screen can no longer adopt each other's
  window after a quick Stop/Start.
- The remote webcam is stopped properly when the app quits (it used to leave
  ffmpeg running and a firewall rule open on the remote host), the one-time
  ffmpeg download can be cancelled and has a deadline, and the copy to a remote
  host can no longer hang the Scan button forever.
- `fe80::1`-style IPv6 targets parse correctly.

### Fixed — tools, updates and packaging

- adb downloads are verified against Google's published checksum and size, as
  scrcpy downloads already were; ffmpeg records its checksum and re-checks it on
  every reuse, with `TURBOADB_FFMPEG_URL` / `TURBOADB_FFMPEG_SHA256` to pin a
  build.
- "Stop sharing" succeeds when sharing is already stopped.
- An update check that cannot reach the network says so instead of reporting
  "up to date", and a missing managed copy of adb is installed rather than
  mistaken for current.
- Self-update no longer runs freshly written code inside the old process, and
  the restart starts the new instance only once the old one has exited.
- The Windows startup task pins the adb it was installed with, verifies the
  server really came up, and writes its launcher so a non-ASCII user folder
  works.
- Saved targets and settings survive a second window or a CLI run writing at the
  same time.
- `~/.turboadb` is resolved in one place (`turboadb.user_dir()`).
- Packaging: Linux and macOS are declared, `[all]` includes `argcomplete`, and
  the source archive ships `CLI.md`, `CHANGELOG.md` and `ARCHITECTURE.md`.

### Testing

- CI runs the desktop tests: they needed PyQt5, which CI never installed, so
  about half the suite silently skipped. A GUI job now installs it on Ubuntu and
  Windows and fails if the tests skip anyway.
- The release workflow verifies before it publishes: tag against version, the
  full suite, `twine check`, the packaged executable, and a missing file now
  fails the release instead of publishing a release without it.
- `release.py` restores the version if the upload fails, and rebuilds the
  executable when it is older than the sources it was built from.
- One shared Qt fixture for the whole suite, so a test can no longer pass alone
  and crash in a full run.

## 2.1.0

- The Android terminal's prompt copies the device's own `user@host`, as
  `adb shell` shows it (for example `root@adelegg` on a head unit or
  `shell@V2318` on a phone), instead of `adb@` followed by the model name.
- The display picker lists every display (number, name and size, for example
  `Display 2 · Instrument cluster · 1920x720`) as soon as a device connects,
  instead of only "default display" until Manage displays was opened. Displays
  are listed over adb (`cmd display get-displays`, else `dumpsys display`), so
  connecting never starts scrcpy. `ADBHandler.list_displays()` gained
  `method="auto" | "adb" | "scrcpy"` and returns each display's `name`.
- The IVI Displays tab (also added for any device with several displays) shows
  every display live and controllable side by side, replacing the separate
  window of 2-fps previews whose Control button opened yet another window. The
  displays start one after another the first time the tab opens; each has its
  own Start / Stop, Separate window, screenshot and Record, **Focus** shows only
  one display, and Start all / Stop all / Rescan sit at the top. Options → All
  displays opens the tab.
- Phone tab on customised head units: it first checks what the device has
  (`ADBHandler.phone_support()`, `turboadb phone-support`) instead of showing
  errors. No telephony is a grey "No telephony" with no warnings; a missing call
  log or SMS store says "No call history / No messages on this device"; with no
  standard phone app, Call, Open in dialler and Compose are disabled and an
  "Open …" button starts the head unit's own phone app. `dial()`, `call()` and
  `send_sms()` now say "No app on this device handles …" instead of failing
  silently or with "device rejected the command".
- A complete command-line reference: `CLI.md` and a new website page
  (`docs/cli.html`, with live command search) document every command with
  its options, examples, global options, JSON output, exit codes and
  environment variables. A test keeps both in step with the parser.
- The CLI now covers everything the app does (94 commands):
  - **Device files:** `ls`, `mkdir`, `touch`, `rm [-r]`, `mv [-f]`, `cp`, `stat`,
    and `edit` (open a device text file in a local editor; it is saved back only
    when changed, keeping its permissions).
  - **Devices:** `state`, `serialno`, `ip`, `wait [SECONDS]`, `adb -- ARGS`
    (any adb command for the selected device), `discover --connect`, and saved
    targets (`targets list|add|remove|export|import`, then `-s @NAME`).
  - **Shell:** `shell` with no command opens an interactive shell; `shell --all`
    runs a command on every device; `shell --batch FILE [--keep-going]`.
  - **Logs:** `logcat --filter TAG:LEVEL`, `--grep REGEX`, `--crashes`.
  - **Apps:** `start-activity` with `--action` / `--data` / `--es` / `--ei` /
    `--ez`, `activity`, `grant`, `revoke`, `install --test`, and
    `packages --enabled --disabled --path`.
  - **Screens and input:** `displays`, `--display N` on `screenshot`, `record`,
    `key`, `text`, `tap`, `swipe` and `scroll`; `record --continuous` (past the
    3-minute cap, in parts); `tap X Y`, `swipe`, several keys in one `key`, and
    `key --longpress`; `brightness --get / --level / --step`;
    `notifications expand|collapse`; `mobile-data on|off`.
  - **scrcpy:** `--display-id`, `--compat` (the head-unit profile),
    `--video-codec`, `--crop`, `--render-driver`, `--keyboard`,
    `--force-adb-forward`, `--record-format`, `--no-playback`, `--no-stay-awake`,
    `--show-touches`, `--fullscreen`, `--always-on-top`, `--window-borderless`,
    `--window-title` and `--log FILE`.
  - **Status:** `getprop [NAME]`, `call-state`, `health --full -o FILE`,
    `build-info --full -o FILE`.
  - **System:** `reboot fastboot`, `reboot --wait`, `disable-verity --reboot` /
    `enable-verity --reboot`, and `mount-rw [PATH]`.
  - **Forwarding:** `forward` / `reverse --list`, `--remove SPEC`,
    `--remove-all` and `--no-wait`.
  - **Sharing and updates:** `serve --status` / `--stop`, `deploy-serve --ssl`,
    `self-update --check`.
  - **Open:** `open youtube` (also `maps`, `spotify`, `browser`, `play-store`).
- The engine gained the matching methods: `list_dir`, `make_dir`, `touch`,
  `remove`, `move`, `copy`, `stat_path`, `chmod`, `list_reverses`,
  `remove_reverse`, `remove_forward`, `remove_all_reverses`, `battery_status`,
  `build_properties`, `interactive_shell` and `wait_for_boot`. The Files tab's
  device-shell helpers moved to `turboadb.remotefs` so the CLI and the GUI share
  them.
- CLI fixes:
  - `logcat --dump --tail N` printed the whole buffer; it now prints the last N
    lines.
  - `--timeout` now also limits push, pull and bugreport.
  - `--scrcpy-path` is accepted.
  - `--json` is honoured by every command that prints a result, instead of being
    silently ignored by most of them.
- Device Control on a big monitor: the controls sit beside the screen or in a
  strip below it, whichever shows the device screen larger, and beside a wide
  head-unit screen they stay one narrow column instead of taking a third of
  the window.

## 2.0.0

A redesigned app, the Windows executable back inside the pip package, and a
full code-review pass.

**Highlights**

- **One install, exe included:** the wheel bundles the Windows GUI executable,
  so `pip install turboadb` gives you `turboadb-gui` even without PyQt5. The same
  `TurboADB-2.0.0-win64.exe` is attached to the GitHub Release.
- **Phone tab:** dialler with keypad, live call state, recent calls and messages.
- **Redesigned window:** colourful theme-following icons, a Device Control
  control centre, no device header (actions sit beside the section tabs) and a
  boxed two-line welcome banner in every terminal.
- **Device type detection:** Android Automotive, infotainment head unit, TV,
  watch, tablet or phone, which picks the IVI-compatible screen profile.
- **Calmer themes:** Graphite / Porcelain by default plus Mocha / Latte,
  Forest / Sage, Plum / Rose and Deep teal / Mint; light themes are dimmer.
- **Better screen mirroring:** starts on the first click, sharper video, typing
  straight on the embedded screen, and recording without restarting the view.
- **Real Windows shells:** PowerShell and Command Prompt tabs run Python, Git,
  `where`, current-folder programs and non-English text like a normal console.
- **Notifications:** every action shows a small toast; errors show a red popup
  with a sound and a Copy button.

### Details

- New **Phone** tab for each device: a dialler with a keypad and Call / End /
  Answer / Open in dialler, a live call-state pill (Idle, Ringing, In call or
  No telephony), colour-coded recent calls with Call back, and messages with a
  Compose in Messages box. Enter only opens the dialler and Call back only
  fills the number in, so nothing rings by accident. If the device refuses the
  call log or messages, the list shows the reason instead of an error.
- The screen mirror embedded in a tab works again. The scrcpy window is now
  made a child window before it is re-parented and the attachment is checked
  with the correct Windows call; previously every embed was wrongly treated as
  rejected and fell back to a separate window. The status line no longer sticks
  on "embedding…" when a real fallback happens.
- The first Start click in Device Control now works right after TurboADB
  launches. The window used to be adopted while scrcpy was still preparing its
  first frame on a cold ADB server, which made scrcpy exit and showed a
  "didn't start — retrying" toast before the automatic retry worked. It is now
  embedded only once scrcpy has shown its window.
- Webcam: starting no longer flashes "Camera stopped" while the feed comes up.
  A camera that rejects the requested frame rate switches to its native mode
  within about 0.3 s and is remembered for later starts; the status says
  "Starting…" until the first frame arrives, and a camera that stays silent
  reports "No video" after 12 s instead of waiting forever.
- File browser: deleting, renaming or pulling a file whose name starts or ends
  with spaces no longer acts on a different file; pasting a folder into its own
  subfolder is refused instead of copying without end; Delete, F2, F4, Ctrl+C
  and Ctrl+V work again; push, pull and paste onto an existing folder merge
  (asking before overwriting) instead of nesting a copy; rename asks before
  replacing; saving an edited device file keeps its permissions; symlinked
  files and folders can be pulled and edited; unreadable entries are listed as
  "Unknown"; a mistyped path no longer becomes the current folder; local
  delete handles read-only files and junctions; the editor keeps non-breaking
  spaces and refuses device nodes and oversize targets; transfers can be
  cancelled; and pulled names Windows can't store are renamed and logged.
- CLI: global options such as `--adb-host`, `--json` and `-s` work before or
  after the subcommand, and `connect` / `pair` / `disconnect` honour
  `--adb-host`. Commands exit 1 when the device refuses an action, unexpected
  errors print one line instead of a traceback, `--timeout` no longer disables
  the 60 s default, `scrcpy --no-control` starts, `scrcpy -s ip:port` connects
  first, split-APK `install` passes `--downgrade`, and Ctrl+C during `record`
  stops and still saves the MP4.
- Tools: automatic fetching only installs a missing `adb` / `scrcpy` and never
  upgrades (so a routine command can't restart the shared ADB server); Linux and
  macOS commands no longer re-check for updates on every run; `find_adb` no
  longer changes `PATH` / `ADB`, and an explicit path beats `TURBOADB_ADB`,
  which beats the GUI setting.
- Engine: text passed to device commands (URLs, package names, SMS bodies,
  paths, typed text) is quoted for the device shell, and `%` is typed
  literally. Port-forward removal is scoped to the device and reports failure.
  Root, unroot, remount, verity and remount-rw raise on refusal instead of
  reporting "ok"; install errors show adb's real reason; `get_state` reports
  `unauthorized` / `offline`. `tel:`, `geo:`, `mailto:` and `market:` links keep
  their scheme and `#` is encoded in dial codes. Screenshots never silently
  return a different display. Call-log and SMS queries return complete
  multi-line rows and surface permission errors. Safe mode never raises for
  invalid arguments, and `with ADBHandler(...)` only disconnects connections it
  opened. Raw `$ adb …` traces log at DEBUG and the library no longer installs
  its own log handler.
- New API: `ADBHandler.restart_server()`, `config.parse_host_port()`,
  `scrcpy.TUNNEL_PORT_FIREWALL_RANGE`, `install_multiple(downgrade=)`,
  `shell_many(safe=, timeout=, su=, check=)` and `ShellSession.at_eof`;
  `ForwardHandle.close()` returns whether removal succeeded.
- Sharing: the shared ADB server no longer reports success when it failed to
  bind, remote deploy no longer fails on harmless stderr output, and enabling
  auto-start from the standalone executable gives a clear error instead of
  opening the GUI at every login.

- Redesigned window. The top bar now holds only global actions (Connect, ADB
  server, Tools, plus theme, log, settings and help icons) instead of repeating
  the device sections. The Devices sidebar is a fixed panel with a device
  count, a + button, a list sized to its devices and an empty state. The log
  panel no longer repeats its title, and the Settings,
  Connect, Session, Deploy and Report dialogs share aligned forms with a footer
  holding the primary button.
- Colourful icons: a new set of theme-following vector icons replaces the emoji
  across the top bar, menus, sidebar, section tabs and every page and dialog.
  Each section keeps one colour (Terminal teal, Logcat amber, Files blue,
  Device Control purple, Apps orange, Phone green, Webcam red), and actions
  are colour-coded (start green, delete red, save teal). File lists show
  folder and file-type icons instead of emoji prefixes, with folders still
  sorted first. Logcat, Apps and Webcam show a hint while empty.
- Terminals: the Android / PowerShell / CMD switcher shares one row with the
  terminal actions, so terminals get more height. The font stays 10 pt unless you choose another size in
  Settings or with zoom. Zooming one terminal (A+ / A− or Ctrl + wheel)
  resizes all of them together.
- The window opens maximized, and page toolbars wrap onto a second row instead
  of widening the window: opening a device used to demand 2,002 px, which
  pushed the right side (including the device controls) off the screen.
- Sharper embedded screen: scrcpy now draws with OpenGL and trilinear
  filtering, so small text stays crisp when the phone is scaled down (it falls
  back to scrcpy's default renderer if OpenGL fails), and the default video
  bitrate is 16 Mbit/s (settings still carrying the old 8M default move once).
  The "Click here, then type" bar under the screen is gone; type on the screen
  itself or use Device Control's Keyboard section.
- Device list: the ‹ button in its header (or Ctrl+B) hides it, and a slim bar
  with a › arrow on the window's left edge brings it back. The list hides
  itself while a device screen is showing and returns when the screen stops.
  Connected and Saved targets are separate boxes with underlined headers and
  clearer icons, and Device Control has its own screen-and-pointer icon.
- Themes switch in about 0.12 s with a device open (was about 0.8 s): pages
  no longer carry their own stylesheets, and the Themes menu and Settings list
  the dark and light palettes as separate groups. The logcat right-click menu
  is readable in light themes again.
- Notifications: every action updates the status bar and shows a small toast
  (one toast, updated in place); errors show a large red toast at the bottom
  with an alert sound. The log panel's "Silent" option now only mutes popups
  while the log is open; it used to hide every warning toast.
- Typing on the embedded screen works without the old typing bar and is fast:
  click anywhere on the screen, including the video, and the PC keyboard goes
  straight to scrcpy, so keys arrive immediately and a held key stops repeating
  when released. If Windows refuses that focus hand-off, keys go over ADB
  instead, where held-key repeats are dropped while a key is still being sent
  and identical keys are sent together, so Backspace no longer keeps deleting
  after you let go. (With the direct route, symbols from non-US keyboard
  layouts and IME input are not typed; UHID keyboard mode is unaffected.)
- Recording while the screen is live no longer restarts or blanks it. A second,
  windowless scrcpy records alongside the live view (falling back to on-device
  recording if it can't start), and stopping it finalises the MP4 properly
  instead of killing scrcpy and leaving an unplayable file.
- The "Screen is off" placeholder follows the display's real shape: head units,
  clusters and other wide displays show a display frame (with a car icon for
  automotive devices) and phones a phone frame.
- Device type detection: `ADBHandler.device_kind()` (also merged into
  `device_info()` and `turboadb info`) classifies a device as Android
  Automotive (the automotive feature or build characteristic), an infotainment
  head unit running ordinary Android (no telephony and a landscape display),
  TV, watch, tablet or phone, with the evidence it used. Both car kinds get the
  IVI-compatible screen profile, the display-shaped placeholder and the IVI
  displays tab.
- The device page no longer has a header row: Screen, Screenshot, Reboot and
  More sit at the right end of the section tabs, and the terminals open with a
  two-line welcome banner (the Android one shows the connection, device type,
  Android version, CPU and serial). The "TurboADB" title next to Connect is
  gone.
- Light themes are dimmer (page brightness about a third lower) so they are
  no longer glaring; every text colour still meets the contrast checks.
- Toasts no longer print "QWindowsWindow::setGeometry: Unable to set
  geometry" warnings.
- Connecting no longer shows a red "shell failed: adb command timed out after
  0.45s" error when the phone is a little slow to answer the first identity
  check: the check (`ADBHandler.quick_identity()`) now allows 1.5 s, also reads
  the CPU type, and a slow reply is logged quietly. The background device
  details request no longer raises error popups either, so the terminal banner
  keeps the device's details. The red error popup has a Copy button, because
  Ctrl+C there went to the terminal and stopped its command.
- PowerShell and Command Prompt tabs behave like normal Windows shells:
  - **Frozen exe leaks:** the exe no longer passes its internal variables
    (`_PYI_*`, `QT_PLUGIN_PATH`, `_MEI…` PATH entries) or its private DLL search
    folder to the shells, which broke Python, Git and other tools there. The
    source run no longer adds PyQt5's Qt folder to PATH.
  - **Current-folder programs:** in CMD, `tool.exe` runs the copy in the current
    folder even when TurboADB was started from a shell that disabled that.
  - **Registry variables:** new ones are expanded the way Windows expands them.
  - **Non-English text:** it types, prints and works in paths (UTF-8 in both shells).
  - **Tab completion:** it offers `.\tool.exe` for programs in the current
    folder and follows `cd` / `pushd`.
  - **Interactive programs:** a bare `python`, `py` or `node` shows its prompt
    instead of seeming to hang (its input is a pipe, so it is started with
    `-i`), and in PowerShell `where python` runs `where.exe` (`where` is
    PowerShell's alias for `Where-Object`).
- Device Control is a control centre: while the screen is off, a device-shaped
  frame offers Start screen and Open in separate window; controls are large
  Back / Home / Recents buttons, media and volume icon buttons, one Wi-Fi /
  Bluetooth / Mobile data / Airplane / Hotspot tile each with On and Off, and
  colourful app launcher tiles and keyboard keys.
- The status bar no longer says "no device connected" while devices are
  attached but not yet opened.
- New themes: the default pair is Graphite (dark) and Porcelain (light),
  layered neutral surfaces with soft text instead of pure black or glaring
  white. Mocha/Latte, Forest/Sage, Plum/Rose and Deep teal/Mint are extra pairs
  in Settings and the Themes menu, and the top-bar toggle switches to the other
  half of the current pair. Terminal,
  logcat and log panels use toned-down ANSI and level colours, every colour
  comes from one palette, live theme switches also update placeholder text,
  text colours are tested for readable contrast, and tab labels are no longer
  clipped.
- Closing a device tab or its screen panel no longer stops half-way (leaving
  adb, logcat or scrcpy running) when a background task had already finished.
- Pairing, the shell-lost check and "refresh shortcuts" no longer freeze the
  window; a shell that keeps dropping stops reconnecting after three attempts
  in 30 s and waits for the device instead.
- A closed tab's reconnect loop stops immediately; quitting during an ADB
  server restart no longer crashes; the Webcam tab can be reopened after
  closing it; a second screenshot can no longer destroy one in progress; a
  cancelled screen start no longer leaves Record stuck on "Starting recording…".
- Screen mirror: closing a tab during a recording finishes the MP4 instead of
  truncating it; a failed embed falls back to a separate window; the window no
  longer flashes at the desktop corner while a recording closes; long sessions
  stop re-reading the whole scrcpy log twice a second; closing the IVI display
  wall no longer freezes; typed text and taps keep their order; scrcpy's
  temporary logs are cleaned up.
- Device tabs: Stop / Ctrl+C in the Android shell no longer kills every logcat
  on the device (including the Logcat tab); a Reconnect button appears after a
  failed connection, a reconnect timeout or a reboot to recovery/bootloader;
  Device → Mirror honours the selected display and the IVI compatibility
  default; a USB "only device" target no longer opens a second tab.
- Main window: changing the ADB path in Settings offers to restart the ADB
  server; warning toasts are rate-limited; Help opens the documentation site;
  the "up to date" dialog shows the real tool versions; device polling pauses
  while the ADB server restarts.
- File browser: the built-in editor keeps line endings and refuses files it
  can't decode instead of corrupting them; folder symlinks such as `/sdcard`
  open as folders; transfers run one at a time; local copy, delete and folder
  listing run off the UI thread; device paths are quoted.
- Logcat keeps working after a one-off dump or stop, an early Stop no longer
  leaks `adb logcat`, and changing the filter redraws a bounded slice.
- Webcam: the remote stream's firewall rule is limited to this PC and removed
  when the stream stops; closing during a remote start stops the remote
  ffmpeg; long recordings are no longer cut off while finalising; the ffmpeg
  download is written atomically.
- "Save full output" reports failures instead of silently truncating, and
  writes off the UI thread. Closing a local terminal also ends programs it
  started.
- Terminal: 256-colour and true-colour output, `ESC ( B`, erase-to-line-start,
  PageUp/PageDown and `cd -` / quoted directories now behave correctly; split
  escape sequences no longer leak into saved logs; font zoom is debounced.
- Settings are type-checked on load, cached, and written atomically under a
  lock; the Settings dialog saves only what you changed. The unused "open docs
  on first run" option was removed.
- Dialogs clean up after themselves; editing a saved target renames it instead
  of creating a copy, and incomplete targets are rejected before saving.
  Repeated error popups are rate-limited.

### Release baseline

- Removed the unused split/tile workspace mode and its obsolete menu and
  documentation entries.
- Standardized the package and UI on the 2.0.0 release version.
- The wheel bundles the Windows GUI executable (`turboadb/bin/turboadb-gui.exe`),
  and GitHub Releases carry the same versioned `TurboADB-<version>-win64.exe`.
  `turboadb-gui` starts the bundled executable when PyQt5 isn't installed.
  `scripts/release.py` builds or reuses the executable, bundles it and checks
  the wheel contains it (`--no-exe` builds a lean package).
- Refined device-session startup, terminal focus recovery, shell naming, and
  live-device handling introduced during the 1.1.x stabilization work.
- Reworked the layered tab UI with native Qt fade transitions and clear primary,
  device, and terminal tab hierarchy; removed the harsh nested-tab divider.
- Added persistent ADB/device/version status indicators and a reordered
  **Device Control** toolbar.
- Added an automotive-only IVI display wall with simultaneous lightweight
  previews and per-display control, maximise, screenshot, and recording actions.
- Serialized scrcpy start/stop/record transitions so cancelled launches and
  retries cannot create duplicate recording sessions or overlapping windows.
- Made device input FIFO and bounded, hardened embedded keyboard focus and tab
  shutdown, and isolated each device-side recording by remote file and PID.
- Allowed concurrent remote mirrors to select from TCP 27184-27199 instead of
  forcing every session onto the same tunnel port.

## 1.1.17

Release packaging and stability follow-up.

- Fixed duplicate device-tab creation and reduced the fallback device poll rate;
  event-driven ADB tracking remains the primary update path.
- Hardened ADB socket reads, reconnect handling, transfer cancellation, IPv6
  target formatting, persistence writes, and remote-deploy input validation.
- Fixed local-terminal completion so a nested `adb shell` never receives Windows
  folder suggestions or alters the local shell path.
- Restored the framed terminal welcome banner while removing the redundant
  date/time prompt strip; PowerShell/CMD and ADB prompts retain the active path.
- Added Windows single-instance protection and targeted regression coverage.

## 1.1.16

Comprehensive architectural hardening, concurrency safety, and code quality pass.

- **Instant Event-Driven Device Detection:** Added `_DeviceTracker` socket stream on `host:track-devices-l`. Devices are detected and reported in ~1.3ms the moment they are plugged in or unplugged, eliminating the 2-second polling latency.
- **ADB Server Daemon Stability Fix:** Detached Windows daemon process launch (`DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP`) preventing fatal pipe ACK aborts (`cannot write ACK to handle The pipe is being closed (232)`).
- **TCP RST Abort Elimination:** Removed `SO_LINGER(1, 0)` from socket queries to prevent Windows Winsock `WSAECONNRESET` disconnects on port 5037.
- **Smart UI Debouncing & Shell Reconnect:** Added signature caching in `MainWindow._on_devices()` to eliminate list flicker and required 2 consecutive empty polls before declaring devices disconnected. Guarded `_on_shell_lost()` with device state check to restart shell cleanly without disabling UI actions.
- **Pixel-Perfect Monospace Welcome Banner:** Exact unicode character width calculation and strict monospace CSS rules ensuring pristine right-border alignment on terminal banners.
- **Lazy Remote File Browser:** Remote directory listing deferred until the Files subtab is viewed, keeping USB bandwidth free during shell startup.
- **Fully Enclosed Terminal Welcome Boxes:** Replaced unclosed right ASCII borders on terminal welcome boxes with ANSI-aware enclosed boxes (`┌─ ┐`, `│ │`, `└─ ┘`) across Android Shell, PowerShell, and Command Prompt sessions.
- **Autonomous Tool-Side ADB Server Lifecycle:** TurboADB now self-starts and verifies the local ADB daemon on application launch in a background worker (`_AdbInitThread`), eliminating reliance on external commands or pre-running daemons. Added immediate `Detecting devices…` visual feedback in the sidebar and Welcome screen.
- **Zero-Freeze GUI:** Synchronous ADB execution (`device_info`, scrcpy mirror start, and logcat buffer clearing) offloaded to background threads. Tab-completion in the terminal capped with a 1.5s timeout and safe fallback.
- **Process & Handle Leak Elimination:** Fixed child process reaping across `ShellSession`, `iter_lines`, and `ScrcpySession` by ensuring OS pipe handles are explicitly closed and child processes waited on.
- **Qt Memory Leak Protection:** Tabs closed in the GUI now destroy underlying C++ Qt widgets (`deleteLater()`). Circular `QThread` lambda closures across all panels replaced with structured tracking to avoid retaining worker threads.
- **Zip-Slip & Path Traversal Hardening:** Archive extraction in `toolsdl` fully sanitized across all extraction paths.
- **Type Safety & Data Handling:** `CommandResult.stdout` supports both `str` and raw `bytes`, with safe decoding in `text` and `lines` properties. IPv6 bracketed hosts and port extraction normalized without corrupting hexadecimal segments.

## 1.1.15

Hardening pass before a proper release.

- **No more stranded mirror window.** 1.1.14 launches scrcpy off-screen so it can
  embed without flashing. If embedding then failed (window couldn't be adopted,
  or timed out), the window was left off-screen and invisible while the tool
  claimed it was "running in its own window". It's now **rescued on-screen** with
  a real title bar / resize frame so it's usable as a plain scrcpy window, and
  the embed state is cleared so a later close doesn't trigger a relaunch loop.

## 1.1.14

- **Mirror opens embedded — no separate-window flash.** The mirror used to pop
  up as its own top-level window for a moment and then jump into the tool. Now
  scrcpy is launched **off-screen**, renders its first frame there, and is
  adopted into the panel only once it has settled — so it appears *inside* the
  tool from the start, with nothing flashing on screen first. (This reuses the
  same off-screen trick already used for clean screen recording.)
- **A proper welcome screen.** Instead of a blank rectangle when no device is
  open, the central area now shows a start page: the TurboADB
  banner, quick-start tiles (New target · Open selected · Host webcam · Get /
  update tools), a few getting-started hints, and a live footer that reflects
  how many devices are connected. It appears whenever the last tab is closed and
  steps aside the moment you open a device.

## 1.1.13

Native keyboard now types on the embedded screen (thank you for confirming) —
this release makes the mirror open on the **first** click, no failed attempt.

- **First-click start, done properly.** Your log showed scrcpy render
  (`Renderer: direct3d11`) and then die ~1 s later — right after we adopted its
  window. The cause: we reparented the window *the instant it appeared*, while
  scrcpy's SDL was still bringing up its Direct3D swapchain and hadn't drawn its
  first frame; reparenting mid-init made it lose the graphics device and exit,
  so it only worked on the (slightly slower) second attempt. Now we let the
  window **settle its first frame (~0.6 s) before adopting it**, so the first
  click embeds a stable window and stays up. The auto-retry from 1.1.12 remains
  as a safety net, but it should rarely fire now.

## 1.1.12

Two fixes from your logs.

- **First-click mirror start (for real this time).** The log showed the mirror
  *embedded and then ended ~2 s later*, and because it had briefly embedded we
  wrongly treated that as a normal close and did **not** retry — so you had to
  open it a second time. A mirror that dies within a few seconds of starting is
  now correctly seen as a **failed start and auto-retried** (an embedded window
  can only be closed via Stop, which is handled separately, so a quick
  unexpected exit is always a crash to retry). The second attempt — which
  already worked when you did it by hand — now happens automatically.
- **Type directly on the embedded screen.** Getting keyboard *focus* into the
  reparented foreign scrcpy window is unreliable across GPU/RDP sessions (that's
  why you kept needing the field). So the embedded mirror's container now
  **captures keyboard itself and sends it to the device over adb** — the same
  path the keyboard bar proved works on your device — while scrcpy keeps the
  video and the mouse. Move the mouse over the embedded screen and type: it goes
  to the device. The ⌨ bar and 🎯 button remain as fallbacks.

## 1.1.11

- **Type directly on the Live View image.** Live View is a screencap stream (a
  plain image), so it never had a keyboard path of its own — typing only worked
  in the separate field. Now the Live View **takes keyboard focus when you click
  it** and forwards every key (letters, digits, Enter, Backspace, Tab, arrows,
  and pasted text) straight to the device over adb. So on **any** device — normal
  phone or IVI — you click the screen and type, and it lands on the device.
  (The keyboard field stays as an alternative.)

  Between this and the earlier fixes there are now three ways to type into a
  mirror, all working: a **separate-window** scrcpy (fully native), the
  **embedded** window (focus is kept on it while you hover), and **Live View**
  (click + type, via adb — the most universal).

## 1.1.10

- **Type directly into the EMBEDDED mirror now.** In the embedded (Control +
  Mirror) view, mouse worked but keys didn't — because Windows routes clicks by
  position but keyboard needs *focus*, and a reparented foreign window doesn't
  hold it. TurboADB now **keeps keyboard focus on the embedded scrcpy window
  while your pointer is over the screen** (and the app is active), so you can
  type straight into the mirror — no more going through the tool's keyboard bar.
  It's polite: it doesn't grab focus while you're deliberately using that bar or
  clicking the controls, and the bar / 🎯 button remain as fallbacks. A
  separate-window mirror was already fully native.

## 1.1.9

- **Type directly in the mirror again.** Native scrcpy keyboard/mouse was never
  disabled — a mirror in its *own window* takes input directly, exactly like
  plain scrcpy. The confusion was that the tool's keyboard bar was shown even
  then, as if you had to use it. Now that bar only appears where scrcpy's own
  keyboard genuinely isn't available — the **embedded** window (foreign-window
  focus is unreliable) and **Live View** (a screencap stream has no input path).
  A separate-window mirror shows **no** keyboard bar: just click it and type.
  (Separate window remains the default for the ▶ Mirror button.)
- **File-list checkboxes are themed.** The multi-select checkboxes used the raw
  OS control, which looked out of place; they now match the app's styling in
  both light and dark themes.

## 1.1.8

- **Mirror starts on the first click now.** The real defect: scrcpy's log is
  block-buffered to a file, so its "started" markers don't appear while it's
  running — which meant a working *separate-window* mirror was never confirmed,
  and a *hung* first launch (the common server-push race, even on ordinary
  phones) was never detected, so you had to open the mirror a second time.
  Readiness is now detected by **scrcpy's window actually existing** (works for
  embedded and separate-window alike), and a **startup watchdog** kills a launch
  that shows no window within 6 s and auto-retries it — so a single click now
  brings the mirror up by itself. If it genuinely can't start, you still get
  scrcpy's real log and reason.
- **"Empty this folder" keeps the folder.** It now deletes only the *contents*
  (files and sub-folders, dotfiles included) using absolute-path globs that can
  never match `.`/`..`, so the folder itself stays and you can add files to it
  again immediately.
- **Create files.** A new **New file** action (button + right-click) makes an
  empty file in the current directory.
- **Multi-select with checkboxes.** Every entry now has a checkbox — tick as many
  as you like with single clicks (no Ctrl needed); all actions (download, delete,
  …) act on the ticked items. Ctrl/Shift-click still works too.

## 1.1.7

- **"scrcpy started but showed nothing" is fixed.** The success check was too
  loose — scrcpy prints ``Device: …`` the instant it *connects*, before it opens
  a decoder, so a connect-then-fail was treated as a working start and left
  alone. Now only a real *renderer/texture/recording* line counts as up, so a
  failed start is properly detected — and **auto-retried**: first the same way
  (most first-launch failures, even on ordinary phones, are a transient
  server-push race that a second attempt just fixes), then compatibility mode in
  a separate window. If all three attempts fail you get scrcpy's **actual log
  and the real reason**, never a silent "started".
- **Saved files go to your Downloads folder** by default — screenshots,
  recordings, pulled files, logcat/terminal logs, bugreports and webcam captures
  — instead of an arbitrary location.
- **Files: full right-click menu.** Open, Copy to my PC, Rename, Delete
  (files *and* folders), **Delete EVERYTHING in this folder**, Select all / Clear
  selection, Upload here, New folder, Refresh — alongside the existing
  multi-select (Ctrl/Shift-click, Ctrl+A) and Delete-key support.
- **Shell welcome banner redone** as a clean bordered box (device · system · ABI
  · access), **without** the tips line, and the app **version now appears only in
  the status bar** — not in the banner or the ready message.

## 1.1.6

- **A welcome header on every shell.** Opening a device's Shell
  tab now greets you with a tidy coloured banner — the device model,
  Android version + SDK, ABI, serial and how you're connected (USB / network /
  remote adb server), plus a one-line reminder of the terminal shortcuts (↑/↓
  history, Tab completion, Ctrl+wheel zoom, Stop halts logcat). Automotive/IVI
  targets get a 🚗 badge and an "Android Automotive" note. Shown once per tab
  (not on Stop→reopen), and included in the saved terminal log.

## 1.1.5

A round of fixes from real usage — mirror reliability, the terminal, logcat,
files, and tabs.

- **scrcpy failures now tell you why.** A mirror that doesn't come up is
  auto-retried (compatibility mode, then a separate window) and, if it still
  won't start, a dialog shows scrcpy's **actual output and the exact reason**
  instead of a silent "mirror ended".
- **Flaky automotive start fixed.** A start that never renders is retried
  automatically up to twice with progressively safer options — the "had to try
  2–3 times" behaviour on head units is now done for you on the first click.
- **Ctrl + mouse-wheel (and Ctrl +/−) zoom** the text size in the terminal and
  the logcat view; the chosen size is remembered.
- **Right-click a tab** for Close, Close others, Close to the left, Close to the
  right, and Close all.
- **Terminal ↑/↓ recall previous/next commands.** The console now takes keyboard
  focus when you open the Shell tab, so the history keys (which were going
  nowhere because focus sat on the tab bar) work.
- **Files: multi-select and folder delete.** Ctrl/Shift-click to select several
  entries (Ctrl+A for all), Delete removes them — files and whole folders,
  recursively — in one confirmed step; F2 renames; a combined Upload picker for
  files or a folder. Downloading several items pulls them into a chosen folder.
- **`logcat` in the shell actually stops now.** Killing the local adb didn't
  reliably kill an orphaned device-side `logcat`, so it kept streaming after
  Stop; TurboADB now reaps it over a separate connection.
- **No more UI hang under a flood.** The shell reader coalesces a burst of output
  into a few batched updates instead of thousands of cross-thread signals
  (interactive output stays instant), and stopping a runaway `logcat` (above)
  removes the flood at its source.

## 1.1.4

Makes typing actually work on every device, and de-clutters the mirror toolbar.

- **A device-keyboard bar that always works.** Whenever you're mirroring or in
  Live View, a keyboard field appears under the screen: click it and every key
  you press — letters, digits, Enter, Backspace, Tab, arrows, and pasted text —
  is sent straight to the device over adb (`input text` / `keyevent`). Because
  it's a normal field inside TurboADB, it does **not** depend on any Win32
  window-focus behaviour, so it types reliably on a **normal phone and on an IVI
  head unit alike**, whether the mirror is embedded or in its own window, local
  or over RDP. This is now the primary, guaranteed way to type.
- **Embedded-window keyboard reworked.** The embed now converts the scrcpy
  window to a proper `WS_CHILD` child (the standard approach real embedders use)
  and, on the 🎯 Mirror keys button, brings TurboADB to the foreground and hands
  keyboard focus to the child (Alt-nudge + `AttachThreadInput` + `SetFocus`).
  When it works you type directly into scrcpy; when a given GPU/RDP session
  won't cooperate, the keyboard bar above still types. (The embed + child focus
  routing were validated with a cross-process test harness; end-to-end
  synthesised keystrokes depend on window foreground, which only a real click
  provides — hence the always-available bar.)
- **De-cluttered mirror toolbar.** Down from ~13 wrapping buttons to a clean
  row: **▶ Mirror · 🖥 Live View · ■ Stop · 🔴 Record · 📸 Screenshot · Display ·
  ⚙ Options · ⋯ More**. Camera, Mirror-all-displays, Re-scan, Type-a-block and
  Max-view moved into the **⋯ More** menu.

## 1.1.3

UI revamp for the mirror options and the Control + Mirror view.

- **⚙ Options is now a real popover panel, not a tick-mark menu.** Grouped,
  properly themed controls — Output checkboxes (audio / compatibility /
  software rendering / embed) each with a one-line hint, a **Keyboard** radio
  group (Standard SDK · UHID) and a **Camera source** radio pair (Back · Front)
  — replacing the cramped checkable menu whose tiny ticks and stay-open hack
  read as broken. Toggle as many options as you like; the popover stays open
  until you click outside or hit Done.
- **Control + Mirror got a proper layout:** the screen and the controls now sit
  in two titled cards (📱 Screen · 🎛 Controls) around a **visible, grabbable
  splitter handle** that highlights on hover — the old invisible 1-px seam made
  the divider undiscoverable. The controls column has a compact variant so the
  mirror keeps most of the width (cards reflow to a single column).
- Theme: radio buttons are now properly styled (accent dot, hover ring) and all
  splitters app-wide use the new pill handles.

## 1.1.2

Field fixes from real infotainment testing: typing in the mirror now behaves
exactly like plain scrcpy, and the embedded mirror is finally first-class.

- **Typing works like native scrcpy again.** TurboADB auto-selected the UHID
  keyboard over RDP — but most IVI/head-unit kernels have no uhid support, so
  keys silently went nowhere while plain scrcpy (which defaults to SDK
  injection) typed fine. The default is now **Standard (SDK) — identical to
  running scrcpy by hand** — with UHID as an explicit opt-in radio under
  ⚙ Options → **Keyboard mode**, including an honest warning when chosen.
- **The embedded mirror can now hold the keyboard.** The window is adopted as a
  real Win32 child (`WS_CHILD` style conversion, frame-change applied) instead
  of a reparented top-level popup that Windows could never give keyboard focus
  to — the reason typing worked in a separate scrcpy window but not embedded.
  Focus is handed to the mirror the moment it embeds (via `AttachThreadInput` +
  `SetFocus`, the standard cross-process pattern), when you return to the tab,
  when you click the container — and a slim **“⌨ Type in mirror”** bar appears
  above the embedded view for one-click keyboard focus whenever another panel
  has taken it.
- **Embedding is honoured over Remote Desktop.** It used to be silently disabled
  whenever software rendering was on, so “Embed in this tab” appeared to do
  nothing at all on RDP setups.
- **Control + Mirror view embeds by default** — the side-by-side layout is the
  whole point there; a separate floating window defeated it. The mirror and the
  controls now genuinely live next to each other, with the focus bar keeping
  typing unambiguous between the two panes.

## 1.1.1

The **1.1 feature release** — the work that landed across 1.0.15–1.0.19,
promoted to a stable minor, plus the CI/packaging fixes that make it build
cleanly from source on every supported Python. Detailed per-patch notes remain
below.

**Devices & connectivity**
- **Wi-Fi device discovery** on the LAN (`adb mdns services`) — Device / Connect
  menu, `turboadb discover`, and `turboadb.mdns_devices()`.
- **One-click go-wireless** (USB → Wi-Fi): reads the device IP, `adb tcpip`,
  reconnects — then the cable can be unplugged. `turboadb wireless` /
  `handler.go_wireless()`.
- **Run a command on ALL connected devices** at once from the GUI.

**Diagnostics**
- **Device health snapshot** (battery / temperature / memory / CPU / uptime) —
  the ❤ Health button, `turboadb health`, `handler.health()`.
- **Bugreport capture** and a one-click **logcat crash preset** (crash buffer,
  Error level, FATAL/ANR highlighting); the live filter re-filters what's already
  on screen.
- **Logcat "Live only" by default** — no more flood of the device's cached
  backlog when you press Start; pick how much history you want.

**Automotive / IVI**
- Apps tab lists **all apps** on automotive builds (not just third-party), with
  extra launch fallbacks that reach in-house/system apps that have no launcher
  activity.
- Wi-Fi / Bluetooth / airplane toggles use the modern `cmd` interfaces on
  Android 12+ and report an **honest "permission-denied"** when a locked-down
  head unit refuses, instead of a fake "ok".

**Mirroring & remote**
- **Smoother, sharper Live View** (adaptive frame rate, decode + scale off the UI
  thread, cached capture method) and **better scrcpy over RDP** (1280 px / 8 Mbps,
  linear SDL scaling, no resize thrash).
- **Remote-deploy credentials remembered** (user in settings, password in the OS
  vault) with a blocking, summarised deploy popup and bounded WinRM timeouts;
  optional WinRM-over-HTTPS.

**Files, targets, webcam**
- Drag-and-drop upload in the Files tab (off the UI thread); **export / import**
  saved targets; sidebar no longer repeats an auto-named target.

**Quality & packaging**
- On-demand adb/scrcpy downloads are **SHA-256 + CRC verified**, ETag-cached
  (no more GitHub rate-limit false "up to date"), with a `.old` rollback copy and
  a reliable, atomic in-place update.
- A real **pytest suite** with a fake-adb harness, **GitHub Actions CI**
  (Windows + Linux, Python 3.8–3.13) with ruff lint and a build check, a tagged
  **release** workflow, and a **concurrency-controlled Pages** deploy.
- Ships type hints (`py.typed`); portable `license` metadata so source installs
  work on Python 3.8.

## 1.0.19

- **Packaging fix: installs from source on Python 3.8 again.** `pyproject.toml`
  used the modern SPDX `license = "MIT"` string, which only newer setuptools
  (≥77, unavailable on Python 3.8) accepts — so an editable/source build on 3.8
  (and the 3.8 CI job) failed with *"`project.license` must be valid exactly by
  one definition"*. Reverted to the universal `license = { text = "MIT" }` table
  form (+ the MIT classifier). The prebuilt wheels were unaffected; this only
  matters when building from the sdist. Added a test that validates the
  packaging metadata so it can't regress.

## 1.0.18

A deep-review pass hardening the 1.0.17 changes, focused on the remote/RDP and
IVI paths.

- **Live View no longer re-probes screencap every frame.** The screen-capture
  method that works is now remembered and reused, so on a device that needs the
  file-based fallback, each frame does one capture instead of two failed probes
  plus a file write/read/delete — a big load drop now that Live View runs at up
  to 10 fps.
- **Fixed a Live View crash risk** when stopping over a slow link: a still-running
  capture thread is now parked until it exits instead of having its reference
  dropped mid-run (which could hard-crash Qt with "QThread destroyed while
  running"). Same safe teardown when the tab/app closes.
- **Fixed a 64-bit handle bug** in the embedded-mirror resize: `GetWindowRect`
  was called without an argument prototype, which could truncate the window
  handle on 64-bit Windows; it's now declared correctly.
- **Remote deploy can't hang forever.** WinRM now uses bounded read/operation
  timeouts (120 s), so an unreachable or wedged host fails in a known time
  instead of blocking the modal deploy popup indefinitely.

## 1.0.17

- **Remote-deploy credentials are remembered.** The ADB Server deploy dialog no
  longer asks for the admin login every single time: the user is kept in
  settings and the **password in the OS credential vault** (Windows Credential
  Manager, like the webcam password) and both are pre-filled. A **Remember**
  checkbox controls it — untick to forget the stored credentials.
- **Deploying ‘serve’ now shows a blocking progress popup** with live per-host
  status, and finishes with a summary (which hosts succeeded / failed) instead
  of silently logging in the background while nothing visible happened.
- **Live View is much smoother and sharper.** The frame rate is now adaptive —
  it streams as fast as the link allows (up to 10 fps) instead of a hard 2 fps —
  and the expensive PNG decode + smooth scaling moved **off the UI thread**, so
  the app no longer stutters under the stream. Frames are smooth-downscaled once
  from the native screenshot, keeping the picture crisp. Tap/swipe mapping stays
  exact.
- **Better scrcpy quality over Remote Desktop.** The software-render caps went
  from 1024 px / 4 Mbps to **1280 px / 8 Mbps**, SDL now uses **linear
  filtering** when scaling the frame to the window (the old nearest-neighbour is
  what looked jagged/blocky), and the embedded mirror no longer forces a window
  resize twice a second (a steady stutter source). A tip in the log suggests
  disabling audio forwarding over RDP for extra smoothness.
- **Saved targets no longer show their name twice** — auto-named targets (name =
  address/serial) rendered as "192.168.1.7:5555 · 192.168.1.7:5555"; the label
  now appears once.
- **The Apps tab is finally useful on IVI / automotive builds:** on an
  automotive device it now lists **all** apps by default (nearly everything
  there is a preinstalled system app, so the old third-party-only default showed
  a near-empty list). Starting an app gained two extra fallbacks that reach
  in-house/system apps with **no launcher activity** (resolve without the
  LAUNCHER category, then the package's first MAIN activity via
  `cmd package query-activities`).
- **Connectivity toggles work on modern / automotive Android:** Wi-Fi falls back
  to `cmd wifi set-wifi-enabled` (the classic `svc wifi` was removed in
  Android 12+), Bluetooth to `cmd bluetooth_manager`, and airplane mode to the
  settings key + broadcast. When *every* method is refused (locked-down IVI),
  the log now says so honestly instead of reporting a fake "ok".

## 1.0.16

New capabilities and a proper test/CI foundation — all additive, with the
existing behavior unchanged.

**New features**

- **Find Wi-Fi devices automatically.** Device menu (and the Connect ▾ menu) →
  **Discover Wi-Fi devices** uses `adb mdns services` to list Android 11+
  Wireless-debugging devices on the LAN and offers to connect + save them. Also
  `turboadb discover` on the CLI and `turboadb.mdns_devices()` in the library.
- **One-click go wireless.** On a USB device: Root/Mount ▾ → **Go wireless
  (USB → Wi-Fi)** reads the device's IP, runs `adb tcpip`, and connects — then
  the cable can be unplugged. CLI: `turboadb wireless`; library:
  `handler.go_wireless()`.
- **Run a command on ALL devices.** Device menu → **Run a command on all
  devices** streams one `adb shell` command across every connected device — handy
  for a bench of head units.
- **Device health snapshot.** A new **❤ Health** button per device (and
  `turboadb health` / `handler.health()`): battery %, temperature, memory, CPU
  load and uptime in one view.
- **Bugreport capture.** Root/Mount ▾ → **Capture bugreport** and
  `turboadb bugreport` save a full `adb bugreport` zip.
- **Logcat crash preset.** A **Crashes** button sets the crash buffer + Error
  level + FATAL/ANR highlighting in one click. The live regex filter now also
  re-filters what's **already on screen**, not just new lines.
- **Files: drag-and-drop upload.** Drag files/folders from your file manager onto
  the Files list to upload them to the current directory.
- **Export / Import saved targets** (File menu) — share bench configs as JSON.
- **WinRM over HTTPS (5986)** checkbox in the remote-deploy dialog.
- Optional **shell tab-completion** for the CLI (`pip install "turboadb[completion]"`).

**Reliability / correctness**

- scrcpy downloads are **SHA-256 verified** against the release's published sums,
  and every downloaded zip is CRC-checked before install — a corrupt or truncated
  download fails cleanly instead of installing garbage.
- The scrcpy GitHub version check is now **ETag-cached**, so repeated checks stop
  tripping GitHub's unauthenticated rate limit (which had surfaced as spurious
  "couldn't check"). The launch update check against PyPI is cached to once/day.
- The previous platform-tools/scrcpy is kept as a `.old` folder after an update —
  a one-step offline rollback if a new release misbehaves.
- The tool-download progress dialog now names the current stage ("adb (1/2)…",
  "scrcpy (2/2)…") instead of the bar appearing to jump backwards.
- Hotspot enable uses a **random** password instead of a hardcoded one.
- Saved targets keep a **stable position** when edited (no more jumping to the
  bottom of the sidebar).
- `server_is_shared()` now genuinely tests the all-interfaces binding.
- A rotating debug log at `~/.turboadb/turboadb.log`, and background-thread
  crashes are captured to `crash.log` too.

**Project infrastructure**

- A real **pytest suite** (`tests/`) with a fake-adb harness that exercises the
  actual arg-building/parsing/safe-mode code paths — plus tests for the tool
  update/swap/zip-slip machinery. **GitHub Actions CI** runs it on Windows +
  Linux across Python 3.8–3.13, with ruff lint and a build check. A tagged
  **release workflow** builds and attaches the Windows GUI exe.
- `py.typed` marker (the library now ships its type hints), Python 3.8–3.13
  classifiers, and a `[test]` / `[completion]` extra.

## 1.0.15

- **Logcat no longer floods 100,000s of cached lines the moment you press Start.**
  Plain `adb logcat` dumps the device's ENTIRE in-memory log buffer before
  following live — that backlog (easily 500k old lines in seconds) is what looked
  like a runaway stream. The Logcat tab has a new **History** selector, defaulting
  to **Live only** (`-T 1`): you get *actual new logs from now*, with "Last
  1,000 / 10,000 / Full buffer" available when you do want the cached history.
  Also: the library gained `logcat(tail=N)` and the CLI `turboadb logcat --tail N`,
  and **Pause no longer throws away** the lines that arrived while paused.
- **"Upgrade adb/scrcpy" now actually updates — every time.** Three bugs stacked up
  to make the update silently do nothing sometimes:
  1. The new platform-tools were extracted **over a running adb server**, whose
     locked `adb.exe` made the (error-suppressed) delete fail silently. The server
     is now stopped first and the new copy is staged and **swapped in atomically**
     (with a loud, actionable error if a file really is still locked).
  2. A failed download was **stamped as done** anyway, so it was never retried.
     The stamp is now written only when nothing failed.
  3. A failed *version check* (no network, GitHub rate limit) was reported as
     **"already up to date"**. It now says clearly that the check couldn't run.
  Plus: versions are compared numerically (no pointless re-downloads on formatting
  differences, never a downgrade), the **managed** copy is what gets checked,
  the GUI pauses its 3-second device poll during the replace (it was restarting —
  and re-locking — the server mid-swap), and a warning is shown when a custom
  `adb path` / `TURBOADB_ADB` overrides the freshly downloaded adb.
- **Settings no longer wipe each other.** Pressing OK in Settings used to reset
  everything the dialog doesn't show — recent hosts, ribbon density, the remembered
  webcam login. Unrelated keys are now preserved.
- The two dead Startup settings now work: the **launch update check** (notify-only
  log line; installing still only happens via the 🔄 Upgrade button) and the
  **shortcut self-healing** opt-out.
- **Files tab no longer freezes the window** — listing, mkdir, rename and delete
  run off the UI thread (over a remote adb server they could block for 15+ s).
  Same for the device scans in the target-edit dialog.
- **Stability:** closing a tab (or the app) while a connect/scan/action thread is
  still running no longer risks a hard crash ("QThread destroyed while running");
  shell teardown no longer burns a 700 ms timeout per tab; "Share this PC's
  devices" no longer races the device poll for port 5037.
- **Honest results:** a recording that had to be force-stopped now warns it may be
  truncated; a webcam recording that saved 0 bytes is reported as failed instead
  of "saved"; `turboadb upgrade-tools` exits non-zero when the check couldn't run;
  the self-update dialog now surfaces adb/scrcpy refresh failures instead of
  showing the old versions as if they were fresh.
- Fixed `turboadb shell -- <command>` sending a literal `--` to the device shell
  (same for `text` / `search` / `send-sms`).
- Hardening: zip extraction sanitizes archive paths (zip-slip); the admin-share
  password for the remote webcam is passed via stdin instead of the command line;
  PowerShell snippets escape quotes (shortcut creation broke for names/paths with
  an apostrophe); stale scrollback temp files from crashed sessions are cleaned up
  at launch; `_toggle_max` ("⛶ Max view") restores only the docks it hid.
- Exports: `stop_shared_server`, `install_serve_task`, `uninstall_serve_task`,
  `open_firewall`, `is_local_host` are importable from `turboadb` now.

## 1.0.14

- **Remote webcam now actually connects.** The remote ffmpeg was launched as a child
  of the WinRM session, so it was killed the instant the call returned — nothing was
  listening, hence "connection actively refused". It's now spawned **detached** (via
  WMI `Win32_Process.Create`) so it survives, with `listen_timeout` and a kill of any
  stale ffmpeg holding the port/camera first. The connect window is longer (camera
  init takes a moment), and if it still can't connect the error now includes **what
  ffmpeg actually reported** (camera in use, privacy, etc.) instead of just "refused".

## 1.0.13

- **Remote webcam: ffmpeg is now *pushed* to the remote (works with no internet
  there).** Instead of only having the remote download it, TurboADB copies your local
  `ffmpeg.exe` to the remote over its admin share (`\\host\C$`) — fast on a LAN and
  the reliable equivalent of TurboSSH's SFTP push — then falls back to a remote
  download, then a clear manual-drop message. This fixes "ffmpeg wasn't found on the
  remote" on locked-down lab machines.
- **Compact / standard ribbon, like TurboSSH.** A new **🗜** ribbon button (and
  **View → Toggle compact / standard ribbon**) switches between icons-only (compact,
  the default — fits without maximizing) and **icons + text** (standard, readable).
  The choice is remembered.

## 1.0.12

- **The Remote-webcam password is now remembered too — in the OS credential vault.**
  Like TurboSSH, the host / user / domain go in settings and the **password is stored
  securely via `keyring`** (Windows Credential Manager), never in `settings.json`.
  It's pre-filled next time so the whole remote connection is one click.

## 1.0.11

- **Remote webcam now provisions ffmpeg by itself.** If the remote machine has no
  ffmpeg, it **downloads it there** (one-time, into `%USERPROFILE%\.turboadb\ffmpeg`)
  over WinRM — the WinRM-friendly equivalent of TurboSSH's SFTP push — instead of
  just failing with “ffmpeg wasn't found”. Falls back to a clear message (drop
  `ffmpeg.exe` over RDP) if the remote can't reach the internet.
- **Remote connection is remembered.** The RDP host / user / domain are saved after
  a successful scan and pre-filled next time (the password is never stored).

## 1.0.10

- **The Webcam opens right away — no device needed.** It's now a standalone tab you
  open from the ribbon **📹 Webcam** button or **View → Open webcam (host camera)**,
  instead of only being reachable as a sub-tab after a device is connected. (The
  per-device Webcam sub-tab, handy beside the mirror, stays as well.)

## 1.0.9

- **Ribbon no longer overflows before you maximize.** The toolbar is now tight
  (icon-only device shortcuts with tooltips; only Connect / ADB Server keep
  labels), and the global actions — **theme · settings · help · exit** — are grouped
  at the far right and stay visible at normal window sizes instead of hiding in the
  “»” overflow until maximized.
- Webcam: the horizontal-flip toggle is renamed **Flip** (was “Mirror”, which
  clashed with scrcpy screen mirroring), the remote “diagnosing…” status no longer
  flashes “Stopped”, and remote camera names with quotes are escaped safely.

## 1.0.8

- **Webcam now has a Remote source — view a camera on another Windows / RDP
  machine, no SSH.** Pick **Source → Remote**, enter the host + admin login, and
  TurboADB uses the same WinRM/NTLM path as `deploy-serve` to launch ffmpeg there
  and stream its camera back over a direct TCP socket. (Local — which already
  covers running TurboADB inside an RDP session — stays the default.) Clear
  diagnostics when a remote camera has no video.
- **Settings is now a proper preferences window** — a sidebar with focused pages
  (Appearance · Tools · scrcpy · Logcat · Startup) instead of one long form, with
  an ffmpeg-path field and a launch-time auto-update toggle.
- **Dropdown arrows fixed.** Combo-boxes were drawing a tiny “dot” (Qt can't render
  a CSS border-triangle for a subcontrol) — they now show a real chevron, app-wide.

## 1.0.7

- **New “📹 Webcam” tab — view a host webcam, locally and over RDP.** Point a USB /
  laptop camera at the physical head unit or bench and watch it *beside* the scrcpy
  mirror. Because it captures via local DirectShow, it also works when TurboADB runs
  **inside an RDP session** — it sees whatever camera that session exposes (e.g. a
  redirected USB cam). Scan cameras, pick quality/fps, **snapshot**, **record**
  (re-encoded to a clean H.264 MP4), **pause**, **rotate** and **mirror/flip**, with
  Fill/Fit/Stretch view modes and a live fps readout. ffmpeg is fetched once
  (~160 MB, cached under `~/.turboadb/ffmpeg`) or you can point Settings → **ffmpeg
  path** at your own. When no camera shows up, it explains the usual causes (RDP
  camera redirection, Windows camera privacy, or the device being in use).

## 1.0.6

- **Nothing auto-starts on connect anymore.** The Mirror tab now loads the
  device's display list **lazily** — only the first time you actually open it —
  instead of on connect. Opening a device no longer kicks off any scrcpy/adb
  activity in the background.
- **New “🛑 Stop sharing & remove auto-start”** (ADB Server ▾ menu). One click
  stops sharing this PC's devices and removes *both* auto-start vectors — the
  login launcher **and** the SYSTEM startup task — returning adb to local-only.
- **One-click dark/light toggle** in the ribbon (🌙/☀). The glyph always shows
  the theme you'll switch to; applies live to the whole app.
- **Logcat keyword highlighting.** A new *highlight* box marks matches in-line
  (case-insensitive regex, e.g. `error|anr|crash`) **without** hiding the rest —
  the Level colours still apply, matches just pop. The fast single-insert path is
  kept for non-matching lines so a flood stays smooth.
- **Mirror the device CAMERA** (📷 Camera) instead of the screen — a live
  webcam-style view, front or back (chosen under ⚙ Options). Needs scrcpy 2.2+ on
  the host and Android 12+ on the device.

## 1.0.5

- **Tab labels no longer truncate.** The emoji now renders as a real tab *icon*
  with plain text (inline emoji in a styled tab label throws off Qt's width
  calculation). Fixed on both the device tabs and the inner sub-tabs.
- **New “🎮 Control + Mirror” view** — a side-by-side sub-tab with the device
  screen on the left and the full controls panel on the right, so you can watch
  and tap/press at the same time without switching tabs.

## 1.0.4

- **Screen recording: no more black opening frame.** Recording now prefers
  `scrcpy --record` via an off-screen window — it muxes the H.264 stream from the
  first real frame (no encoder warm-up black frame, no 3-min cap, sharp), and is
  closed politely so the mp4 is finalized. Falls back to device-side
  `screenrecord` for a genuinely remote adb server, and auto-switches to it if the
  scrcpy recorder fails to start.

## 1.0.3

- **Recording quality + length.** Explicit high bitrate at native resolution
  (was soft/low), and a single device-side clip now auto-continues into the next
  part past Android’s ~3-minute `screenrecord` cap instead of just stopping.
- **Displays auto-load on connect** into a dropdown that no longer truncates and
  remembers your selection.
- **“▦ Mirror all”** — mirror every display at once, each in its own window (IVI
  cluster + centre + passenger).
- Tab labels set to not elide.

## 1.0.2

- **Detailed usage docs** — the README now documents every feature three ways
  (GUI · CLI · Python), and the website gained a matching **Guide** page.

## 1.0.1

- Fixed the PyPI logo (absolute image URL), set the author to **Naveen Daniel
  Kennedy**, and added Website / Source / Changelog / Bug-tracker links.

## 1.0.0

First stable release. TurboADB has been in daily use against phones and Android
Automotive head units throughout the 0.9.x series; 1.0.0 marks the API and CLI as
stable and rounds out the feature set.

### Highlights

- **One engine, three front-ends.** Everything the GUI does is available from the
  CLI (65 commands) and the Python API. Full parity — audited, not assumed.
- **Interactive shell** with history, tab-completion, columnised `ls`, and a
  **Stop** that reliably kills a runaway command (e.g. `logcat`) even with no PTY
  and over a remote adb server.
- **Logcat & shell never lose data.** Output is archived to disk as it streams, so
  a Save writes the *complete* log even when the on-screen view drops lines to
  stay responsive under a flood — verified at 1,000,000+ lines without the UI
  freezing.
- **Remote devices.** Drive devices on another machine's adb server
  (`--adb-host`), and **share** this PC's devices with `serve --startup-task`
  (shared server + firewall + headless SYSTEM startup task).
- **Deploy `serve` to remote Windows hosts over WinRM** — from the GUI **ADB
  Server** button, `turboadb deploy-serve`, or `remote_deploy.deploy_serve()`.
  Uses pywinrm/NTLM so domain credentials work over plain WinRM, with a pre-flight
  Test.
- **Screen mirroring (scrcpy)** in a window or embedded, with an IVI compatibility
  mode and remote-tunnel handling; **screenshots** and **screen recording** that
  work over RDP.
- **Device controls**: system keys, media, Wi-Fi/BT/airplane/hotspot, screen
  on/off, brightness, app launchers, on-screen keyboard.
- **Telephony**: dial, call, answer/end, call log, SMS.
- **Root/mount**: root/unroot, remount, mount-rw, disable/enable verity (with the
  required reboot handled).
- **Auto-update** from the GUI Upgrade button or `turboadb self-update` — updates
  TurboADB, refreshes adb/scrcpy, and restarts.
- **Bundled tools**: `adb` and `scrcpy` are downloaded into `~/.turboadb/tools` on
  first run; nothing to install by hand.
- **GUI niceties**: dark/light themes tuned for readability, a leveled and
  filterable log dock (the noisy `adb` trace is hidden by default), a responsive
  controls grid, desktop + Start-menu shortcuts, and a Save dialog with
  Open file / Open folder.

### Notes

- Windows is the primary GUI target (bundled `.exe`); the CLI and Python API are
  cross-platform. The GUI also runs from source via `pip install "turboadb[gui]"`.
- The remote-deploy feature needs WinRM enabled on each target
  (`Enable-PSRemoting -Force`), the account a local admin, and Python + turboadb
  installed there.
