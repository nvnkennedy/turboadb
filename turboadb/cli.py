# PYTHON_ARGCOMPLETE_OK
"""
TurboADB command-line interface (fully argument-driven).

    turboadb devices
    turboadb info        [-s SERIAL]
    turboadb shell       [-s SERIAL] -- getprop ro.build.version.release
    turboadb logcat      [-s SERIAL] --tag ActivityManager --match "ANR|FATAL" --save boot.log
    turboadb push        [-s SERIAL] local.apk /data/local/tmp/app.apk
    turboadb pull        [-s SERIAL] /sdcard/log.txt log.txt
    turboadb install     [-s SERIAL] app.apk --grant
    turboadb uninstall   [-s SERIAL] com.example.app
    turboadb packages    [-s SERIAL] --third-party
    turboadb screenshot  [-s SERIAL] shot.png
    turboadb record      [-s SERIAL] clip.mp4 --time-limit 20
    turboadb forward     [-s SERIAL] tcp:9222 localabstract:chrome_devtools_remote
    turboadb reverse     [-s SERIAL] tcp:8000 tcp:8000
    turboadb scrcpy      [-s SERIAL]                     # scrcpy's own defaults
    turboadb scrcpy      [-s SERIAL] --automotive-audio
    turboadb audio       [-s SERIAL] --out drive.wav --json
    turboadb update      [adb|scrcpy|all]
    turboadb version     [adb|scrcpy|turboadb]
    turboadb tools status
    turboadb connect     192.168.1.50:5555
    turboadb devices     --adb-host 192.168.1.20    # devices on ANOTHER PC's adb server
    turboadb tcpip       [-s SERIAL] 5555
    turboadb pair        192.168.1.50:37123 482913
    turboadb reboot      [-s SERIAL] [recovery|bootloader|sideload]
    turboadb doctor

Network targets: pass ``-s host:port`` (or use ``connect`` first). USB: omit
``-s`` for the only device, or pass its serial. The shared flags (``-s``,
``--adb-path``, ``--scrcpy-path``, ``--adb-host``, ``--adb-port``,
``--timeout``, ``--json``) work before or after the subcommand — but before
the words of ``shell``, ``adb``, ``text``, ``search`` and ``send-sms``, which
take everything after their first word as it is.

The setup commands (``doctor``, ``fetch-tools``, ``upgrade-tools``, ``update``,
``version``, ``tools``, ``self-update``, ``shortcut``, ``gui`` and
``deploy-serve``) drive no device, so
of the shared flags they take only ``--json`` (also before or after the name).
"""

from __future__ import annotations

import os
import sys
import json
import logging
import argparse
import subprocess

from .config import ADBConfig, ScrcpyOptions, parse_host_port, user_path
from .core import ADBHandler
from .devices import list_devices
from .results import CommandResult, TransferResult, StreamResult
from .exceptions import ADBError, ADBNotFoundError, ADBTimeoutError
from .tools import (
    NO_WINDOW,
    POWERSHELL,
    _on_path,
    adb_available,
    scrcpy_available,
    windowless_python,
    windows_program,
)

DOCS_URL = "https://nvnkennedy.github.io/turboadb/"


# --------------------------------------------------------------------------- #
# console-script helpers (entry points)
# --------------------------------------------------------------------------- #
def _here() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _icon_path() -> str:
    return os.path.join(_here(), "assets", "icon.ico")


def _gui_exe_path() -> str:
    """The Windows GUI executable bundled in the wheel by scripts/release.py."""
    return os.path.join(_here(), "bin", "turboadb-gui.exe")


def _prewarm_gui_adb_server() -> None:
    """Start the GUI's managed ADB daemon before importing PyQt.

    The Windows daemon's first USB scan is the only expensive part of a cold
    launch.  Starting it here overlaps that scan with PyQt import and window
    construction.  This is the same once-per-process start ``gui.app`` makes
    for the other entry points (:func:`gui.adb_path.prewarm_adb_server`), so
    exactly one pre-warm runs whichever way the GUI was launched.
    """
    try:
        from .gui.adb_path import prewarm_adb_server  # dependency-free (no PyQt import)

        prewarm_adb_server()
    except Exception:
        # The GUI shows an actionable tool/server error after it has a window.
        # This early start is strictly a launch-latency optimisation.
        pass


def open_docs(argv=None) -> int:
    """`turboadb-docs`: open the rendered docs, falling back to the bundled README."""
    import webbrowser
    from pathlib import Path

    try:
        if webbrowser.open(DOCS_URL):
            print(f"Opened docs: {DOCS_URL}")
            return 0
    except Exception:
        pass
    readme = os.path.join(_here(), "README.md")
    if os.path.exists(readme):
        # a proper file URI (drive letter, backslashes, spaces encoded)
        webbrowser.open(Path(readme).resolve().as_uri())
        print(f"Opened bundled README: {readme}")
    else:
        print(f"Docs: {DOCS_URL}")
    return 0


def _resolve_gui_target(build: bool = True):
    """The best way to launch the GUI from a shortcut, always from the CURRENT
    environment: the frozen exe itself (or the ``turboadb-gui`` that started
    it, see :func:`_started_by`), this environment's TurboADB.exe
    (:mod:`launcher`, with PyQt5 only; *build* False takes it only when it is
    ready, for the UI thread), the windowless ``turboadb-gui`` launcher
    installed next to this interpreter, else ``pythonw -m turboadb gui``. (A
    ``turboadb-gui`` merely found on PATH may belong to another environment.)"""
    if getattr(sys, "frozen", False):
        # running the bundled one-file exe: what the user launched is the
        # stable launcher (NOT the ephemeral _MEIPASS copy): turboadb-gui when
        # that started the exe from its copy, else the exe itself
        return _started_by() or (sys.executable, "", os.path.dirname(sys.executable))
    from . import launcher

    # TurboADB.exe runs the GUI of this Python: without PyQt5 it opens nothing,
    # and turboadb-gui starts the wheel's executable
    branded = launcher.gui_command(build=build) if launcher.has_qt() else None
    if branded:
        exe, args, folder = branded
        return exe, subprocess.list2cmdline(args), folder
    return _installed_gui_target()


def _installed_gui_target():
    """``turboadb-gui`` beside this interpreter, else ``pythonw -m turboadb
    gui``, as ``(program, arguments, folder)``."""
    pydir = os.path.dirname(sys.executable)
    for base in (os.path.join(pydir, "Scripts"), pydir):
        cand = os.path.join(base, "turboadb-gui.exe")
        if os.path.exists(cand):
            return cand, "", base
    exe = windowless_python()
    return exe, "-m turboadb gui", os.path.dirname(exe)


# launch_gui names what started the wheel's executable here, for that exe
_STARTED_BY = "TURBOADB_GUI_STARTED_BY"


def _started_by():
    """``(program, arguments, folder)`` of the ``turboadb-gui`` that started
    this one-file exe from a pip install without PyQt5, or None when the exe
    was started as itself.

    The exe then runs from a copy that the next upgrade replaces and deletes
    (:func:`_staged_exe`): shortcuts and pins that pointed at it kept starting
    the old version, and then nothing. What is said of another exe (the
    variable reaches every process the app starts) does not count."""
    try:
        exe, target, args, folder = json.loads(os.environ.get(_STARTED_BY, ""))
        if all(isinstance(value, str) for value in (exe, target, args, folder)) \
                and os.path.samefile(exe, sys.executable) and os.path.isfile(target):
            return target, args, folder
    except (TypeError, ValueError, OSError):
        pass
    return None


def _no_gui() -> str | None:
    """Why nothing starts the GUI in this Python, so a shortcut would open
    nothing; None when it has PyQt5, is the one-file exe, or (on Windows)
    the wheel brought its executable."""
    from . import launcher

    if getattr(sys, "frozen", False) or launcher.has_qt():
        return None
    if os.name == "nt" and os.path.isfile(_gui_exe_path()):
        return None
    return ('the GUI needs PyQt5 in this Python, so a shortcut would open nothing. '
            'Install it with:  pip install "turboadb[gui]"')


_SHORTCUT_DESCRIPTION = "TurboADB - Android ADB + scrcpy toolkit"


def _shortcut_icon() -> str:
    """The icon of the taskbar's current mode, from a lasting copy (a pip
    upgrade or the one-file exe's temp folder would pull the package's own)."""
    try:
        from . import winshell

        return winshell.icon_file()
    except Exception:
        return _icon_path()


def _write_shortcut(folder_expr: str, name: str, folder: str | None = None) -> bool:
    """Create ``<folder>/<name>.lnk`` pointing at the GUI, with our icon and
    TurboADB's app ID (so a pin made of it groups with the running window).
    Written through COM into *folder*; PowerShell is the fallback, with
    *folder_expr* a PowerShell expression yielding the target directory
    (e.g. ``[Environment]::GetFolderPath('Desktop')``). Nothing is written
    where nothing starts the GUI (:func:`_no_gui`)."""
    if os.name != "nt" or _no_gui():
        return False
    target, args, workdir = _resolve_gui_target()
    icon = _shortcut_icon()
    if folder:
        from . import winshell

        try:
            os.makedirs(folder, exist_ok=True)
        except OSError:
            pass
        path = os.path.join(folder, f"{name}.lnk")
        if winshell.write_shortcut(path, target, args, workdir, icon, _SHORTCUT_DESCRIPTION):
            return True

    # The values travel in the environment, never in the script: PowerShell
    # ends a quoted string at an apostrophe and at a typographic quote alike
    # (C:\Users\O’Brien), so a path broke the script, or ran as part of it.
    values = {
        "NAME": name, "TARGET": target, "ARGS": args, "WORKDIR": workdir,
        "ICON": icon if os.path.exists(icon) else "", "DESCRIPTION": _SHORTCUT_DESCRIPTION,
    }
    env = dict(os.environ)
    env.update({f"TURBOADB_LNK_{key}": str(value) for key, value in values.items() if value})
    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$dir = {folder_expr}; "
        "if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }; "
        "$lnk = $ws.CreateShortcut([IO.Path]::Combine($dir, $env:TURBOADB_LNK_NAME + '.lnk')); "
        "$lnk.TargetPath = $env:TURBOADB_LNK_TARGET; "
        + ("$lnk.Arguments = $env:TURBOADB_LNK_ARGS; " if values["ARGS"] else "")
        + "$lnk.WorkingDirectory = $env:TURBOADB_LNK_WORKDIR; "
        + ("$lnk.IconLocation = $env:TURBOADB_LNK_ICON; " if values["ICON"] else "")
        + "$lnk.Description = $env:TURBOADB_LNK_DESCRIPTION; "
        "$lnk.Save()"
    )
    try:
        # CREATE_NO_WINDOW: never flash a console window (this runs at every
        # launch, so without it two PowerShell consoles blink on screen)
        subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                ps,
            ],
            check=True,
            capture_output=True,
            timeout=30,
            creationflags=NO_WINDOW,
            env=env,
            # by its bare name, a powershell.exe in the current folder would be started
            executable=windows_program(POWERSHELL),
        )
        return True
    except Exception:
        return False


def create_desktop_shortcut(name: str = "TurboADB") -> bool:
    """Create/refresh a Desktop shortcut to the GUI (Windows only)."""
    return _write_shortcut("[Environment]::GetFolderPath('Desktop')", name, _desktop_folder())


def create_start_menu_shortcut(name: str = "TurboADB") -> bool:
    """Create/refresh a Start-menu (Programs) shortcut so the GUI shows up in the
    Start menu and Windows search."""
    return _write_shortcut("[Environment]::GetFolderPath('Programs')", name, _programs_folder())


def _windows_folder(csidl: int) -> str:
    """Resolve a Windows known folder by CSIDL (handles OneDrive-redirected
    Desktops), matching .NET's GetFolderPath so our existence-checks line up with
    where the shortcuts actually get written.

    Raises OSError when Windows can't say: an empty answer made the shortcut
    path relative, so its existence was checked in the current folder."""
    import ctypes

    buf = ctypes.create_unicode_buffer(260)
    hr = ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf)
    if hr != 0 or not buf.value:
        raise OSError(f"SHGetFolderPathW({csidl:#x}) failed (HRESULT {hr & 0xFFFFFFFF:#010x})")
    return buf.value


def _desktop_folder() -> str:
    try:
        return _windows_folder(0x10)  # CSIDL_DESKTOPDIRECTORY
    except Exception:
        return os.path.join(os.path.expanduser("~"), "Desktop")


def _programs_folder() -> str:
    try:
        return _windows_folder(0x02)  # CSIDL_PROGRAMS
    except Exception:
        appdata = os.environ.get("APPDATA", "")
        return os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs")


def _shortcut_paths(name: str = "TurboADB"):
    """The Desktop and Start-menu .lnk paths we manage (Windows only)."""
    if os.name != "nt":
        return []
    return [
        ("desktop", os.path.join(_desktop_folder(), f"{name}.lnk"), create_desktop_shortcut),
        ("start menu", os.path.join(_programs_folder(), f"{name}.lnk"), create_start_menu_shortcut),
    ]


def _shortcut_blocker() -> str | None:
    """Why this process must not write the shortcuts, or None.

    A shortcut starts the TurboADB installed in this Python (its turboadb-gui
    launcher, or ``pythonw -m turboadb gui`` from the interpreter's folder).
    When this process runs another copy — a source checkout started with
    ``python main.py`` while an older release is installed — a shortcut
    written now would start that other copy (or nothing), and every fix made
    in the checkout would look as if it did not work."""
    if getattr(sys, "frozen", False):
        return None  # the exe the user started is the launcher
    from . import update

    copy = update.running_copy()
    if copy["same"] is not False:
        return None
    root = os.path.dirname(copy["path"])
    if os.path.isfile(os.path.join(root, "pyproject.toml")):
        fix = f'install this copy with:  pip install -e "{root}"  and run: turboadb shortcut'
    else:
        fix = "install this copy with pip first"
    started = "would start that copy" if copy["installed_path"] else "could not start TurboADB"
    return f"{copy['note']}, so a shortcut {started}. To use this one, {fix}"


def _stale_shortcuts(existing):
    """Those of the *existing* ``(location, path, maker)`` shortcuts that start
    something else than this environment's GUI, lack TurboADB's app ID (a pin
    made of one showed beside the running window) or the icon of the
    taskbar's mode.  One that can't be read is left alone."""
    if not existing or os.name != "nt":
        return []
    from . import winshell

    read = [(item, winshell.read_shortcut(item[1])) for item in existing]
    read = [(item, info) for item, info in read if info]
    if not read:
        return []
    target, args, _folder = _resolve_gui_target()
    icon = _shortcut_icon()

    def norm(path):
        return os.path.normcase(os.path.abspath(path)) if path else ""

    return [item for item, info in read
            if norm(info["target"]) != norm(target) or (info["args"] or "").strip() != (args or "").strip()
            or info.get("app_id") != winshell.APP_ID or norm(info["icon"]) != norm(icon)]


def _revive_shortcuts(pins) -> list:
    """Point those of the taskbar *pins* and of the Desktop and Start-menu
    shortcuts that start a copy of the wheel's exe at what starts TurboADB
    here (:func:`winshell.revive_shortcuts`); returns the ones changed.

    Also with shortcut upkeep turned off in Settings, when nothing else
    rewrites them: the start that deletes the old copy left them opening
    nothing.  No shortcut is made that is not there."""
    from . import winshell

    paths = list(pins) + [path for _loc, path, _maker in _shortcut_paths()]
    return winshell.revive_shortcuts(paths, *_resolve_gui_target(build=False))


def ensure_shortcuts(name: str = "TurboADB", force: bool = False) -> dict:
    """Make sure the Desktop and Start-menu shortcuts exist. With *force* (the
    menu's refresh, and ``turboadb shortcut``) it re-creates them so they point
    at the right launcher again. It only REPORTS a location that was missing
    before or whose refresh failed, so an ordinary GUI launch logs nothing.
    Returns {location: ok_bool} for created/repaired or failed locations only.

    A shortcut that is there but out of date (it starts something else, lacks
    TurboADB's app ID or the taskbar mode's icon) is brought up to date
    quietly; an up-to-date one is never rewritten.

    Nothing is written while this process runs a different TurboADB than the
    one a shortcut starts (see :func:`_shortcut_blocker`): a launch then leaves
    the shortcuts alone quietly, and a forced refresh reports every location
    as failed."""
    out = {}
    paths = _shortcut_paths(name)
    wanted = [(loc, path, maker) for loc, path, maker in paths if force or not os.path.exists(path)]
    stale = [] if force else _stale_shortcuts([item for item in paths if os.path.exists(item[1])])
    if not wanted and not stale:
        return out
    if _shortcut_blocker() is not None:
        return {loc: False for loc, _path, _maker in wanted} if force else {}
    for _loc, _path, maker in stale:
        maker(name)
    for loc, path, maker in wanted:
        existed = os.path.exists(path)
        ok = maker(name)
        landed = os.path.exists(path)
        if not existed:
            out[loc] = bool(ok) and landed  # newly created (True) or failed (False)
        elif not (ok and landed):
            # was present but could not be refreshed (PowerShell refused, timed
            # out) or the refresh lost it: the old link may point anywhere
            out[loc] = False
    return out


def create_shortcut(argv=None) -> int:
    """`turboadb-shortcut`: (re)create the Desktop + Start-menu shortcuts."""
    if os.name != "nt":
        print("Shortcut creation is Windows-only.", file=sys.stderr)
        return 2
    res = ensure_shortcuts(force=True)
    # ensure_shortcuts only reports locations that were missing or failed, so an
    # empty result after refreshing existing shortcuts is success, not failure
    failed = [loc for loc, ok in res.items() if not ok]
    ready = [
        loc for loc, path, _maker in _shortcut_paths() if os.path.exists(path) and loc not in failed
    ]
    if ready and not failed:
        return _report(True, f"Created/refreshed the 'TurboADB' shortcut ({' and '.join(ready)}).", "")
    if not failed:
        return _report(False, "", "Could not create the shortcut.")
    reason = _shortcut_blocker()
    if reason:
        return _report(False, "", f"The shortcuts were not changed: {reason}.")
    reason = _no_gui()
    return _report(
        False, "",
        f"Could not create or refresh the 'TurboADB' shortcut in {' and '.join(failed)}"
        + (f" (the {' and '.join(ready)} one is fine)" if ready else "")
        + (f": {reason}" if reason else "."),
    )


def _same_bytes(a: str, b: str) -> bool:
    """Whether the files *a* and *b* hold the same bytes (False when either
    can't be read)."""
    try:
        if os.path.getsize(a) != os.path.getsize(b):
            return False
        with open(a, "rb") as fa, open(b, "rb") as fb:
            while True:
                x, y = fa.read(1 << 20), fb.read(1 << 20)
                if x != y:
                    return False
                if not x:
                    return True
    except OSError:
        return False


def _staged_exe(src: str) -> str:
    """Return a COPY of the bundled exe to actually run.

    A running .exe is locked by Windows, so running the installed one in place
    would make ``pip install --upgrade`` fail to replace it. The copy lives in
    ``~/.turboadb/gui``, which is this user's own: it used to go to the temp
    folder, where on some machines another account can leave a file under its
    name. A copy is run again only while it is the packaged exe byte for byte
    (a damaged one of the right size was kept for good). The name includes the
    version and size, so a new build lands in a new file instead of clashing
    with a copy that may still be running. The copies of earlier builds (tens
    of MB each) are deleted, except one that is still running."""
    import shutil

    try:
        from . import __version__ as ver
    except Exception:
        ver = "x"
    try:
        dst = user_path("gui", f"turboadb-gui-{ver}-{os.path.getsize(src)}.exe")
        if not _same_bytes(src, dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            new = f"{dst}.{os.getpid()}.new"  # the name that is run never holds half a copy
            try:
                shutil.copy2(src, new)
                try:
                    os.replace(new, dst)
                except OSError:
                    if not _same_bytes(src, dst):  # not the copy another start just made and runs
                        raise
            finally:
                try:
                    os.remove(new)
                except OSError:
                    pass
    except Exception:
        return src  # fall back to running in place
    _remove_stale_staged_exes(dst)
    return dst


def _remove_stale_staged_exes(keep: str) -> None:
    """Delete the copies :func:`_staged_exe` made of other builds (and those
    it never finished), in their folder and in the temp folder, where they
    went up to 3.1.0. Best effort: a copy that is still running is locked, and
    stays until next time."""
    import re
    import tempfile

    pattern = re.compile(r"turboadb-gui-[^-]+-\d+\.exe(\.\d+\.new)?", re.IGNORECASE)
    for folder in dict.fromkeys((os.path.dirname(keep), tempfile.gettempdir())):
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            path = os.path.join(folder, name)
            if not pattern.fullmatch(name) or os.path.normcase(path) == os.path.normcase(keep):
                continue
            try:
                os.remove(path)
            except OSError:
                pass


def _gui_arguments(args) -> list:
    """The embedding options of `turboadb gui`, as the GUI reads them."""
    out = []
    if getattr(args, "parent", None):
        out += ["--embed-into", str(args.parent)]
    if getattr(args, "api_port", None) is not None:
        out += ["--api-port", str(args.api_port)]
    if getattr(args, "handshake", None):
        out += ["--handshake-file", args.handshake]
    if getattr(args, "hide", None):
        out += ["--hide", ",".join(args.hide)]
    return out


def launch_gui(argv=None) -> int:
    """`turboadb-gui`: launch the PyQt5 app.

    Runs the GUI from the installed Python package when PyQt5 is available, so
    a pip upgrade always takes effect on the next launch.
    On Windows it runs as TurboADB.exe, a copy of this Python's pythonw.exe
    that Task Manager and the taskbar know as TurboADB (:mod:`launcher`).
    Without PyQt5 (e.g. a Python with no PyQt5 wheel) it starts the Windows
    executable bundled in the wheel, from a copy so upgrades never block."""
    args = list(argv) if argv is not None else sys.argv[1:]
    try:
        import PyQt5  # noqa: F401
    except ImportError:
        exe = _gui_exe_path()
        if os.name == "nt" and os.path.isfile(exe):
            staged = _staged_exe(exe)
            # its shortcuts and pins start what starts it here, not the copy (_started_by)
            env = dict(os.environ)
            env[_STARTED_BY] = json.dumps([staged] + list(_installed_gui_target()))
            return subprocess.call([staged] + args, env=env)
        print(
            "The GUI needs PyQt5 (or, on Windows, the executable bundled in the wheel). "
            'Install it with:  pip install "turboadb[gui]".',
            file=sys.stderr,
        )
        return 1
    from . import launcher

    code = launcher.relaunch(args)
    if code is not None:
        return code  # it runs as TurboADB.exe, which starts its own adb server
    _prewarm_gui_adb_server()
    # Any other ImportError inside the GUI is a real bug: let it surface with
    # its traceback instead of being mislabelled as "PyQt5 missing".
    from .gui.app import main as gui_main

    return gui_main(args)


# --------------------------------------------------------------------------- #
# argument plumbing
# --------------------------------------------------------------------------- #
def _add_target(p: argparse.ArgumentParser, suppress: bool = True) -> None:
    """Attach the shared target/connection flags.

    These flags are accepted both *before* the subcommand (e.g.
    ``turboadb -s SERIAL info``, the form used throughout the README) and
    *after* it (e.g. ``turboadb info -s SERIAL``). To make both orders work the
    flags live on the top-level parser AND on every subparser:

    * The top-level parser is added with ``suppress=False`` so it carries the
      real default values.
    * Each subparser is added with ``suppress=True`` (the default) so its copies
      use ``argparse.SUPPRESS`` defaults — present only when the user actually
      passes the flag after the subcommand, and so never clobbering a value
      already parsed at the top level. (argparse copies a subparser's parsed
      namespace, including its defaults, over the outer one.)

    Every subcommand must use this helper rather than declaring its own
    ``--adb-path``/``--adb-host``/``--json``: a subparser copy with a real
    default silently overwrote the value given before the subcommand.
    """
    _none = argparse.SUPPRESS if suppress else None
    _port = argparse.SUPPRESS if suppress else 5037
    _json = argparse.SUPPRESS if suppress else False
    p.add_argument(
        "-s", "--serial", default=_none, help="device serial, or host:port for a network device"
    )
    p.add_argument("--adb-path", default=_none, help="path to the adb executable")
    p.add_argument("--scrcpy-path", default=_none, help="path to the scrcpy executable")
    p.add_argument(
        "--adb-host",
        default=_none,
        help="remote adb server host — drive a device plugged into "
        "another machine (that machine: adb -a nodaemon server start)",
    )
    p.add_argument(
        "--adb-port", type=int, default=_port, help="adb server port (default 5037)"
    )
    p.add_argument(
        "--timeout", type=_timeout_value, default=_none,
        help="per-command timeout in seconds (0: no limit)",
    )
    p.add_argument("--json", action="store_true", default=_json, help="emit machine-readable JSON")


def _timeout_value(text: str) -> float:
    """``--timeout``: seconds, where 0 means no limit."""
    import math

    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a number of seconds: {text!r}") from None
    if value < 0 or not math.isfinite(value):
        raise argparse.ArgumentTypeError("must be 0 (no limit) or a number of seconds")
    return value


def _attached_timeout(args):
    """The limit for a command whose output is shown as it arrives: only an
    explicit ``--timeout`` (a stream such as ``ping`` or ``logcat`` must not
    end after the 60 s default), and ``--timeout 0`` is none."""
    return getattr(args, "timeout", None) or None


def _config(args, **overrides) -> ADBConfig:
    """ADBConfig from the shared flags (every subcommand honours --adb-host).
    ``-s @NAME`` uses a saved target (see ``turboadb targets``)."""
    serial = getattr(args, "serial", None)
    kwargs = dict(
        serial=serial,
        adb_path=getattr(args, "adb_path", None),
        scrcpy_path=getattr(args, "scrcpy_path", None),
        adb_server_host=getattr(args, "adb_host", None),
        adb_server_port=getattr(args, "adb_port", 5037),
    )
    if isinstance(serial, str) and serial.startswith("@"):
        kwargs.update(_saved_target(serial[1:]))
    timeout = getattr(args, "timeout", None)
    if timeout is not None:
        # only when given: passing None would DISABLE the default timeouts.
        # --timeout covers push/pull too, not just short commands, and
        # --timeout 0 lifts both limits.
        kwargs["command_timeout"] = timeout or None
        kwargs["transfer_timeout"] = timeout or None
    kwargs.update(overrides)
    return ADBConfig(**kwargs)


def _saved_target(name: str) -> dict:
    """ADBConfig fields for the saved target *name* (``turboadb targets``)."""
    from .gui.sessions import SessionStore

    target = SessionStore().get(name)
    if target is None:
        raise ValueError(f"no saved target named {name!r} (see: turboadb targets list)")
    if target["type"] == "network":
        return {"serial": None, "host": target["host"], "port": target["port"]}
    if target["type"] == "remote":
        return {
            "serial": target.get("serial") or None,
            "adb_server_host": target["adb_host"],
            "adb_server_port": target["adb_port"],
        }
    return {"serial": target.get("serial") or None}


def _handler(args, **overrides) -> ADBHandler:
    return ADBHandler(_config(args, **overrides))


def _server_devices(cfg: ADBConfig) -> list:
    """The devices on the adb server *cfg* points at — the local one, or the
    remote server of an ``--adb-host`` / ``-s @saved-remote`` target.

    A local server that cannot start is a ConnectionError saying why (and a
    missing adb an ADBNotFoundError), never an empty list."""
    return list_devices(
        cfg.adb_path, server_host=cfg.adb_server_host, server_port=cfg.adb_server_port,
        strict=True,
    )


def _output(args, obj) -> None:
    if getattr(args, "json", False):
        if isinstance(obj, (CommandResult, TransferResult)):
            print(json.dumps(obj.as_dict(), default=str, indent=2))
        elif isinstance(obj, StreamResult):
            print(
                json.dumps(
                    {"lines": obj.lines, "matches": obj.matches, "saved_to": obj.saved_to},
                    default=str,
                    indent=2,
                )
            )
        else:
            print(json.dumps(obj, default=str, indent=2))
    elif isinstance(obj, dict):
        _print_fields(obj)
    else:
        print(obj)


def _print_fields(fields: dict) -> None:
    """A dict as ``key: value`` lines lined up on the longest key (``info``),
    the human form of what ``--json`` prints; a list or dict value is joined
    onto its line instead of shown as a Python repr."""
    width = max((len(str(key)) for key in fields), default=0) + 1
    for key, value in fields.items():
        if isinstance(value, bool):
            value = "yes" if value else "no"
        elif isinstance(value, dict):
            value = ", ".join(f"{k}={v}" for k, v in value.items())
        elif isinstance(value, (list, tuple, set)):
            value = ", ".join(str(v) for v in value)
        elif value is None:
            value = ""
        print(f"{str(key) + ':':{width}} {value}".rstrip())


def build_parser() -> argparse.ArgumentParser:
    from . import __version__

    parser = argparse.ArgumentParser(
        prog="turboadb", description="Android ADB + scrcpy device toolkit (automotive & general)."
    )
    parser.add_argument("-V", "--version", action="version", version=f"turboadb {__version__}")
    # Accept the shared target flags before the subcommand too, so the
    # documented `turboadb -s SERIAL <cmd>` order works. This holds the real
    # defaults; the per-subcommand copies (added via _add_target) use SUPPRESS
    # so they never overwrite a value parsed here.
    _add_target(parser, suppress=False)
    sub = parser.add_subparsers(dest="cmd", required=True)

    def device_cmd(name, help_text):
        p = sub.add_parser(name, help=help_text)
        _add_target(p)
        return p

    def setup_cmd(name, help_text):
        """A command that drives no device but still honours --json. It gets
        only that one shared flag, with a SUPPRESS default so it works both
        before and after the command name (see _add_target)."""
        p = sub.add_parser(name, help=help_text)
        p.add_argument(
            "--json", action="store_true", default=argparse.SUPPRESS,
            help="emit machine-readable JSON",
        )
        return p

    def display_opt(p):
        p.add_argument(
            "--display", type=int, default=None, metavar="N",
            help="display id on multi-display devices (see: turboadb displays)",
        )

    def on_off(name, help_text):
        p = device_cmd(name, help_text)
        p.add_argument("state", choices=["on", "off"])
        return p

    # --- setup and tools ---
    setup_cmd("doctor", "report whether adb/scrcpy were found")

    p_fetch = setup_cmd("fetch-tools", "install adb and scrcpy (through winget on Windows)")
    # asking for both left nothing to download (and exited 1 without saying why)
    p_only = p_fetch.add_mutually_exclusive_group()
    p_only.add_argument("--adb-only", action="store_true")
    p_only.add_argument("--scrcpy-only", action="store_true")
    p_fetch.add_argument("--force", action="store_true", help="re-download even if already cached")

    p_upg = setup_cmd("upgrade-tools", "check for newer adb/scrcpy and update only if newer")
    p_upg.add_argument("--check", action="store_true", help="only report versions; don't download")

    p_update = setup_cmd(
        "update",
        "bring TurboADB's own adb and/or scrcpy to the newest release (Google / GitHub), "
        "without stopping the adb server",
    )
    p_update.add_argument("tool", nargs="?", choices=["adb", "scrcpy", "all"], default="all",
                          help="which tool (default: all)")
    p_update.add_argument("--check", action="store_true",
                          help="only say whether a newer release exists; download nothing")
    p_update.add_argument("--force", action="store_true",
                          help="download and install it again even when it is the newest")

    p_version = setup_cmd(
        "version", "the release of TurboADB, and of the adb and scrcpy it runs (and where they are)"
    )
    p_version.add_argument("tool", nargs="?", choices=["adb", "scrcpy", "turboadb", "all"],
                           default="all", help="which one (default: all)")

    p_tools = setup_cmd("tools", "adb and scrcpy: which copies TurboADB runs, their releases, updates")
    tools_sub = p_tools.add_subparsers(dest="tools_cmd", required=True)
    p_tstatus = tools_sub.add_parser(
        "status", help="the adb and scrcpy TurboADB runs, their releases, the newest ones, "
                       "every other copy found, the adb server and the automatic update")
    p_tstatus.add_argument("--check", action="store_true",
                           help="ask Google and GitHub for the newest releases now")
    p_tstatus.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                           help="emit machine-readable JSON")
    p_tdoctor = tools_sub.add_parser(
        "doctor", help="why adb / scrcpy updates can or cannot reach Google and GitHub here: "
                       "name lookup, TCP 443, TLS, HTTP (Python and Windows), the proxy, a "
                       "verdict (reads only)")
    p_tdoctor.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                           help="emit machine-readable JSON")

    p_self = setup_cmd(
        "self-update", "upgrade TurboADB itself (pip) + adb/scrcpy to the latest"
    )
    p_self.add_argument(
        "--check", action="store_true", help="only report whether a newer TurboADB exists"
    )
    setup_cmd("shortcut", "create Desktop + Start-menu shortcuts to the GUI")
    p_gui = setup_cmd("gui", "launch the desktop GUI")
    from .gui.embedding import add_arguments as _embed_arguments

    _embed_arguments(p_gui)  # inside another program's window, with the control API

    # --- devices and connection ---
    device_cmd("devices", "list devices on the local (or a remote) adb server")
    device_cmd("info", "connect and print device identity/build")
    p_conn = device_cmd("connect", "adb connect host:port")
    p_conn.add_argument("hostport")
    p_disc = device_cmd("disconnect", "adb disconnect host:port")
    p_disc.add_argument("hostport", nargs="?", default=None)
    p_pair = device_cmd("pair", "pair with an Android 11+ device")
    p_pair.add_argument("hostport", help="host:pairing_port")
    p_pair.add_argument("code", help="6-digit pairing code")
    p_tcp = device_cmd("tcpip", "restart adbd in TCP mode on a USB device")
    p_tcp.add_argument("port", type=int, nargs="?", default=5555)
    p_wless = device_cmd(
        "wireless",
        "one-shot USB -> Wi-Fi: read the device's IP, adb tcpip, then "
        "connect (afterwards the cable can be unplugged)",
    )
    p_wless.add_argument("port", type=int, nargs="?", default=5555)
    p_discover = device_cmd(
        "discover", "find Android 11+ Wireless-debugging devices on the LAN (adb mdns services)"
    )
    p_discover.add_argument(
        "--connect", action="store_true", help="also adb connect every device that is ready"
    )
    device_cmd("stop-server", "stop the adb server (leave no adb daemon running)")
    device_cmd(
        "restart-server",
        "kill + start the adb server (fixes 'device not visible' from adb version mismatches)",
    )
    p_wait = device_cmd("wait", "wait until the device is online")
    p_wait.add_argument(
        "seconds", type=float, nargs="?", default=None, help="give up after this many seconds"
    )
    device_cmd("state", "the device's adb state (device, offline, unauthorized, recovery, …)")
    device_cmd("serialno", "the device's serial number")
    device_cmd("ip", "the device's Wi-Fi / Ethernet IP address")
    p_tg = device_cmd("targets", "saved device targets: list, add, remove, export, import")
    targets = p_tg.add_subparsers(dest="targets_cmd", required=True)
    t_list = targets.add_parser("list", help="list the saved targets")
    t_add = targets.add_parser(
        "add", help="save a target: usb [SERIAL] | network HOST[:PORT] | remote ADBHOST[:PORT] [SERIAL]"
    )
    t_add.add_argument("name")
    t_add.add_argument("kind", choices=["usb", "network", "remote"])
    t_add.add_argument(
        "address", nargs="?", default=None,
        help="usb: the serial; network: HOST[:PORT]; remote: the adb server HOST[:PORT]",
    )
    t_add.add_argument(
        "remote_serial", nargs="?", default=None, metavar="SERIAL",
        help="remote: the device's serial on that server",
    )
    t_rm = targets.add_parser("remove", help="delete a saved target")
    t_rm.add_argument("name")
    t_exp = targets.add_parser("export", help="write every saved target to a JSON file")
    t_exp.add_argument("file")
    t_imp = targets.add_parser("import", help="merge saved targets from a JSON file")
    t_imp.add_argument("file")
    for t_sub in (t_list, t_add, t_rm, t_exp, t_imp):
        # --json after the action too (`targets add … --json`), which argparse
        # otherwise rejected as an unrecognized argument
        t_sub.add_argument(
            "--json", action="store_true", default=argparse.SUPPRESS,
            help="emit machine-readable JSON",
        )

    # --- shell, logs and reports ---
    p_shell = device_cmd(
        "shell", "run a device shell command; with no command, open an interactive shell"
    )
    p_shell.add_argument("--su", action="store_true",
                         help="run it as root through su (rooted, userdebug and eng builds)")
    p_shell.add_argument("--all", action="store_true", help="run the command on every online device")
    p_shell.add_argument(
        "--batch", metavar="FILE", default=None,
        help="run each line of FILE as a command, in order (# lines are skipped)",
    )
    p_shell.add_argument(
        "--keep-going", action="store_true", help="with --batch: continue after a failing command"
    )
    p_shell.add_argument("command", nargs=argparse.REMAINDER)
    p_adb = device_cmd("adb", "run any adb command for this device: turboadb -s S adb -- ARGS")
    p_adb.add_argument("adb_args", nargs=argparse.REMAINDER, metavar="ARGS")

    p_log = device_cmd("logcat", "stream logcat live, with filters, match + save")
    p_log.add_argument(
        "--tag", default=None,
        help="only these tags (comma-separated; exact and case-sensitive); silences the rest (*:S)",
    )
    p_log.add_argument("--priority", default=None, help="V/D/I/W/E/F")
    p_log.add_argument(
        "--filter", action="append", default=None, metavar="TAG:LEVEL",
        help="logcat filter spec, repeatable (e.g. ActivityManager:I); overrides --tag/--priority. "
        "Like logcat's own, specs don't silence other tags: add --filter '*:S' for that",
    )
    p_log.add_argument(
        "--buffer", action="append", default=None,
        help="logcat buffer (repeatable): main/system/crash/...",
    )
    p_log.add_argument("--format", default="threadtime", help="logcat -v format")
    p_log.add_argument(
        "--match", default=None, help="regex to flag (count) matching lines (case-sensitive)"
    )
    p_log.add_argument(
        "--grep", default=None, metavar="REGEX",
        help="print only lines matching REGEX (case-insensitive)",
    )
    p_log.add_argument(
        "--crashes", action="store_true",
        help="crashes and ANRs: the crash/main/system buffers at Error level",
    )
    p_log.add_argument(
        "--pid", type=int, default=None, help="only this process's lines (Android 7+)"
    )
    p_log.add_argument(
        "--package", default=None, metavar="NAME",
        help="only this app's lines: its running process, looked up at the start (Android 7+)",
    )
    p_log.add_argument("--save", default=None, help="tee output to this file")
    p_log.add_argument(
        "--stop-on-match", action="store_true", help="stop at the first line matching --match"
    )
    p_log.add_argument("--clear", action="store_true", help="logcat -c first")
    p_log.add_argument("--dump", action="store_true", help="-d: dump then exit")
    p_log.add_argument(
        "--tail", type=int, default=None, metavar="N",
        help="only the last N lines (N >= 1): with --dump the last N buffered lines (-t N); "
        "otherwise start the live stream there (-T N), skipping the cached backlog",
    )
    device_cmd("logcat-clear", "clear logcat buffers (-c)")
    p_bug = device_cmd(
        "bugreport", "capture a full adb bugreport (slow — a few minutes; --timeout sets the limit)"
    )
    p_bug.add_argument(
        "path", nargs="?", default=None, help="output file (default: bugreport-<time>.zip)"
    )

    # --- files ---
    p_push = device_cmd("push", "upload a file/dir to the device")
    p_push.add_argument("local")
    p_push.add_argument("remote")
    p_pull = device_cmd("pull", "download a file/dir from the device")
    p_pull.add_argument("remote")
    p_pull.add_argument("local")
    p_ls = device_cmd("ls", "list a device folder")
    p_ls.add_argument("path", nargs="?", default="/sdcard")
    p_mkdir = device_cmd("mkdir", "create device folder(s), with any missing parents")
    p_mkdir.add_argument("paths", nargs="+", metavar="PATH")
    p_touch = device_cmd("touch", "create empty device file(s)")
    p_touch.add_argument("paths", nargs="+", metavar="PATH")
    p_rm = device_cmd("rm", "delete device files (and folders with -r)")
    p_rm.add_argument("paths", nargs="+", metavar="PATH")
    p_rm.add_argument(
        "-r", "--recursive", action="store_true", help="also delete folders and their contents"
    )
    p_mv = device_cmd("mv", "move or rename a device file or folder")
    p_mv.add_argument("src")
    p_mv.add_argument("dst")
    p_mv.add_argument("-f", "--force", action="store_true", help="replace an existing destination")
    p_cp = device_cmd("cp", "copy a device file or folder")
    p_cp.add_argument("src")
    p_cp.add_argument("dst")
    p_stat = device_cmd("stat", "size, permissions, type and real path of a device file")
    p_stat.add_argument("path")
    p_edit = device_cmd("edit", "edit a device text file in a local editor and save it back")
    p_edit.add_argument("path")
    p_edit.add_argument(
        "--editor", default=None,
        help="editor command (default: $VISUAL, then $EDITOR, else notepad / vi)",
    )

    # --- apps ---
    p_inst = device_cmd("install", "install one or more APKs (splits ok)")
    p_inst.add_argument("apks", nargs="+")
    p_inst.add_argument("--no-replace", action="store_true")
    p_inst.add_argument("--downgrade", action="store_true")
    p_inst.add_argument("--grant", action="store_true", help="grant all perms")
    p_inst.add_argument("--test", action="store_true", help="allow test-only APKs (-t)")
    p_uni = device_cmd("uninstall", "uninstall a package")
    p_uni.add_argument("package")
    p_uni.add_argument("--keep-data", action="store_true")
    p_pkg = device_cmd("packages", "list installed packages")
    p_pkg.add_argument("--third-party", action="store_true")
    p_pkg.add_argument("--system", action="store_true")
    p_pkg.add_argument("--disabled", action="store_true", help="only disabled packages")
    p_pkg.add_argument("--enabled", action="store_true", help="only enabled packages")
    p_pkg.add_argument("--path", action="store_true", help="include each package's APK path")
    p_pkg.add_argument("filter", nargs="?", default=None)
    p_clr = device_cmd("clear", "clear an app's data (pm clear)")
    p_clr.add_argument("package")
    p_start = device_cmd("start", "launch an app by package")
    p_start.add_argument("package")
    p_stop = device_cmd("stop", "force-stop an app")
    p_stop.add_argument("package")
    p_sact = device_cmd("start-activity", "start an activity by component (am start -n)")
    p_sact.add_argument("component", help="package/.Activity")
    p_sact.add_argument("--action", default=None, help="intent action")
    p_sact.add_argument("--data", default=None, help="intent data URI")
    for flag, kind in (("--es", "string"), ("--ei", "integer"), ("--ez", "boolean")):
        p_sact.add_argument(
            flag, nargs=2, action="append", default=None, metavar=("KEY", "VALUE"),
            help=f"{kind} extra (repeatable)",
        )
    device_cmd("activity", "the activity in the foreground")
    p_grant = device_cmd("grant", "grant a runtime permission")
    p_grant.add_argument("package")
    p_grant.add_argument("permission")
    p_revoke = device_cmd("revoke", "revoke a runtime permission")
    p_revoke.add_argument("package")
    p_revoke.add_argument("permission")
    device_cmd("close-apps", "close background apps")

    # --- screen, capture and mirroring ---
    p_shot = device_cmd("screenshot", "capture a PNG screenshot")
    p_shot.add_argument("path")
    display_opt(p_shot)
    p_rec = device_cmd("record", "record the screen, then pull it (Ctrl+C stops early)")
    p_rec.add_argument("path")
    p_rec.add_argument("--time-limit", type=int, default=30)
    p_rec.add_argument("--size", default=None, help="e.g. 1280x720")
    p_rec.add_argument("--bit-rate", default=None, help="e.g. 8M")
    display_opt(p_rec)
    p_rec.add_argument(
        "--continuous", action="store_true",
        help="keep recording past Android's 3-minute limit, in parts, until Ctrl+C",
    )
    p_disp = device_cmd("displays", "list the device's displays (id, size, name)")
    p_disp.add_argument(
        "--method", choices=["auto", "adb", "scrcpy"], default="auto",
        help="how to ask: adb (fast), scrcpy, or auto (adb, then scrcpy)",
    )

    p_scr = device_cmd(
        "scrcpy",
        "launch scrcpy screen mirroring: scrcpy's own defaults, as when it is started by "
        "hand; every option below is added only when given",
    )
    p_scr.add_argument("--max-size", type=int, default=None)
    p_scr.add_argument("--bit-rate", default=None)
    p_scr.add_argument("--max-fps", type=int, default=None)
    p_scr.add_argument(
        "--display-id", type=int, default=None, help="which display (see: turboadb displays)"
    )
    # Older scripts still pass --compat (the old IVI profile: H.264, no audio).
    # Accepted and ignored: scrcpy's own defaults run on head units as they are.
    p_scr.add_argument("--compat", action="store_true", help=argparse.SUPPRESS)
    p_scr.add_argument("--video-codec", choices=["h264", "h265", "av1"], default=None)
    p_scr.add_argument(
        "--render-driver", default=None, help="SDL render driver, e.g. software (Remote Desktop)"
    )
    p_scr.add_argument("--crop", default=None, metavar="W:H:X:Y", help="crop the screen, e.g. 1920:720:0:0")
    p_scr.add_argument(
        "--keyboard", choices=["sdk", "uhid", "aoa"], default=None, help="keyboard injection mode"
    )
    p_scr.add_argument(
        "--force-adb-forward", action="store_true",
        help="use a forward tunnel (devices that block adb reverse)",
    )
    p_scr.add_argument("--no-audio", action="store_true", help="disable device-audio forwarding")
    p_scr.add_argument(
        "--audio-source",
        choices=["output", "playback", "mic", "voice-call-downlink", "voice-performance"],
        default=None,
        help="audio stream to forward (default: scrcpy's output source)",
    )
    p_scr.add_argument("--audio-codec", choices=["opus", "aac", "flac", "raw"], default=None)
    p_scr.add_argument("--audio-bit-rate", default=None, help="audio bitrate, for example 128K")
    p_scr.add_argument("--audio-buffer", type=int, default=None, help="capture latency in milliseconds")
    p_scr.add_argument(
        "--audio-output-buffer", type=int, default=None, help="PC playback buffer in milliseconds"
    )
    p_scr.add_argument(
        "--audio-dup", action="store_true", help="keep sound playing on device (playback source only)"
    )
    p_scr.add_argument(
        "--require-audio", action="store_true",
        help="fail instead of mirroring without audio when the device gives none",
    )
    p_scr.add_argument(
        "--automotive-audio", action="store_true",
        help="the head units' playback audio: --audio-source=playback --audio-dup "
        "--require-audio",
    )
    p_scr.add_argument(
        "--start-timeout", type=float, default=30.0, metavar="SECONDS",
        help="how long scrcpy may take to reach the device (default 30)",
    )
    p_scr.add_argument(
        "--no-auto-update", action="store_true",
        help="skip the once-a-day adb / scrcpy update check before starting",
    )
    p_scr.add_argument("--record", default=None, help="record mirror to FILE")
    p_scr.add_argument("--record-format", choices=["mp4", "mkv"], default=None)
    p_scr.add_argument(
        "--no-playback", action="store_true", help="don't show the video (e.g. only --record)"
    )
    p_scr.add_argument("--turn-screen-off", action="store_true")
    p_scr.add_argument(
        "--stay-awake", action="store_true",
        help="keep the device awake while mirroring (scrcpy's own default: it may sleep)",
    )
    # (the default before --stay-awake was asked for: still accepted, it changes nothing)
    p_scr.add_argument("--no-stay-awake", action="store_true", help=argparse.SUPPRESS)
    p_scr.add_argument("--show-touches", action="store_true", help="show touches on the device")
    p_scr.add_argument("--no-control", action="store_true")
    p_scr.add_argument("--fullscreen", action="store_true")
    p_scr.add_argument("--always-on-top", action="store_true")
    p_scr.add_argument("--window-borderless", action="store_true")
    p_scr.add_argument("--window-title", default=None)
    p_scr.add_argument("--log", default=None, metavar="FILE", help="write scrcpy's log to FILE")
    p_scr.add_argument(
        "--video-source",
        choices=["display", "camera"],
        default=None,
        help="mirror the device camera instead of the screen (scrcpy 2.2+, Android 12+)",
    )
    p_scr.add_argument(
        "--camera-facing",
        choices=["front", "back", "external"],
        default=None,
        help="which camera (with --video-source camera)",
    )
    p_scr.add_argument(
        "--camera-size", default=None, help="camera resolution WxH (with --video-source camera)"
    )
    p_scr.add_argument(
        "--wait", action="store_true", help="block until the scrcpy window is closed"
    )

    p_audio = device_cmd(
        "audio",
        "record the device's playback audio with scrcpy, no window (the head units' "
        "--audio-source=playback --audio-dup --require-audio)",
    )
    p_audio.add_argument("--out", default=None, metavar="FILE",
                         help="where to save it (default: audio-<serial>-<time>.<format>, "
                              "none with --pcm-out)")
    p_audio.add_argument("--pcm-out", default=None, metavar="TARGET",
                         help="write the raw samples (s16le, no header) as they arrive: - for "
                              "stdout (then every message and --json event goes to stderr), or a file")
    p_audio.add_argument("--rate", type=int, default=48000, metavar="HZ",
                         help="deliver the samples at this rate (default 48000, scrcpy's own)")
    p_audio.add_argument("--channels", type=int, choices=[1, 2], default=2,
                         help="2 (default, scrcpy's own) or 1 (mixed down)")
    p_audio.add_argument("--format", choices=["wav", "opus"], default="wav",
                         help="wav (default: raw 48 kHz 16-bit stereo, live levels/samples) "
                              "or opus (scrcpy's own codec, small)")
    p_audio.add_argument("--duration", type=float, default=None, metavar="SECONDS",
                         help="stop by itself after this many seconds")
    p_audio.add_argument("--play", action="store_true", help="also play it on this PC")
    p_audio.add_argument("--levels", type=int, default=100, metavar="MS",
                         help="with --json: a level event every MS milliseconds of audio "
                              "(default 100; 0: none)")
    p_audio.add_argument("--pcm-port", type=int, default=None, metavar="PORT",
                         help="also serve the raw samples on 127.0.0.1:PORT (0: a free port, "
                              "named in the started event)")
    p_audio.add_argument("--start-timeout", type=float, default=30.0, metavar="SECONDS",
                         help="how long scrcpy may take to start capturing (default 30)")
    p_audio.add_argument("--no-auto-update", action="store_true",
                         help="skip the once-a-day adb / scrcpy update check before starting")
    on_off("screen", "turn the device screen on|off")

    # --- keys and input ---
    p_key = device_cmd(
        "key", "send key(s) by name or code (home/back/recents/vol_up/play_pause/…)"
    )
    p_key.add_argument("keys", nargs="+", metavar="KEY")
    p_key.add_argument("--longpress", action="store_true", help="long-press (a single key)")
    display_opt(p_key)
    p_text = device_cmd("text", "type text into the focused field")
    display_opt(p_text)
    p_text.add_argument("words", nargs=argparse.REMAINDER)
    p_scroll = device_cmd("scroll", "scroll the screen by swipe")
    p_scroll.add_argument("direction", choices=["up", "down", "left", "right"])
    display_opt(p_scroll)
    p_tap = device_cmd("tap", "tap at X Y, or the centre of the screen")
    p_tap.add_argument("coords", nargs="*", type=int, metavar="XY", help="X and Y in screen pixels")
    display_opt(p_tap)
    p_burst = device_cmd(
        "tap-burst", "tap one point many times (soak and stress testing)")
    p_burst.add_argument("x", type=int)
    p_burst.add_argument("y", type=int)
    p_burst.add_argument("--count", type=int, default=100, help="how many taps (default 100)")
    p_burst.add_argument("--rate", type=float,
                         help="taps per second, at most (default: as fast as the device goes)")
    p_burst.add_argument("--duration", type=float,
                         help="seconds to keep tapping, with --rate, instead of --count")
    p_burst.add_argument("--display", type=int, help="display id (uses --method input)")
    p_burst.add_argument("--method", choices=["auto", "input", "events"], default="auto",
                         help="auto (default), input (any device) or events (sendevent, faster)")
    device_cmd("touch-device", "the touchscreen input device a tap burst can write to")
    p_swipe = device_cmd("swipe", "swipe from X1 Y1 to X2 Y2")
    for coord in ("x1", "y1", "x2", "y2"):
        p_swipe.add_argument(coord, type=int)
    p_swipe.add_argument("--ms", type=int, default=200, help="duration in milliseconds")
    display_opt(p_swipe)
    p_media = device_cmd("media", "media control (play-pause/next/…)")
    p_media.add_argument("action")
    p_bri = device_cmd("brightness", "set brightness 0.0-1.0 (live), or read / step it")
    p_bri.add_argument("fraction", type=float, nargs="?", default=None)
    p_bri.add_argument("--get", action="store_true", help="print the brightness setting (0-255)")
    p_bri.add_argument("--level", type=int, default=None, help="set the brightness setting 0-255")
    p_bri.add_argument("--step", type=int, default=None, help="change the setting by N (e.g. 20 or -20)")
    p_notif = device_cmd("notifications", "expand or collapse the notification shade")
    p_notif.add_argument("state", choices=["expand", "collapse"])

    # --- connectivity ---
    on_off("wifi", "wifi on|off")
    on_off("bluetooth", "bluetooth on|off")
    on_off("airplane", "airplane mode on|off")
    on_off("hotspot", "mobile hotspot on|off (best-effort)")
    on_off("mobile-data", "mobile data on|off")

    # --- open apps and the web ---
    device_cmd("settings", "open the Settings app")
    p_open = device_cmd(
        "open", "open a URL (VIEW intent) or a shortcut: browser, youtube, maps, spotify, play-store"
    )
    p_open.add_argument("url")
    p_search = device_cmd("search", "web-search in the browser")
    p_search.add_argument("query", nargs=argparse.REMAINDER)
    device_cmd("camera", "open the camera app")
    device_cmd("gallery", "open the gallery / photos app")
    device_cmd("calculator", "open the calculator app")

    # --- device status ---
    device_cmd("battery", "battery stats (dumpsys battery)")
    p_health = device_cmd("health", "one-shot health snapshot (battery/temp/memory/cpu/uptime)")
    p_health.add_argument("--full", action="store_true", help="the detailed report with raw dumps")
    p_health.add_argument("-o", "--output", default=None, help="save the --full report to a file")
    p_bld = device_cmd("build-info", "build / version properties")
    p_bld.add_argument("--full", action="store_true", help="the detailed report with every property")
    p_bld.add_argument("-o", "--output", default=None, help="save the --full report to a file")
    p_prop = device_cmd("getprop", "one Android property, or all of them")
    p_prop.add_argument("name", nargs="?", default=None)

    # --- phone and messages ---
    p_dial = device_cmd("dial", "open the dialler with a number")
    p_dial.add_argument("number")
    p_call = device_cmd("call", "place a call")
    p_call.add_argument("number")
    device_cmd("end-call", "end the current call")
    device_cmd("answer", "answer an incoming call")
    device_cmd("call-state", "the call state: idle, ringing or in call")
    p_clog = device_cmd("call-log", "recent calls")
    p_clog.add_argument("--limit", type=int, default=20)
    p_sms = device_cmd("sms", "recent SMS messages")
    p_sms.add_argument("--limit", type=int, default=20)
    p_ssms = device_cmd("send-sms", "compose an SMS (opens the app)")
    p_ssms.add_argument("number")
    p_ssms.add_argument("body", nargs=argparse.REMAINDER)
    device_cmd("phone-support", "telephony and the dialler / call / SMS apps the device has")

    # --- root and system ---
    device_cmd("root", "restart adbd as root")
    device_cmd("unroot", "restart adbd WITHOUT root")
    device_cmd("remount", "adb remount read-write")
    device_cmd("access", "root, build type, verity and bootloader state")
    p_mw = device_cmd(
        "make-writable", "adb root, optional disable-verity, and remount (with the reboots they need)"
    )
    p_mw.add_argument("--no-root", action="store_true", help="skip adb root")
    p_mw.add_argument("--disable-verity", action="store_true",
                      help="also run adb disable-verity (reboots the device)")
    p_mw.add_argument("--no-remount", action="store_true", help="skip adb remount")
    p_mw.add_argument("--no-reboot", action="store_true",
                      help="never reboot; report when a reboot is still needed")
    p_mw.add_argument("--boot-timeout", type=float, default=180.0,
                      help="seconds to wait for each reboot (default 180)")
    p_mrw = device_cmd("mount-rw", "remount a partition read-write (default /)")
    p_mrw.add_argument("path", nargs="?", default="/")
    for verity in ("disable-verity", "enable-verity"):
        p_ver = device_cmd(verity, f"adb {verity}")
        p_ver.add_argument(
            "--reboot", action="store_true", help="sync and reboot afterwards to apply it"
        )
    p_reb = device_cmd("reboot", "reboot the device")
    p_reb.add_argument(
        # no None among the choices: --help printed it as {None,recovery,…}
        # (an absent MODE keeps the default without being checked)
        "mode", nargs="?", default=None,
        choices=["recovery", "bootloader", "sideload", "fastboot"],
    )
    p_reb.add_argument(
        "--wait", action="store_true", help="wait until the device has booted again"
    )
    p_reb.add_argument(
        "--wait-timeout", type=float, default=180, metavar="SECONDS",
        help="how long --wait waits (default 180)",
    )

    # --- port forwarding ---
    p_fwd = device_cmd("forward", "adb forward LOCAL REMOTE (stays until you stop), or list/remove rules")
    p_fwd.add_argument("local", nargs="?", default=None)
    p_fwd.add_argument("remote", nargs="?", default=None)
    p_rev = device_cmd("reverse", "adb reverse REMOTE LOCAL (stays until you stop), or list/remove rules")
    p_rev.add_argument("remote", nargs="?", default=None)
    p_rev.add_argument("local", nargs="?", default=None)
    for p_rule in (p_fwd, p_rev):
        p_rule.add_argument("--list", action="store_true", help="list this device's rules")
        p_rule.add_argument("--remove", default=None, metavar="SPEC", help="remove one rule")
        p_rule.add_argument("--remove-all", action="store_true", help="remove this device's rules")
        p_rule.add_argument(
            "--no-wait", action="store_true", help="add the rule and exit, leaving it active"
        )

    # --- sharing devices with other PCs ---
    p_serve = device_cmd(
        "serve",
        "expose THIS PC's adb server to the network so other machines can "
        "drive its devices (auto 'adb -a nodaemon server start')",
    )
    p_serve.add_argument(
        "--port", type=int, default=None,
        help="adb server port (default: --adb-port, 5037)",
    )
    p_serve.add_argument(
        "--install-startup",
        action="store_true",
        help="also run automatically at every Windows login, so "
        "it never has to be started by hand again",
    )
    p_serve.add_argument(
        "--startup-task",
        action="store_true",
        help="register a SYSTEM startup Scheduled Task (headless, "
        "survives logoff — best for remote/RDP hosts) and "
        "start it now",
    )
    p_serve.add_argument(
        "--uninstall-startup",
        action="store_true",
        help="remove the login auto-start launcher + startup task",
    )
    p_serve.add_argument(
        "--stop", action="store_true", help="stop sharing: back to a local-only adb server"
    )
    p_serve.add_argument(
        "--status", action="store_true", help="report whether the adb server is shared"
    )

    p_deploy = setup_cmd(
        "deploy-serve",
        "install/start 'turboadb serve' on remote Windows host(s) over WinRM "
        "(NTLM) — the same as the GUI 'ADB Server' button",
    )
    p_deploy.add_argument("hosts", nargs="+", help="remote hostname(s) or IP(s)")
    p_deploy.add_argument(
        "-u", "--user", required=True, help="admin login, DOMAIN\\user (local admin on targets)"
    )
    p_deploy.add_argument(
        "-p", "--password", default=None,
        help="password — visible in the process list and shell history; "
        "prefer --password-stdin, $TURBOADB_DEPLOY_PASSWORD, or the secure prompt",
    )
    p_deploy.add_argument(
        "--password-stdin", action="store_true", help="read the password from standard input"
    )
    p_deploy.add_argument(
        "--port", type=int, default=5037, help="adb server port on the targets (default 5037)"
    )
    p_deploy.add_argument(
        "--winrm-port", type=int, default=None, help="WinRM port (default 5985, or 5986 with --ssl)"
    )
    p_deploy.add_argument("--ssl", action="store_true", help="WinRM over HTTPS")
    p_deploy.add_argument(
        "--no-update", action="store_true", help="don't pip-upgrade turboadb on the host first"
    )
    p_deploy.add_argument(
        "--test", action="store_true", help="only test WinRM + credentials; don't deploy"
    )
    return parser


# --------------------------------------------------------------------------- #
# command dispatch
# --------------------------------------------------------------------------- #
def _words(ws):
    """argparse keeps the '--' separator in a REMAINDER list, so the documented
    ``turboadb shell -- getprop …`` sent a literal '--' to the device — drop it."""
    ws = list(ws or [])
    if ws and ws[0] == "--":
        ws = ws[1:]
    return ws


# The commands that drive no device: no tool auto-fetch, and no adb path check.
_NO_DEVICE_COMMANDS = (
    "doctor",
    "fetch-tools",
    "upgrade-tools",
    "self-update",
    "shortcut",
    "gui",
    "deploy-serve",
    "targets",
    "update",
    "version",
    "tools",
)
# The commands that start scrcpy: they need it, and look for a newer one first.
_SCRCPY_COMMANDS = ("scrcpy", "audio")

# Commands whose trailing words are text for the device, and what the words are.
_TEXT_WORDS = {"text": ("words", "text"), "search": ("query", "query"), "send-sms": ("body", "message")}
_WORD_OPTIONS = ("-s", "--serial", "--adb-path", "--scrcpy-path", "--adb-host", "--adb-port",
                 "--timeout", "--json", "-h", "--help")


def _usage_error(args, argv) -> str | None:
    """Why these options can't work together, checked before anything connects
    (exit 2), or None."""
    cmd = args.cmd
    if cmd in ("health", "build-info") and args.output and not args.full:
        return "-o/--output saves the --full report: add --full"
    if (
        cmd == "serve"
        and args.port is not None
        and args.adb_port != 5037
        and args.port != args.adb_port
    ):
        return f"serve --port {args.port} and --adb-port {args.adb_port} name different ports: give one"
    if cmd == "scrcpy" and args.automotive_audio:
        if args.no_audio:
            return "--automotive-audio and --no-audio contradict each other: give one"
        if args.audio_source not in (None, "playback"):
            return (f"--automotive-audio is the playback source, not --audio-source="
                    f"{args.audio_source}: give one")
    if cmd == "audio":
        if args.format != "wav" and args.pcm_port is not None:
            return "--pcm-port serves raw samples, which only --format wav has"
        if args.format != "wav" and args.pcm_out is not None:
            return "--pcm-out writes raw samples, which only --format wav has"
        if args.format != "wav" and (args.rate != 48000 or args.channels != 2):
            return "--rate and --channels apply to --format wav only"
        if not 4000 <= args.rate <= 192000:
            return "--rate must be from 4000 to 192000 Hz"
        if args.duration is not None and args.duration <= 0:
            return "--duration must be a number of seconds above 0"
        if args.levels < 0:
            return "--levels must be 0 (none) or a number of milliseconds"
        if args.pcm_port is not None and not 0 <= args.pcm_port <= 65535:
            return "--pcm-port must be 0 (a free port) or a port number"
    if cmd in _TEXT_WORDS and "--" not in argv:
        # Everything after the first word is taken as it is, options too: `text
        # hello --display 2` typed "hello --display 2" on display 0, and a
        # trailing -s SERIAL was typed on whichever device answered.
        attr, noun = _TEXT_WORDS[cmd]
        options = _WORD_OPTIONS + (("--display",) if cmd == "text" else ())
        for word in getattr(args, attr) or []:
            option = word.split("=", 1)[0]
            if option in options:
                return (
                    f"{option} after the {noun} would be sent as part of it: put options before "
                    f"the {noun}, or -- before the {noun} to send it exactly as written"
                )
    return None


def _missing_explicit_tool(args) -> str | None:
    """A ``--adb-path`` (or, for ``scrcpy``, ``--scrcpy-path``) that names no
    executable, or None.  Without the option, ``TURBOADB_ADB`` (and
    ``TURBOADB_SCRCPY``) is checked the same way: it is the path set on
    purpose then.

    Tool lookup falls back to any other adb it can find, and the auto-fetch
    downloaded one first, so a typo quietly ran a different adb than the one
    asked for — after a download, or a network timeout offline.  (A download
    can't help a path set on purpose: that path is still the one used.)"""
    from .tools import _path_candidate

    if args.cmd in _NO_DEVICE_COMMANDS:
        return None
    checks = [("adb", "--adb-path", getattr(args, "adb_path", None), "TURBOADB_ADB")]
    if args.cmd in _SCRCPY_COMMANDS:
        checks.append(("scrcpy", "--scrcpy-path", getattr(args, "scrcpy_path", None),
                       "TURBOADB_SCRCPY"))
    for name, option, given, env_var in checks:
        if given:
            if _path_candidate(name, given) is None:
                return f"{option} {given}: there is no {name} executable there"
            continue
        env = (os.environ.get(env_var) or "").strip()
        if env and _path_candidate(name, env) is None:
            return (f"{env_var}={env}: there is no {name} executable there; correct it, "
                    f"or unset it to let TurboADB find {name}")
    return None


def _progress_printer():
    """A stderr ``NN%`` progress callback (the one shared implementation)."""
    state = {"last": -1}

    def cb(pct):
        if pct == state["last"]:
            return
        state["last"] = pct
        sys.stderr.write(f"\r  {pct:3d}%")
        sys.stderr.flush()
        if pct >= 100:
            sys.stderr.write("\n")

    return cb


def _progress(args):
    return None if getattr(args, "json", False) else _progress_printer()


def _make_output_crashproof():
    """Never let a non-ASCII character (—, →, ·, …) crash the CLI on a legacy
    Windows console (cp1252): degrade unencodable chars to '?' instead of
    raising UnicodeEncodeError. Best-effort; only touches the CLI's own streams."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # Python 3.7+
        except Exception:
            pass


class _StderrHandler(logging.StreamHandler):
    """Always writes to the CURRENT sys.stderr (which may be replaced after the
    handler is installed, e.g. by a test runner or a redirect)."""

    _turboadb_cli = True

    def __init__(self):
        super().__init__(sys.stderr)

    @property
    def stream(self):
        return sys.stderr

    @stream.setter
    def stream(self, _value):
        pass


def _configure_logging() -> None:
    """Show the engine's INFO+ events on stderr (the library itself attaches no
    handlers; raw ``$ adb …`` traces stay at DEBUG and hidden). Not without a
    stderr (``pythonw -m turboadb serve`` at login): every record would fail."""
    if sys.stderr is None:
        return
    logger = logging.getLogger("turboadb")
    if any(getattr(h, "_turboadb_cli", False) for h in logger.handlers):
        return
    handler = _StderrHandler()
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(handler)
    if logger.level == logging.NOTSET or logger.level > logging.INFO:
        logger.setLevel(logging.INFO)


# --json for commands that print a plain result: set by main() for each call.
_JSON = {"on": False}


def _report(ok, ok_msg: str, fail_msg: str) -> int:
    """Print the outcome of a bool-returning action and give its exit code."""
    if _JSON["on"]:
        print(json.dumps({"ok": bool(ok), "message": (ok_msg if ok else fail_msg).strip()}))
        return 0 if ok else 1
    if ok:
        print(ok_msg)
        return 0
    print(fail_msg, file=sys.stderr)
    return 1


def _result(value) -> None:
    """Print an action's result (``{"ok": true, "result": …}`` with --json)."""
    if _JSON["on"]:
        print(json.dumps({"ok": True, "result": value}, default=str, indent=2))
    else:
        print(value)


def _timed_out_doc(exc, **extra) -> dict:
    """The --json document of a one-shot command that ran out of time: what it
    printed until then (``exit_code`` -1), the error, and ``timed_out``."""
    return dict(exc.result.as_dict(), **extra, error=str(exc), timed_out=True)


def _print_timed_out(exc) -> int:
    """--json for a one-shot command that ran out of time (``exc.result`` set):
    its document instead of only the error on stderr, which dropped what the
    command had printed.  Exit status 1, as for any other failure."""
    print(json.dumps(_timed_out_doc(exc), default=str, indent=2))
    print(f"ERROR: {exc}", file=sys.stderr)
    return 1


def _saved(path) -> None:
    if _JSON["on"]:
        print(json.dumps({"ok": True, "path": path}))
    else:
        print(f"Saved {path}")


def _write_report(text: str, output) -> int:
    """Print a long report, or save it to *output*. With --json it is one
    object either way: ``{"ok": true, "report": …}`` or ``{"ok": true, "path": …}``."""
    if output:
        with open(output, "w", encoding="utf-8") as fh:
            fh.write(text if text.endswith("\n") else text + "\n")
        _saved(output)
        return 0
    if _JSON["on"]:
        print(json.dumps({"ok": True, "report": text}, default=str, indent=2))
    else:
        print(text)
    return 0


def _snapshot(args, report, data, summary) -> int:
    """`health` / `build-info`: --full writes the long report (to -o, or stdout),
    --json prints the machine-readable dict, otherwise the human summary. The
    three are callables so only the one that's wanted queries the device."""
    if args.full:
        return _write_report(report(), args.output)
    if _JSON["on"]:
        print(json.dumps(data(), indent=2))
    else:
        print(summary())
    return 0


def _print_command(res) -> None:
    if res.stdout:
        sys.stdout.write(res.stdout if res.stdout.endswith("\n") else res.stdout + "\n")
    if res.stderr:
        sys.stderr.write(res.stderr if res.stderr.endswith("\n") else res.stderr + "\n")


def _shell_all(args) -> int:
    """`shell --all -- CMD`: the command on every online device, in turn."""
    command = " ".join(_words(args.command)).strip()
    if not command:
        print("shell --all needs a command, e.g.: turboadb shell --all -- getprop ro.product.model",
              file=sys.stderr)
        return 2
    # Enumerate on the SAME server the commands will run on: -s @saved-name may
    # point at a remote adb server, and local serials mean nothing there.
    cfg = _config(args, serial=None)
    devs = [d for d in _server_devices(cfg) if d.state == "device"]
    if not devs:
        print("No online devices.", file=sys.stderr)
        return 1
    results, rc = [], 0
    for d in devs:
        # host=None so the enumerated serial is the target even when the saved
        # target is a network device
        try:
            res = _handler(args, serial=d.serial, host=None).shell(command, su=args.su)
        except ADBTimeoutError as exc:
            if not _JSON["on"] or exc.result is None:
                raise
            # the devices done so far and what this one printed in time
            results.append(_timed_out_doc(exc, serial=d.serial))
            print(json.dumps(results, default=str, indent=2))
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        if not res.ok:
            rc = 1
        if _JSON["on"]:
            results.append(dict(res.as_dict(), serial=d.serial))
        else:
            print(f"--- {d.serial} (exit {res.exit_code}) ---")
            _print_command(res)
    if _JSON["on"]:
        print(json.dumps(results, default=str, indent=2))
    return rc


def _batch_commands(path: str) -> list:
    """The commands of a ``--batch`` file: its non-empty lines that are not
    ``#`` comments.  UTF-8, with or without the byte order mark Notepad and
    Windows PowerShell start a file with (it is not part of the first line);
    a file that starts with a UTF-16 or UTF-32 mark, as PowerShell's ``>``
    writes it, is read as that."""
    import codecs

    with open(path, "rb") as fh:
        head = fh.read(4)
    encoding = "utf-8-sig"
    # UTF-32 first: its little-endian mark begins with UTF-16's
    for mark, name in ((codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
                       (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if head.startswith(mark):
            encoding = name
            break
    with open(path, encoding=encoding) as fh:
        return [ln.strip() for ln in fh if ln.strip() and not ln.lstrip().startswith("#")]


def _shell_batch(dev, args) -> int:
    """`shell --batch FILE`: each non-empty, non-# line as a command, in order."""
    commands = _batch_commands(args.batch)
    results = dev.shell_many(commands, stop_on_error=not args.keep_going, su=args.su)
    if _JSON["on"]:
        print(json.dumps([r.as_dict() for r in results], default=str, indent=2))
    else:
        for cmd, res in zip(commands, results):
            print(f"$ {cmd}")
            _print_command(res)
    return 0 if len(results) == len(commands) and all(r.ok for r in results) else 1


def _logcat_usage_error(args) -> int:
    """2 (after saying why) when these logcat options can't work, else 0.

    Checked before anything connects: a typo must not wait for a device, and
    must never get as far as ``--clear``."""
    import re

    for flag, pattern, flags in (("--grep", args.grep, re.I), ("--match", args.match, 0)):
        if pattern:
            try:
                re.compile(pattern, flags)
            except re.error as exc:
                print(f"ERROR: invalid {flag} pattern: {exc}", file=sys.stderr)
                return 2
    problem = None
    if args.stop_on_match and not args.match:
        problem = "--stop-on-match needs --match REGEX"
    elif args.tail is not None and args.tail < 1:
        problem = "--tail needs at least 1 line"
    elif args.pid is not None and args.package:
        problem = "give --pid or --package, not both"
    if problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 2
    return 0


def _closed_pipe(exc) -> bool:
    """Whoever read our stdout has gone (``| head``): EPIPE, or EINVAL on Windows."""
    import errno

    return isinstance(exc, BrokenPipeError) or getattr(exc, "errno", None) in (
        errno.EPIPE, errno.EINVAL,
    )


def _quiet_stdout() -> None:
    """Point stdout at the null device, so the interpreter's last flush can't
    report the closed pipe all over again ("Exception ignored …")."""
    try:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        pass


def _logcat(dev, args) -> int:
    """`logcat`: stream (or dump) to stdout, live even through a pipe.

    Every line is flushed as it arrives, so ``| findstr``, ``| tee`` and a
    redirect see it at once; a reader that goes away (``| head``) ends the
    stream quietly; Ctrl+C still prints the --match total (exit 130); and
    adb's own failure is an ERROR with exit 1, even when --grep hides every
    line."""
    matched = [0]

    def emit(line):
        sys.stdout.write(line + "\n")
        sys.stdout.flush()

    def count(_line):
        matched[0] += 1

    print("Dumping logcat…" if args.dump else "Streaming logcat (Ctrl+C to stop)…", file=sys.stderr)
    try:
        res = dev.logcat(
            tag=args.tag,
            priority=args.priority,
            filterspecs=args.filter,
            buffers=args.buffer,
            fmt=args.format,
            match=args.match,
            grep=args.grep,
            crashes=args.crashes,
            pid=args.pid,
            package=args.package,
            save_to=args.save,
            stop_on_match=args.stop_on_match,
            clear_first=args.clear,
            dump=args.dump,
            tail=args.tail,
            on_line=emit,
            on_match=count if args.match else None,
        )
    except KeyboardInterrupt:
        return 130
    except OSError as exc:
        if not _closed_pipe(exc):
            raise
        _quiet_stdout()
        return 0
    finally:
        if args.match:
            print(f"\n[{matched[0]} matched lines]", file=sys.stderr)
    code = getattr(res, "exit_code", None)
    if code not in (None, 0):
        detail = " ".join((getattr(res, "stderr", "") or "").split()) or "no error text"
        print(f"ERROR: adb logcat ended with exit {code}: {detail}", file=sys.stderr)
        return 1
    return 0


def _forwarding(dev, args) -> int:
    """`forward` / `reverse`: add a rule (kept until Ctrl+C, or --no-wait), list or remove."""
    forward = args.cmd == "forward"
    name = args.cmd
    if args.list:
        rules = dev.list_forwards() if forward else dev.list_reverses()
        if _JSON["on"]:
            print(json.dumps(rules, indent=2))
        elif rules:
            for rule in rules:
                print(rule)
        else:
            print(f"No {name} rules.", file=sys.stderr)
        return 0
    if args.remove_all:
        ok = dev.remove_all_forwards() if forward else dev.remove_all_reverses()
        return _report(ok, f"removed every {name} rule", f"could not remove every {name} rule")
    if args.remove:
        ok = dev.remove_forward(args.remove) if forward else dev.remove_reverse(args.remove)
        return _report(ok, f"removed {name} {args.remove}", f"could not remove {name} {args.remove}")
    first, second = (args.local, args.remote) if forward else (args.remote, args.local)
    if not (first and second):
        print(f"{name} needs two specs, e.g. tcp:8080 tcp:8080 (or --list, --remove, --remove-all)",
              file=sys.stderr)
        return 2
    handle = dev.forward(first, second) if forward else dev.reverse(first, second)
    if args.no_wait:
        bound = handle.local if forward else handle.remote  # tcp:0 -> the port adb picked
        return _report(True, f"{handle} — stays active; remove it with: turboadb {name} --remove {bound}", "")
    # with --json this is progress: stdout keeps the one document printed at the end
    print(f"{handle}\n{name.capitalize()} active. Ctrl+C to remove it.",
          file=sys.stderr if _JSON["on"] else sys.stdout)
    try:
        _block()
    except KeyboardInterrupt:
        return _report(handle.close(), f"\n{name} {first} {second} removed.",
                       f"\nERROR: could not remove the {name} {first} {second}")
    return 0


def _editor_command(editor: str) -> list:
    """The argv that starts *editor* (a path, or a command line such as
    ``code --wait``), with the program found in PATH's folders.

    On Windows a bare name is looked up with PATHEXT (``code`` is
    ``code.cmd``), which CreateProcess alone never does, and the quotes around
    a quoted path (``"C:\\Program Files\\…\\subl.exe" -w``) are removed —
    kept, they became part of the program name. A bare name is never taken
    from the current folder, where ``shutil.which`` and CreateProcess look
    first (see :func:`turboadb.tools._on_path`): a ``notepad.bat`` lying in
    the folder the command was run in was started with the device's file.
    Raises ValueError when the program can't be found, before anything is
    pulled from the device."""
    import shlex
    import shutil

    if os.path.dirname(editor) and os.path.isfile(editor):
        return [editor]
    words = shlex.split(editor, posix=os.name != "nt")
    if os.name == "nt":
        words = [w[1:-1] if len(w) >= 2 and w[0] == w[-1] == '"' else w for w in words]
    program = None
    if words:
        # with a folder in it, shutil.which looks the name up as it is written
        program = shutil.which(words[0]) if os.path.dirname(words[0]) else _on_path(words[0])
    if not program:
        raise ValueError(
            f"editor {words[0] if words else editor!r} not found — pass --editor, or set "
            "VISUAL or EDITOR"
        )
    return [program] + words[1:]


def _run_editor(command: list, path: str) -> int:
    """Run the editor on *path* and return its exit code. A batch-file editor
    (``code.cmd``) is run by cmd.exe, which would read ``&``, ``|`` or ``^``
    in an unquoted path as its own syntax, so there the path is always
    quoted."""
    if os.name == "nt" and command[0].lower().endswith((".cmd", ".bat")):
        return subprocess.call(f'{subprocess.list2cmdline(command)} "{path}"')
    return subprocess.call(command + [path])


def _edit(dev, args) -> int:
    """`edit PATH`: open a device text file in a local editor and save it back.

    Choosing and running the editor is the CLI's job; the pull / push / restore
    the file mode / clean up dance is :meth:`ADBHandler.edit_file`'s."""
    editor = (args.editor or os.environ.get("VISUAL") or os.environ.get("EDITOR")
              or ("notepad" if os.name == "nt" else "vi"))
    command = _editor_command(editor)
    res = dev.edit_file(args.path, lambda tmp: _run_editor(command, tmp), editor=editor)
    if res["editor_exit"]:
        return _report(False, "", f"the editor exited with {res['editor_exit']}")
    if res["changed"]:
        return _report(True, f"Saved {res['path']}", "")
    return _report(True, f"No changes — {res['path']} was not changed.", "")


def _targets(args) -> int:
    """`targets`: the saved device targets the GUI's sidebar shows."""
    from .gui.sessions import SessionStore

    store = SessionStore()
    action = args.targets_cmd
    if action == "list":
        if _JSON["on"]:
            print(json.dumps(store.sessions, indent=2))
        elif not store.sessions:
            print("No saved targets. Add one with: turboadb targets add NAME usb SERIAL")
        else:
            for s in store.sessions:
                if s["type"] == "network":
                    where = f"{s['host']}:{s['port']}"
                elif s["type"] == "remote":
                    where = f"{s.get('serial') or '(the only device)'} on {s['adb_host']}:{s['adb_port']}"
                else:
                    where = s.get("serial") or "(the only device)"
                print(f"{s['name']:24}  {s['type']:8}  {where}")
        return 0
    if action == "add":
        target = {"name": args.name, "type": args.kind}
        if args.kind == "usb":
            target["serial"] = args.address or ""
        elif args.kind == "network":
            host, port = parse_host_port(args.address or "", 5555)
            if not host:
                raise ValueError("a network target needs HOST[:PORT]")
            target.update(host=host, port=port)
        else:
            host, port = parse_host_port(args.address or "", 5037)
            if not host:
                raise ValueError("a remote target needs the adb server HOST[:PORT]")
            target.update(adb_host=host, adb_port=port, serial=args.remote_serial or "")
        store.save(target)
        return _report(True, f"Saved target {args.name!r} — use it with: turboadb -s @{args.name} …", "")
    if action == "remove":
        if store.get(args.name) is None:
            raise ValueError(f"no saved target named {args.name!r}")
        store.delete(args.name)
        return _report(True, f"Removed target {args.name!r}", "")
    if action == "export":
        count = store.export_to(args.file)
        return _report(True, f"Exported {count} target(s) to {args.file}", "")
    count = store.import_from(args.file)
    return _report(True, f"Imported {count} target(s) from {args.file}", "")


def _record(dev, args) -> int:
    """`record`: Ctrl+C stops the recording EARLY and still pulls a playable
    MP4. --continuous records back-to-back parts past Android's 3-minute cap
    until Ctrl+C. A part that fails after the first one was saved is still an
    error (exit 1) — the parts that made it are listed either way."""
    import threading

    stop = threading.Event()
    done, result = [], {}

    def work():
        try:
            if args.continuous:
                result["paths"] = dev.screen_record_continuous(
                    args.path,
                    part_seconds=180,
                    size=args.size,
                    bit_rate=args.bit_rate,
                    display_id=args.display,
                    stop_event=stop,
                    on_part=done.append,  # what survives a failing later part
                )
            else:
                result["paths"] = [
                    dev.screen_record(
                        args.path,
                        time_limit=args.time_limit,
                        size=args.size,
                        bit_rate=args.bit_rate,
                        display_id=args.display,
                        stop_event=stop,
                    )
                ]
        except BaseException as exc:  # re-raised / reported on the main thread
            result["error"] = exc

    worker = threading.Thread(target=work, name="turboadb-record", daemon=True)
    worker.start()
    if args.continuous:
        print("Recording in 3-minute parts… press Ctrl+C to stop.", file=sys.stderr)
    else:
        print("Recording… press Ctrl+C to stop early.", file=sys.stderr)
    try:
        while worker.is_alive():
            worker.join(0.2)
    except KeyboardInterrupt:
        print("\nStopping the recording and saving it…", file=sys.stderr)
        stop.set()
        # a second Ctrl+C aborts outright: short joins, because on Windows a
        # join without a timeout can't be interrupted
        while worker.is_alive():
            worker.join(0.2)
    paths = [str(p) for p in (result.get("paths") or done)]
    error = result.get("error")
    if error is not None and not paths:
        raise error
    if _JSON["on"]:
        # ONE document, however many parts were recorded
        out = {"ok": error is None, "paths": paths}
        if error is not None:
            out["error"] = str(error)
        print(json.dumps(out, default=str, indent=2))
    else:
        for path in paths:
            print(f"Saved {path}")
        if error is not None:
            print(f"ERROR: {error}", file=sys.stderr)
    return 0 if error is None else 1


def _adb_server_report(adb_path) -> dict:
    """The local adb server, for ``doctor``: its port, protocol, release and
    executable (socket queries only — nothing is started), and the notes the
    GUI logs at launch about an environment that moves the server, or a server
    another adb would keep restarting."""
    from . import tools

    port = tools.local_adb_port()
    protocol = tools.adb_server_version(port)
    status = (tools.adb_server_status(port) or {}) if protocol is not None else {}
    notes = []
    for note in (tools.adb_server_env_note(), tools.describe_adb_server(adb_path, port)):
        if note:
            notes.append({"level": note[0], "text": note[1]})
    return {
        "port": port,
        "protocol": protocol,
        "version": status.get("version"),
        "executable": status.get("executable"),
        "notes": notes,
    }


def _install_report() -> dict:
    """Which TurboADB runs, and the one this Python has installed (for
    ``doctor``; see :func:`turboadb.update.running_copy`)."""
    from . import update

    return update.running_copy()


# --------------------------------------------------------------------------- #
# adb and scrcpy: update, version, tools status
# --------------------------------------------------------------------------- #
def _when(epoch) -> str:
    """An epoch time as the local ``YYYY-MM-DD HH:MM``, or "never"."""
    import time as _time

    if not isinstance(epoch, (int, float)) or epoch <= 0:
        return "never"
    return _time.strftime("%Y-%m-%d %H:%M", _time.localtime(epoch))


def _auto_update_tools() -> None:
    """The once-a-day update before a command that starts scrcpy (see
    ``toolsdl.auto_update``): what it did goes to stderr.  Never fails the
    command."""
    try:
        from . import toolsdl

        res = toolsdl.auto_update(
            notify=lambda m: print(m, file=sys.stderr),
            on_progress=None if _JSON["on"] else _progress_printer(),
        )
    except Exception:
        return
    for result in (res.get("results") or {}).values():
        level, text = toolsdl.describe_update(result)
        if level:
            print(f"[{level}] {text}", file=sys.stderr)


def _update_line(r: dict) -> tuple:
    """``(text, to_stderr)`` for one update_tool / check_tool answer."""
    tool, state = r["tool"], r.get("state")
    before = r.get("before") or "(none)"
    via = {"google": "Google", "github": "GitHub", "winget": "winget"}.get(r.get("via"))
    if state == "updated":
        keeps = tool == "adb" and r.get("via") != "winget"
        text = (f"{tool:7} {before} -> {r.get('after') or '?'}   now {r.get('path')}"
                + (f" (from {via})" if via else "")
                + (" (the adb server keeps running)" if keeps else ""))
        if r.get("note"):
            text += f"\n{'':7} note: {r['note']}"
        return text, False
    if state == "up-to-date":
        return f"{tool:7} {before}   up to date (newest {r.get('latest')})", False
    if state == "update-available":
        return f"{tool:7} {before}   {r.get('latest')} is available: turboadb update {tool}", False
    if state == "missing":
        return f"{tool:7} not installed; newest {r.get('latest') or '?'}: turboadb update {tool}", False
    if state == "not-downloadable":
        return f"{tool:7} {before}   {r.get('error')}", False
    return f"{tool:7} {before}   not updated: {r.get('error')}", True


def _update(args) -> int:
    """``turboadb update [adb|scrcpy|all] [--check] [--force]``."""
    from . import toolsdl

    from .tools import locate

    names = ["adb", "scrcpy"] if args.tool == "all" else [args.tool]
    results = {}

    def event(kind, **fields):  # --json: one event a line, as it happens
        print(json.dumps(dict(event=kind, **fields), default=str), flush=True)

    def json_progress(tool):
        seen = {"percent": None, "install": False}

        def on_progress(percent):
            percent = int(percent)
            if percent == seen["percent"] or (percent % 5 and percent < 100):
                return
            seen["percent"] = percent
            event("progress", tool=tool, stage="download", percent=percent)
            if percent >= 100 and not seen["install"]:
                seen["install"] = True
                event("progress", tool=tool, stage="install", percent=None)

        return on_progress

    for tool in names:
        if _JSON["on"]:
            event("checking", tool=tool)
        if args.check:
            result = toolsdl.check_tool(tool)
        else:
            result = toolsdl.update_tool(
                tool, force=args.force,
                on_progress=json_progress(tool) if _JSON["on"] else _progress(args),
                notify=None if _JSON["on"] else (lambda m: print(m, file=sys.stderr)))
        result["source"] = locate(tool).get("source")
        results[tool] = result
        if _JSON["on"]:
            event("result", **{k: v for k, v in result.items() if k != "tool"}, tool=tool)
    toolsdl.record_update_results(results, full=len(names) == 2 and not args.check)
    failed = [t for t, r in results.items() if r.get("state") in ("failed", "unknown", "busy")]
    if _JSON["on"]:
        event("done", ok=not failed)
        return 1 if failed else 0
    for tool, r in results.items():
        text, to_err = _update_line(r)
        print(text, file=sys.stderr if to_err else sys.stdout)
        if r.get("pinned") and r.get("state") != "not-downloadable":
            print(f"        note: {r['pinned']} is used instead (set on purpose: "
                  f"TURBOADB_{tool.upper()}, or Settings > Tools with \"Use exactly this copy\")")
    return 1 if failed else 0


def _version(args) -> int:
    """``turboadb version [adb|scrcpy|turboadb|all]``."""
    from . import __version__, tools

    rows = {}
    if args.tool in ("turboadb", "all"):
        rows["turboadb"] = {"version": __version__, "path": _here(), "source": None,
                            "error": None}
    for tool in ("adb", "scrcpy"):
        if args.tool in (tool, "all"):
            where = tools.locate(tool)
            rows[tool] = {
                "version": tools.tool_version(tool, where["path"]) if where["path"] else None,
                "path": where["path"], "source": where["source"], "error": where["error"],
                "pinned": where.get("pinned", False), "note": where.get("note"),
            }
    missing = [name for name, row in rows.items() if not row["path"]]
    if _JSON["on"]:
        doc = rows[args.tool] if args.tool != "all" else rows
        print(json.dumps(doc, default=str, indent=2))
        return 3 if missing else 0
    for name, row in rows.items():
        if not row["path"]:
            print(f"{name:8} not found{': ' + row['error'] if row['error'] else ''} "
                  f"(turboadb update {name})", file=sys.stderr)
            continue
        source = f"   ({tools.SOURCE_TEXT.get(row['source'], row['source'])})" if row["source"] else ""
        print(f"{name:8} {row['version'] or '(release unknown)':9} {row['path']}{source}")
        if row.get("note"):
            print(f"{'':8} note: {row['note']}")
    return 3 if missing else 0


def _tools_doctor(args) -> int:
    """``turboadb tools doctor``: why updates can or cannot reach Google and
    GitHub here (see netdoctor).  Exit 0 when adb and scrcpy can both be
    updated by one way or another, 1 otherwise."""
    from . import netdoctor

    if not _JSON["on"]:
        print("Looking at Google and GitHub from here (reads only, about a minute)…",
              file=sys.stderr, flush=True)
    report = netdoctor.run()
    if _JSON["on"]:
        print(json.dumps(report, default=str, indent=2))
    else:
        print(netdoctor.text(report))
    return 0 if report["ok"] else 1


def _tools_status_text(report: dict) -> str:
    """``turboadb tools status`` for a person (see toolsdl.tools_report)."""
    lines = []
    own = report["turboadb"]
    lines.append(f"TurboADB {own['version']} - adb and scrcpy (tools folder {report['tools_folder']})")
    auto = report["auto_update"]
    if auto["enabled"] and not auto["last_check"]:
        lines.append(f"Automatic updates: on (every {auto['interval_hours']} h) - not run yet; "
                     "the next GUI start or scrcpy / audio command runs it")
    elif auto["enabled"]:
        lines.append(f"Automatic updates: on (every {auto['interval_hours']} h) - last check "
                     f"{_when(auto['last_check'])}, next after {_when(auto['next_check'])}")
    else:
        lines.append(f"Automatic updates: off ({auto['why_off']})")
    state_text = {"up-to-date": "up to date", "update-available": "UPDATE AVAILABLE",
                  "unknown": "not checked yet (turboadb tools status --check)",
                  "not-found": "NOT FOUND (turboadb update)",
                  "older-in-use": "AN OLDER COPY RUNS (set on purpose: used exactly)",
                  "not-downloadable": "TurboADB downloads none for this machine"}
    for tool in ("adb", "scrcpy"):
        r = report[tool]
        lines.append("")
        if r["path"]:
            lines.append(f"{tool:7} {r['version'] or '(release unknown)':8} {r['path']}")
            lines.append(f"{'':7} from    {r['source_text']}")
        else:
            lines.append(f"{tool:7} not found{': ' + r['error'] if r['error'] else ''}")
        latest = r["latest"] or "?"
        lines.append(f"{'':7} latest  {latest} - {state_text.get(r['state'], r['state'])}")
        if r.get("latest_error"):
            lines.append(f"{'':7}         why: {r['latest_error']}")
        names = {"google": "Google", "github": "GitHub", "winget": "winget"}
        for source, newest in (r.get("latest_by_source") or {}).items():
            why = (r.get("source_errors") or {}).get(source)
            lines.append(f"{'':7}         {names.get(source, source)}: {newest or '?'}"
                         + (f" ({why})" if why and not newest else ""))
        if r["state"] == "older-in-use" and r.get("newest_other"):
            lines.append(f"{'':7}         {r['newest_other']} is on this PC (below): untick \"Use "
                         "exactly this copy\" in Settings > Tools / clear TURBOADB_"
                         + tool.upper() + " to use it")
        if not r["downloadable"]:
            lines.append(f"{'':7}         TurboADB downloads no {tool} for this machine")
        if r["note"]:
            lines.append(f"{'':7} note    {r['note']}")
        if tool == "adb":
            server = report["adb_server"]
            if not server["running"]:
                lines.append(f"{'':7} server  not running on port {server['port']}")
            else:
                what = f"adb {server['version']}" if server["version"] else f"protocol {server['protocol']}"
                where = f" ({server['executable']})" if server["executable"] else ""
                tail = "" if server["same_as_adb"] or not server["executable"] else (
                    ": another copy; it runs the adb above from its next start")
                lines.append(f"{'':7} server  port {server['port']} runs {what}{where}{tail}")
        for index, other in enumerate(r["others"]):
            relation = {"older": "older, not used", "same": "same release, not used",
                        "newer": "NEWER, not used", "unknown": "not used"}[other["relation"]]
            head = "others " if index == 0 else ""
            lines.append(f"{'':7} {head:7} {other['version'] or '?':8} {other['path']}   "
                         f"({other['source_text']}) {relation}")
    return "\n".join(lines)


def _tools_status(args) -> int:
    """``turboadb tools status [--check]``."""
    from . import toolsdl

    report = toolsdl.tools_report(check=args.check)
    if _JSON["on"]:
        print(json.dumps(report, default=str, indent=2))
    else:
        print(_tools_status_text(report))
    return 0 if report["adb"]["path"] and report["scrcpy"]["path"] else 3


# --------------------------------------------------------------------------- #
# scrcpy and audio: started for real, or scrcpy's own error
# --------------------------------------------------------------------------- #
def _exit_code_for(state: str, kind: str) -> int:
    """124 for a start that ran out of time, 4 for a device that gives no
    audio (or whose audio capture failed), else 1."""
    from .scrcpy import AUDIO_FAILURES

    if state == "timeout":
        return 124
    return 4 if kind in AUDIO_FAILURES else 1


def _scrcpy(args, dev, opts) -> int:
    """``turboadb scrcpy``: start it, report it started only once it really
    has (else scrcpy's own error and a failing exit code), and with --wait
    follow it to its end."""
    import time as _time

    from .scrcpy import new_session_log

    human = not _JSON["on"]
    if getattr(args, "compat", False):
        print("note: --compat is no longer needed and changes nothing: scrcpy runs with its "
              "own defaults", file=sys.stderr)
    sess = dev.mirror(opts, log_path=args.log or new_session_log())
    info = {"scrcpy": {"path": sess.scrcpy_path, "version": sess.scrcpy_version},
            "adb": {"path": sess.adb_path, "version": sess.adb_version},
            "command": list(sess.command)}

    def relay(line):
        print(line, file=sys.stderr)

    if human:
        print(f"scrcpy {sess.scrcpy_version or '(release unknown)'} ({sess.scrcpy_path}), "
              f"adb {sess.adb_version or '(release unknown)'} ({sess.adb_path})", file=sys.stderr)
        print("running: " + subprocess.list2cmdline(sess.command), file=sys.stderr)
    try:
        outcome = sess.wait_started(args.start_timeout, 1.5, on_line=relay if human else None)
    except KeyboardInterrupt:
        sess.stop(timeout=3.0)
        return 130
    if not outcome["ok"]:
        if sess.running:
            sess.stop(timeout=3.0)
        if human:
            code = outcome.get("exit_code")
            said = f" (exit code {code})" if code is not None else ""
            print(f"ERROR: scrcpy did not start{said}: {outcome.get('error')}", file=sys.stderr)
        else:
            doc = {"ok": False, "event": "failed"}
            doc.update({k: outcome.get(k) for k in ("state", "kind", "error", "exit_code",
                                                     "device", "output")})
            doc.update(info)
            print(json.dumps(doc, default=str), flush=True)
        return _exit_code_for(outcome["state"], outcome.get("kind") or "")
    device = outcome.get("device")
    if human:
        print(f"scrcpy started (pid {sess.pid}){' on ' + device if device else ''}. "
              "Close its window to end.")
    else:
        doc = {"ok": True, "event": "started", "result": {"pid": sess.pid}, "pid": sess.pid,
               "device": device}
        doc.update(info)
        print(json.dumps(doc, default=str), flush=True)
    if not args.wait:
        return 0
    try:
        while sess.running:
            for line in sess.new_lines():
                if human:
                    relay(line)
            _time.sleep(0.1)
    except KeyboardInterrupt:
        sess.stop(timeout=5.0)
    code = sess.wait()
    ended = sess.outcome(code)
    if human:
        for line in sess.new_lines():
            relay(line)
        if code:
            print(f"scrcpy ended with exit code {code}: {ended['error']}", file=sys.stderr)
    else:
        print(json.dumps({"ok": not code, "event": "ended", "exit_code": code,
                          "error": ended["error"] if code else None,
                          "kind": (ended["kind"] or None) if code else None}, default=str),
              flush=True)
    return code or 0


def _stdin_is_pipe() -> bool:
    """Whether stdin is a pipe (another program started this one with one)."""
    try:
        fd = sys.stdin.fileno()
    except (AttributeError, OSError, ValueError):
        return False
    if os.name == "nt":
        try:
            import ctypes
            import msvcrt

            handle = msvcrt.get_osfhandle(fd)
            return ctypes.windll.kernel32.GetFileType(handle) == 3  # FILE_TYPE_PIPE
        except Exception:
            return False
    import stat

    try:
        mode = os.fstat(fd).st_mode
    except OSError:
        return False
    return stat.S_ISFIFO(mode) or stat.S_ISSOCK(mode)


def _stop_requests():
    """An Event set when this command is asked to stop: a line ``stop`` (or
    ``q``) on stdin, the end of stdin when it is a pipe (the program that
    started this one closed it, or ended), Ctrl+Break (Windows) or SIGTERM."""
    import signal
    import threading

    event = threading.Event()
    for name in ("SIGBREAK", "SIGTERM"):
        number = getattr(signal, name, None)
        if number is not None:
            try:
                signal.signal(number, lambda *_a: event.set())
            except (ValueError, OSError):
                pass  # not the main thread
    stream = sys.stdin
    pipe = _stdin_is_pipe()
    try:
        interactive = bool(stream) and stream.isatty()
    except (AttributeError, ValueError):
        interactive = False
    if not (pipe or interactive):
        return event

    def read():
        try:
            for line in stream:
                if line.strip().lower() in ("stop", "q", "quit", "exit"):
                    event.set()
                    return
        except (OSError, ValueError):
            return
        if pipe:
            event.set()

    threading.Thread(target=read, name="turboadb-stop-on-stdin", daemon=True).start()
    return event


# How many events `turboadb audio` holds for a reader that falls behind
# before it drops level and log events (see _audio).
_AUDIO_EVENT_BACKLOG = 2000


def _audio(args, dev) -> int:
    """``turboadb audio``: the device's playback audio, recorded by scrcpy
    with no window (see turboadb.audio)."""
    import threading

    from .audio import AudioCaptureError

    json_on = _JSON["on"]
    lock = threading.Lock()
    # With the samples on stdout, stdout carries nothing else: every message
    # and event goes to stderr.
    to_stdout = args.pcm_out == "-"
    say = sys.stderr if to_stdout else sys.stdout
    pcm_out = None
    if to_stdout:
        pcm_out = sys.stdout.buffer
    elif args.pcm_out:
        pcm_out = args.pcm_out

    # Events are written by a thread of their own: a reader that does not keep
    # up with stderr (or stdout) must never stall the samples.  When it falls
    # far behind, level and log events are dropped, never the others.
    import queue

    pending = queue.Queue(maxsize=_AUDIO_EVENT_BACKLOG)

    def writer():
        while True:
            ev = pending.get()
            if ev is None:
                return
            try:
                show(ev)
            except (OSError, ValueError):
                pass

    def emit(ev):
        try:
            pending.put_nowait(ev)
        except queue.Full:
            if ev["event"] not in ("level", "log"):
                pending.put(ev)  # (the writer is draining it)

    def show(ev):
        if json_on:
            with lock:
                print(json.dumps(ev, default=str), file=say, flush=True)
            return
        kind = ev["event"]
        if kind == "starting":
            print(f"scrcpy {ev['scrcpy']['version'] or '(release unknown)'} ({ev['scrcpy']['path']}), "
                  f"adb {ev['adb']['version'] or '(release unknown)'} ({ev['adb']['path']})",
                  file=sys.stderr)
            print("running: " + subprocess.list2cmdline(ev["command"]), file=sys.stderr)
        elif kind == "log":
            print(ev["line"], file=sys.stderr)
        elif kind == "started":
            where = [ev["out"]] if ev.get("out") else []
            if to_stdout:
                where.append("stdout")
            elif args.pcm_out:
                where.append(args.pcm_out)
            if ev.get("pcm_port"):
                where.append(f"127.0.0.1:{ev['pcm_port']}")
            sample = (f", {ev['rate']} Hz {ev['channels']} ch {ev['sample_format']}"
                      if ev.get("rate") else "")
            print(f"Capturing the playback audio of {ev.get('device') or 'the device'} to "
                  f"{', '.join(where)} ({ev['format']}{sample}). Ctrl+C or a line 'stop' ends it.",
                  file=say, flush=True)
        elif kind == "warning":
            print(f"WARNING: {ev['message']}", file=sys.stderr)
        elif kind == "failed":
            code = ev.get("exit_code")
            said = f" (exit code {code})" if code is not None else ""
            print(f"ERROR: scrcpy could not capture the audio{said}: {ev['error']}",
                  file=sys.stderr)
        elif kind == "ended":
            if ev["ok"]:
                saved = f"Saved {ev['out']}" if ev.get("out") else "Ended"
                print(f"{saved} ({ev['seconds']:g} s of audio)", file=say, flush=True)
            else:
                print(f"ERROR: the capture ended (exit code {ev['exit_code']}): {ev['error']}",
                      file=sys.stderr)

    capture = dev.capture_audio(
        args.out, start=False, format=args.format, play=args.play, duration=args.duration,
        on_event=emit, level_interval=(args.levels / 1000.0) if json_on else 0.0,
        pcm_port=args.pcm_port, pcm_out=pcm_out, rate=args.rate, channels=args.channels,
    )
    printer = threading.Thread(target=writer, name="turboadb-audio-events", daemon=True)
    printer.start()

    def finished(code):
        try:  # everything said before it, then the writer ends
            pending.put(None, timeout=10.0)
        except queue.Full:
            pass  # nobody reads what it writes: it goes with the process
        printer.join(10.0)
        return code

    stop = _stop_requests()
    try:
        capture.start(timeout=args.start_timeout)
    except AudioCaptureError as exc:
        return finished(_exit_code_for("timeout" if exc.kind == "timeout" else "failed", exc.kind))
    except KeyboardInterrupt:
        capture.stop()
        return finished(130)
    except BaseException:
        finished(None)
        raise
    try:
        while capture.wait(0.2) is None:
            if stop.is_set():
                capture.stop()
                break
    except KeyboardInterrupt:
        capture.stop()
    result = capture.result or capture.wait(15.0)
    if not result:
        return finished(1)
    if result["ok"]:
        return finished(0)
    return finished(_exit_code_for("failed", result.get("kind") or ""))


def main(argv=None) -> int:
    _make_output_crashproof()
    parser = build_parser()
    try:  # optional shell tab-completion (pip install
        import argcomplete  # argcomplete + activate-global-python-argcomplete)

        argcomplete.autocomplete(parser)
    except ImportError:
        pass
    argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(argv)
    cmd = args.cmd
    _JSON["on"] = bool(getattr(args, "json", False))
    if cmd == "gui":
        # Before the CLI's logging and tool fetch. The GUI keeps its own log: a
        # stderr handler echoed every event of the session to the console, and
        # under pythonw (the shortcut, the restart after an update) failed on
        # each one. And it fetches adb AND scrcpy itself, with a progress
        # dialog, once its window is up: a fetch here held the window back
        # and, having fetched only adb, kept the GUI's own from getting scrcpy.
        return launch_gui(_gui_arguments(args))
    _configure_logging()

    problem = _usage_error(args, argv)
    if problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 2
    problem = _missing_explicit_tool(args)
    if problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 3

    # Auto-fetch ONLY when a tool this command needs is missing. Upgrading an
    # existing adb stops the running server (dropping every device session), so
    # upgrades happen only via upgrade-tools / self-update — never as a side
    # effect of an ordinary command.
    # 'serve' is excluded too: the SYSTEM scheduled task runs it under another
    # profile, where a fetch drops a SECOND adb into that profile and binds port
    # 5037 with it — the classic cause of Windows device disconnects. Better to
    # fail loudly there than to serve devices with a stranger's adb.
    if cmd not in _NO_DEVICE_COMMANDS + ("serve",):
        try:
            need_scrcpy = cmd in _SCRCPY_COMMANDS and not scrcpy_available(
                getattr(args, "scrcpy_path", None)
            )
            if need_scrcpy or not adb_available(getattr(args, "adb_path", None)):
                from . import toolsdl

                toolsdl.ensure_tools(
                    notify=lambda m: print(m, file=sys.stderr),
                    on_progress=_progress_printer(),
                    scrcpy=need_scrcpy,
                )
        except Exception:
            pass
    # Once a day (and only then) the commands that start scrcpy first bring
    # adb and scrcpy to their newest releases: never stopping the adb server.
    if cmd in _SCRCPY_COMMANDS and not getattr(args, "no_auto_update", False):
        _auto_update_tools()

    try:
        if cmd == "update":
            return _update(args)
        if cmd == "version":
            return _version(args)
        if cmd == "tools" and getattr(args, "tools_cmd", None) == "doctor":
            return _tools_doctor(args)
        if cmd == "tools":
            return _tools_status(args)

        if cmd == "doctor":
            from . import tools

            d = dict(tools.diagnose())
            d["adb_server"] = _adb_server_report(d["adb_path"])
            d["turboadb"] = _install_report()
            if _JSON["on"]:
                print(json.dumps(d, default=str, indent=2))
                return 0 if d["adb"] else 1
            # A path set on purpose that names nothing is to be corrected:
            # say why, not where to download one
            print(f"adb      : {d['adb'] or 'NOT FOUND'}")
            print(f"           {d['adb_path'] or d.get('adb_error') or tools.ADB_DOWNLOAD}")
            print(f"scrcpy   : {'found at ' + d['scrcpy_path'] if d['scrcpy'] else 'NOT FOUND'}")
            if not d["scrcpy"]:
                print(f"           {d.get('scrcpy_error') or tools.SCRCPY_DOWNLOAD}")
            server = d["adb_server"]
            if server["protocol"] is None:
                print(f"server   : not running on port {server['port']}")
            else:
                release = f"adb {server['version']}, " if server["version"] else ""
                print(f"server   : port {server['port']}, {release}protocol {server['protocol']}")
                if server["executable"]:
                    print(f"           {server['executable']}")
            copy = d["turboadb"]
            print(f"turboadb : {copy['version']}")
            print(f"           {copy['path']}")
            notes = [(note["level"], note["text"]) for note in server["notes"]]
            if copy["note"]:
                notes.append(("WARNING", f"{copy['note']}. The shortcuts and self-update work on "
                                         "the TurboADB installed in this Python, not on this one."))
            for level, text in notes:
                print(f"\n[{level}] {text}")
            if ((not d["adb"] and not d.get("adb_error"))
                    or (not d["scrcpy"] and not d.get("scrcpy_error"))):
                print(
                    "\nTip: run  turboadb fetch-tools  to install what's missing"
                )
            return 0 if d["adb"] else 1

        if cmd == "fetch-tools":
            from . import toolsdl

            want_adb = not args.scrcpy_only
            want_scrcpy = not args.adb_only
            print("Installing adb and scrcpy …" if want_adb and want_scrcpy
                  else f"Installing {'adb' if want_adb else 'scrcpy'} …", file=sys.stderr)
            res = toolsdl.fetch_tools(
                adb=want_adb,
                scrcpy=want_scrcpy,
                force=args.force,
                on_progress=_progress(args),
            )
            if _JSON["on"]:
                print(json.dumps(res, default=str, indent=2))
                return 0 if (res.get("adb") or res.get("scrcpy")) else 1
            if res.get("adb"):
                print(f"adb    -> {res['adb']}")
            if res.get("scrcpy"):
                print(f"scrcpy -> {res['scrcpy']}")
            for tool, err in res.get("errors", {}).items():
                print(f"{tool}: {err}", file=sys.stderr)
            return 0 if (res.get("adb") or res.get("scrcpy")) else 1

        if cmd == "upgrade-tools":
            from . import toolsdl

            checks = toolsdl.check_updates()
            supported = [t for t in ("adb", "scrcpy") if checks[t].get("supported", True)]
            if not _JSON["on"]:
                for tool in ("adb", "scrcpy"):
                    c = checks[tool]
                    if tool not in supported:
                        state = "not downloadable on this OS (use your package manager)"
                    elif c["upgrade"] is False:
                        state = "up to date"
                    elif c["upgrade"]:
                        state = "UPDATE AVAILABLE"
                    else:
                        state = "unknown (couldn't check)"
                    print(f"{tool:7}: installed={c['installed']}  latest={c['latest']}  -> {state}")
            if args.check:
                if _JSON["on"]:
                    print(json.dumps(checks, default=str, indent=2))
                return 0
            if not any(checks[t]["upgrade"] is True for t in supported):
                # a failed check is NOT "everything is current"
                unknown = [t for t in supported if checks[t]["upgrade"] is None]
                if _JSON["on"]:
                    print(json.dumps({"updated": {}, "checks": checks}, default=str, indent=2))
                elif unknown:
                    print(
                        f"\nCouldn't check {', '.join(unknown)} for updates "
                        f"(network / rate limit) — try again in a while.",
                        file=sys.stderr,
                    )
                else:
                    print("\nEverything is current — nothing to download.")
                return 1 if unknown else 0
            res = toolsdl.upgrade_tools(
                notify=lambda m: print(m, file=sys.stderr),
                on_progress=_progress(args),
                checks=checks,  # don't query the version sources a second time
            )
            if _JSON["on"]:
                print(json.dumps(res, default=str, indent=2))
                return 1 if res.get("errors") else 0
            for tool, path in res.get("updated", {}).items():
                print(f"updated {tool} -> {path}")
            for tool, err in res.get("errors", {}).items():
                print(f"{tool}: {err}", file=sys.stderr)
            return 1 if res.get("errors") else 0

        if cmd == "gui":
            return launch_gui(_gui_arguments(args))

        if cmd == "shortcut":
            return create_shortcut([])

        if cmd == "targets":
            return _targets(args)

        if cmd == "deploy-serve":
            from . import remote_deploy

            pw = remote_deploy.resolve_password(
                args.password, from_stdin=args.password_stdin, user=args.user
            )
            rc = remote_deploy.deploy_serve(
                args.hosts,
                args.user,
                pw,
                update=not args.no_update,
                port=args.port,
                winrm_port=args.winrm_port or (5986 if args.ssl else 5985),
                use_ssl=args.ssl,
                test_only=args.test,
                # with --json the running commentary belongs on stderr, so
                # stdout stays one parsable document
                on_status=lambda m: print(m, file=sys.stderr if _JSON["on"] else sys.stdout),
            )
            if _JSON["on"]:
                print(json.dumps({"ok": rc == 0, "hosts": args.hosts}, indent=2))
            return rc

        if cmd == "self-update":
            from . import update as _upd

            if args.check:
                current, latest = _upd.current_version(), _upd.latest_release()
                newer = bool(latest) and _upd.is_newer(latest)
                if _JSON["on"]:
                    print(json.dumps({"current": current, "latest": latest, "update_available": newer}))
                elif not latest:
                    print(f"TurboADB {current} — couldn't reach GitHub to check for a newer version.")
                elif newer:
                    print(f"TurboADB {latest} is available (installed: {current}). Run: turboadb self-update")
                else:
                    print(f"TurboADB {current} is the latest version.")
                return 0 if latest else 1
            blocker = _upd.self_update_blocker()
            if blocker:
                message = f"Can't update this TurboADB with pip: {blocker}."
                if _JSON["on"]:
                    print(json.dumps({"ok": False, "old": _upd.current_version(), "new": None,
                                      "error": message}, indent=2))
                else:
                    print(message, file=sys.stderr)
                    print("adb and scrcpy update with: turboadb upgrade-tools", file=sys.stderr)
                return 1
            latest = _upd.latest_release()
            newer = bool(latest) and _upd.is_newer(latest)
            if latest and not newer:
                print(
                    f"TurboADB {_upd.current_version()} is already the latest; "
                    f"refreshing adb/scrcpy…",
                    file=sys.stderr,
                )
            # Pinned to the newest release, and a run that installs nothing
            # newer is a failure — unless no release is newer (or GitHub couldn't
            # be asked), when refreshing adb and scrcpy is the point.
            res = _upd.run_upgrade(
                notify=lambda m: print(m, file=sys.stderr),
                expected=latest if newer else None,
                allow_unchanged=not newer,
            )
            if _JSON["on"]:
                print(json.dumps(res, default=str, indent=2))
                return 0 if res.get("ok") else 1
            if not res.get("ok"):
                print(f"Update failed: {res.get('error')}", file=sys.stderr)
                return 1
            bits = [
                b
                for b in (
                    f"adb {res['adb']}" if res.get("adb") else None,
                    f"scrcpy {res['scrcpy']}" if res.get("scrcpy") else None,
                )
                if b
            ]
            tools_text = f"  ({', '.join(bits)})" if bits else ""
            if res.get("unchanged"):
                print(f"TurboADB {res.get('new')} is already up to date{tools_text}")
            else:
                print(f"Updated to TurboADB {res.get('new')}{tools_text}")
            return 0

        if cmd == "devices":
            # through _config, so -s @saved-name lists ITS server, not the local one
            cfg = _config(args, serial=None)
            try:
                devs = _server_devices(cfg)
            except ConnectionError as exc:
                print(f"ERROR: {exc}", file=sys.stderr)
                return 1
            if _JSON["on"]:
                print(json.dumps([d.__dict__ for d in devs], default=str, indent=2))
            elif not devs:
                where = (
                    f"the adb server at {cfg.adb_server_host}:{cfg.adb_server_port}"
                    if cfg.adb_server_host
                    else "USB"
                )
                print(
                    f"No devices found on {where}. Plug in (enable USB "
                    f"debugging), or:  turboadb connect HOST:PORT"
                )
            else:
                for d in devs:
                    print(d)
            return 0

        if cmd == "discover":
            from .devices import mdns_devices

            # The adb server does the discovery, so ask the one --adb-host or
            # -s @saved-remote selects: the server --connect then connects
            # through, which can reach what it found on its own network.
            cfg = _config(args, serial=None)
            found = mdns_devices(
                cfg.adb_path, server_host=cfg.adb_server_host, server_port=cfg.adb_server_port
            )
            if _JSON["on"]:
                print(json.dumps(found, indent=2))
            elif not found:
                where = (
                    f"by the adb server at {cfg.adb_server_host}:{cfg.adb_server_port}"
                    if cfg.adb_server_host
                    else "on the LAN"
                )
                print(
                    f"No Wireless-debugging devices found {where}.\n"
                    "On the device: Settings > Developer options > Wireless "
                    "debugging (Android 11+). Pairing entries need "
                    "'turboadb pair' first."
                )
            else:
                for d in found:
                    print(f"{d['address']:22}  {d['service']:8}  {d['name']}")
                if not args.connect:
                    print(
                        f"\n[{len(found)} service(s)]  ·  connect ones are ready "
                        f"for:  turboadb connect HOST:PORT  (or discover --connect)",
                        file=sys.stderr,
                    )
            if args.connect:
                rc = 0
                handler = _handler(args, serial=None)
                for d in found:
                    if d.get("service") != "connect":
                        continue
                    host, port = parse_host_port(d["address"], 5555)
                    try:
                        print(handler.connect_tcp(host, port), file=sys.stderr)
                    except ADBError as exc:
                        print(f"{d['address']}: {exc}", file=sys.stderr)
                        rc = 1
                return rc
            return 0

        if cmd == "stop-server":
            stopped = _handler(args, serial=None).stop_server()
            return _report(stopped, "adb server stopped", "the adb server is still running")
        if cmd == "restart-server":
            r = _handler(args, serial=None).restart_server()
            _result(r.text or r.stderr.strip() or "ADB server restarted.")
            return 0

        if cmd == "serve":
            from .devices import (
                start_shared_server,
                stop_shared_server,
                server_is_shared,
                install_startup,
                uninstall_startup,
                open_firewall,
                install_serve_task,
                uninstall_serve_task,
            )
            from .scrcpy import TUNNEL_PORT_FIREWALL_RANGE
            from .tools import local_adb_port

            # --port, else the shared --adb-port (which serve used to ignore).
            # The port the server really listens on: ANDROID_ADB_SERVER_PORT
            # moves the default 5037 (start_shared_server follows it too).
            asked = args.port if args.port is not None else args.adb_port
            port = local_adb_port(asked)
            said = {"out": [], "err": []}

            def _say(msg, err=False):
                if _JSON["on"]:  # one document at the end instead (_done)
                    said["err" if err else "out"].append(str(msg))
                    return
                # at Windows login we run under pythonw (no console / stdout=None)
                try:
                    print(msg, file=sys.stderr if err else sys.stdout)
                except Exception:
                    pass

            def _done(rc):
                if _JSON["on"]:
                    doc = {"ok": rc == 0, "port": port, "messages": said["out"]}
                    if said["err"]:
                        doc["errors"] = said["err"]
                    try:
                        print(json.dumps(doc, indent=2))
                    except Exception:
                        pass
                return rc

            if args.status:
                shared = server_is_shared(port=asked)
                if _JSON["on"]:
                    print(json.dumps({"port": port, "shared": shared}))
                else:
                    _say(f"adb server on port {port}: "
                         + ("shared on the network" if shared else "not shared"))
                return 0
            if args.stop:
                _say(stop_shared_server(port=asked, adb_path=args.adb_path))
                return _done(0)
            if args.uninstall_startup:
                a = uninstall_startup()
                try:
                    b = uninstall_serve_task()
                except RuntimeError as exc:
                    # the task is still there: never "no auto-start was installed"
                    if a:
                        _say("Removed the login auto-start.")
                    _say(f"Could not remove auto-start: {exc}. Run this command again "
                         "as Administrator.", err=True)
                    return _done(1)
                _say("Removed auto-start." if (a or b) else "No auto-start was installed.")
                return _done(0)
            _say(start_shared_server(port=asked, adb_path=args.adb_path))
            # open BOTH the adb port and scrcpy's video-tunnel port so a remote
            # laptop can mirror this PC's device
            _say(open_firewall((port, TUNNEL_PORT_FIREWALL_RANGE)))
            rc = 0
            # The auto-starts pin the adb the server was just started with: left
            # to find their own, they could restart it with another version.
            if args.startup_task:
                try:
                    name = install_serve_task(port=asked, adb_path=args.adb_path)
                    _say(
                        f"Installed startup Scheduled Task '{name}' (runs at "
                        f"system startup, headless — survives logoff)."
                    )
                except Exception as exc:
                    _say(f"Could not install startup task (need admin): {exc}", err=True)
                    rc = 1
            if args.install_startup:
                try:
                    path = install_startup(port=asked, adb_path=args.adb_path)
                    _say(f"Installed login auto-start: {path}")
                except Exception as exc:
                    _say(f"Could not install login auto-start: {exc}", err=True)
                    rc = 1
            if not (args.startup_task or args.install_startup):
                _say(
                    "Other machines can now connect with TurboADB -> Remote, "
                    "using this PC's IP/hostname.\n"
                    "Tip: add  --startup-task  so it runs headless at every "
                    "startup (best for remote/RDP hosts)."
                )
            return _done(rc)

        if cmd == "connect":
            host, port = parse_host_port(args.hostport, 5555)
            if not host:
                print(f"Error: invalid host:port '{args.hostport}'", file=sys.stderr)
                return 1
            _result(_handler(args, serial=None).connect_tcp(host, port))
            return 0

        if cmd == "disconnect":
            res = _handler(args, serial=None).adb(
                "disconnect", *([args.hostport] if args.hostport else [])
            )
            detail = "\n".join(p for p in (res.text, res.stderr.strip()) if p)
            if not res.ok or "error" in detail.lower():
                return _report(False, "", detail or f"adb disconnect failed (exit {res.exit_code})")
            _result(res.text or "disconnected")
            return 0

        if cmd == "pair":
            hp = args.hostport
            host, port = parse_host_port(hp)
            if not host or port is None:
                return _report(
                    False, "",
                    f"invalid host:port for pair: '{hp}' "
                    f"(format: host:port, e.g. 192.168.1.50:41235)",
                )
            _result(_handler(args, serial=None).pair(host, port, args.code))
            return 0

        if cmd == "shell" and args.all:
            return _shell_all(args)
        if cmd == "logcat" and _logcat_usage_error(args):
            return 2

        # everything below operates on a device handler
        dev = _handler(args)
        if cmd == "audio":
            return _audio(args, dev)
        if cmd == "scrcpy":
            # scrcpy doesn't need our connect() handshake, but a network target
            # must be known to the adb server before scrcpy can find it
            cfg = dev.config
            if cfg.host and not cfg.is_remote_server:
                joined = dev.connect_tcp(cfg.host, cfg.port, safe=True)
                if not joined:
                    print(f"Warning: {joined.error}", file=sys.stderr)
            opts = ScrcpyOptions(
                max_size=args.max_size,
                bit_rate=args.bit_rate,
                max_fps=args.max_fps,
                display_id=args.display_id,
                video_codec=args.video_codec,
                render_driver=args.render_driver,
                crop=args.crop,
                keyboard_mode=args.keyboard,
                force_adb_forward=args.force_adb_forward,
                no_audio=args.no_audio,
                audio_source=args.audio_source,
                audio_codec=args.audio_codec,
                audio_bit_rate=args.audio_bit_rate,
                audio_buffer=args.audio_buffer,
                audio_output_buffer=args.audio_output_buffer,
                audio_dup=args.audio_dup,
                require_audio=args.require_audio,
                record=args.record,
                record_format=args.record_format,
                no_playback=args.no_playback,
                stay_awake=args.stay_awake,
                turn_screen_off=args.turn_screen_off,
                show_touches=args.show_touches,
                no_control=args.no_control,
                fullscreen=args.fullscreen,
                always_on_top=args.always_on_top,
                window_borderless=args.window_borderless,
                window_title=args.window_title,
                video_source=args.video_source,
                camera_facing=args.camera_facing,
                camera_size=args.camera_size,
            )
            if args.automotive_audio:
                opts.use_automotive_audio()
            return _scrcpy(args, dev, opts)

        # these work while the device is offline, unauthorized or rebooting
        if cmd == "state":
            _result(dev.get_state())
            return 0
        if cmd == "serialno":
            _result(dev.get_serialno())
            return 0
        if cmd == "wait":
            dev.wait_for_device(args.seconds)
            return _report(True, "device online", "")
        if cmd == "adb":
            words = _words(args.adb_args)
            if not words:
                print("adb needs arguments, e.g.: turboadb -s SERIAL adb -- get-state", file=sys.stderr)
                return 2
            if _JSON["on"]:
                # the output goes into the one JSON document, so it is collected
                try:
                    res = dev.adb(*words)
                except ADBTimeoutError as exc:
                    if exc.result is None:
                        raise
                    return _print_timed_out(exc)
                print(json.dumps(res.as_dict(), default=str, indent=2))
                return res.exit_code
            # As adb itself runs it: output as it arrives (a logcat, a slow
            # install, wait-for-device), exec-out bytes intact, prompts answered.
            # Collected, nothing showed until the end and the 60 s command
            # timeout threw all of it away.
            return dev.run_attached(words, timeout=_attached_timeout(args))

        dev.connect()
        rc = 0

        if cmd == "info":
            _output(args, dev.device_info())
        elif cmd == "shell":
            if args.batch:
                return _shell_batch(dev, args)
            command = " ".join(_words(args.command)).strip()
            if not command:
                if _JSON["on"] or not sys.stdin.isatty():
                    print("No command given (an interactive shell needs a terminal).", file=sys.stderr)
                    return 2
                return dev.interactive_shell()
            if not _JSON["on"]:
                # shown as it is written, as `adb shell` does: a ping, top or
                # logcat streams instead of arriving all at once at the end
                return dev.interactive_shell(command, su=args.su, timeout=_attached_timeout(args))
            try:
                res = dev.shell(command, su=args.su)
            except ADBTimeoutError as exc:
                if exc.result is None:
                    raise
                return _print_timed_out(exc)
            _output(args, res)
            return res.exit_code
        elif cmd == "logcat":
            rc = _logcat(dev, args)
        elif cmd == "logcat-clear":
            rc = _report(dev.logcat_clear(), "logcat buffers cleared.", "could not clear logcat")
        elif cmd == "push":
            _output(args, dev.push(args.local, args.remote, on_progress=_progress(args)))
        elif cmd == "pull":
            _output(args, dev.pull(args.remote, args.local, on_progress=_progress(args)))
        elif cmd == "ls":
            entries = dev.list_dir(args.path)
            if _JSON["on"]:
                print(json.dumps(entries, indent=2))
            elif not entries:
                print(f"{args.path} is empty.", file=sys.stderr)
            else:
                for e in entries:
                    name = e["name"] + ("/" if e["is_dir"] else "")
                    print(f"{e['permissions']:10}  {e['owner']:20}  {e['size_text']:>9}  "
                          f"{e['modified']:16}  {name}")
        elif cmd == "mkdir":
            made = [dev.make_dir(p) for p in args.paths]
            rc = _report(True, "created " + ", ".join(made), "")
        elif cmd == "touch":
            made = [dev.touch(p) for p in args.paths]
            rc = _report(True, "created " + ", ".join(made), "")
        elif cmd == "rm":
            gone = dev.remove(args.paths, recursive=args.recursive)
            rc = _report(True, "deleted " + ", ".join(gone), "")
        elif cmd == "mv":
            rc = _report(True, f"moved to {dev.move(args.src, args.dst, overwrite=args.force)}", "")
        elif cmd == "cp":
            rc = _report(True, f"copied to {dev.copy(args.src, args.dst)}", "")
        elif cmd == "stat":
            info = dev.stat_path(args.path)
            if _JSON["on"]:
                print(json.dumps(info, indent=2))
            else:
                for key in ("path", "real_path", "type", "size", "mode"):
                    print(f"{key:10} {info[key]}")
        elif cmd == "edit":
            rc = _edit(dev, args)
        elif cmd == "install":
            if len(args.apks) > 1:
                _result(
                    dev.install_multiple(
                        args.apks,
                        replace=not args.no_replace,
                        downgrade=args.downgrade,
                        grant_perms=args.grant,
                        allow_test=args.test,
                    )
                )
            else:
                _result(
                    dev.install(
                        args.apks[0],
                        replace=not args.no_replace,
                        downgrade=args.downgrade,
                        grant_perms=args.grant,
                        allow_test=args.test,
                    )
                )
        elif cmd == "uninstall":
            _result(dev.uninstall(args.package, keep_data=args.keep_data))
        elif cmd == "packages":
            pkgs = dev.list_packages(
                filter_text=args.filter,
                third_party=args.third_party,
                system=args.system,
                disabled=args.disabled,
                enabled=args.enabled,
                include_path=args.path,
            )
            if args.json:
                print(json.dumps(pkgs, indent=2))
            else:
                for p in pkgs:
                    print(p)
                print(f"\n[{len(pkgs)} packages]", file=sys.stderr)
        elif cmd == "clear":
            _result(dev.clear_app(args.package))
        elif cmd == "start":
            rc = _report(dev.start_app(args.package), "launched", f"could not launch {args.package}")
        elif cmd == "stop":
            rc = _report(dev.stop_app(args.package), "stopped", f"could not stop {args.package}")
        elif cmd == "start-activity":
            extras = []
            for flag in ("es", "ei", "ez"):
                for key, value in getattr(args, flag) or []:
                    extras += [f"--{flag}", key, value]
            # The engine raises when am refuses; it reads am's output WITHOUT the
            # "Starting: Intent { … }" echo, which names the component and the
            # data (ErrorReportActivity, https://host/error) and made a second
            # "error" sniff here fail activities that had started.
            _result(dev.start_activity(args.component, action=args.action, data=args.data,
                                       extras=extras))
        elif cmd == "activity":
            _result(dev.current_activity())
        elif cmd == "grant":
            rc = _report(dev.grant(args.package, args.permission),
                         f"granted {args.permission} to {args.package}", "grant failed")
        elif cmd == "revoke":
            rc = _report(dev.revoke(args.package, args.permission),
                         f"revoked {args.permission} from {args.package}", "revoke failed")
        elif cmd == "screenshot":
            _saved(dev.screenshot(args.path, display_id=args.display))
        elif cmd == "record":
            rc = _record(dev, args)
        elif cmd == "displays":
            found = dev.list_displays(method=args.method)
            if _JSON["on"]:
                print(json.dumps(found, indent=2))
            elif not found:
                print("The device reported no displays.", file=sys.stderr)
            else:
                for d in found:
                    print(f"{d['id']:>3}  {d.get('size') or '?':>10}  {d.get('name') or ''}".rstrip())
        elif cmd in ("forward", "reverse"):
            rc = _forwarding(dev, args)
        elif cmd == "tcpip":
            _result(dev.tcpip(args.port))
        elif cmd == "wireless":
            serial = dev.go_wireless(args.port)
            rc = _report(True, f"connected wirelessly as {serial} - the USB cable can be unplugged now", "")
        elif cmd == "ip":
            ip = dev.device_ip()
            if ip:
                _result(ip)
            else:
                rc = _report(False, "", "the device has no Wi-Fi / Ethernet IP address")
        elif cmd == "health":
            rc = _snapshot(args, dev.health_report, dev.health, dev.health_text)
        elif cmd == "bugreport":
            import time as _t

            out = args.path or _t.strftime("bugreport-%Y%m%d-%H%M%S.zip")
            print("Capturing bugreport (takes a few minutes)…", file=sys.stderr)
            if args.timeout is None:
                _saved(dev.bugreport(out))  # the engine's own, generous limit
            else:
                _saved(dev.bugreport(out, timeout=args.timeout or None))  # 0: no limit
        elif cmd == "reboot":
            label = f"reboot {args.mode or ''}".strip()
            ok = dev.reboot(args.mode)
            if ok and args.wait:
                if args.mode is None:
                    print("Waiting for the device to boot…", file=sys.stderr)
                    booted = dev.wait_for_boot(args.wait_timeout)
                    if not booted["ok"]:
                        raise ADBTimeoutError(
                            f"the device did not finish booting within {args.wait_timeout:g} s "
                            f"(it is {booted['state']})"
                        )
                    label += f" — the device is back after {booted['seconds']:.0f} s"
                else:
                    print(f"--wait only waits for a normal boot, not {args.mode}.", file=sys.stderr)
            rc = _report(ok, label, f"{label} failed")
        elif cmd == "root":
            _result(dev.root())
        elif cmd == "key":
            keys = args.keys
            label = " ".join(args.keys)
            if args.longpress and len(keys) > 1:
                print("--longpress takes a single key", file=sys.stderr)
                return 2
            if len(keys) == 1:
                ok = dev.keyevent(keys[0], longpress=args.longpress, display_id=args.display)
            else:
                ok = dev.keyevents(keys, display_id=args.display)
            rc = _report(ok, f"sent {label}", f"key {label} failed")
        elif cmd == "text":
            rc = _report(dev.input_text(" ".join(_words(args.words)), display_id=args.display),
                         "typed", "typing failed")
        elif cmd == "scroll":
            rc = _report(
                dev.scroll(args.direction, display_id=args.display),
                f"scrolled {args.direction}", "scroll failed",
            )
        elif cmd == "tap":
            if len(args.coords) == 2:
                x, y = args.coords
                rc = _report(dev.tap(x, y, display_id=args.display), f"tapped {x},{y}", "tap failed")
            elif not args.coords:
                rc = _report(dev.tap_center(display_id=args.display), "tapped", "tap failed")
            else:
                print("tap takes X Y, or nothing for the centre of the screen", file=sys.stderr)
                return 2
        elif cmd == "tap-burst":
            last = [0]

            def show(done, total):
                if not _JSON["on"] and done != last[0]:
                    last[0] = done
                    print(f"\r{done}/{total} taps", end="", file=sys.stderr, flush=True)

            report = dev.tap_burst(
                args.x, args.y, count=args.count, rate=args.rate, duration=args.duration,
                display_id=args.display, method=args.method, on_progress=show,
                timeout=getattr(args, "timeout", None),  # --timeout caps the whole burst
            )
            if not _JSON["on"] and last[0]:
                print("", file=sys.stderr)
            if _JSON["on"]:
                print(json.dumps({"ok": True, "result": report}, default=str, indent=2))
            else:
                where = f" through {report['device']}" if report["device"] else ""
                print(f"{report['taps']} taps in {report['seconds']:g}s "
                      f"({report['rate']:g}/s, {report['method']}{where})")
        elif cmd == "touch-device":
            info = dev.touch_device()
            if _JSON["on"]:
                print(json.dumps(info, indent=2))
            if not info:  # with --json too (it printed `null`): scripts read the exit code
                print("no touchscreen found in 'getevent -pl'", file=sys.stderr)
                return 1
            if not _JSON["on"]:
                print(f"{info['path']}  {info['name']}")
                print(f"  size:     {info['max_x'] + 1}x{info['max_y'] + 1} event units")
                print(f"  protocol: {info['protocol']}"
                      f"  ·  {'screen' if info['direct'] else 'touchpad'}")
                print(f"  writable: {'yes' if info['writable'] else 'no (try adb root)'}")
        elif cmd == "swipe":
            rc = _report(
                dev.swipe(args.x1, args.y1, args.x2, args.y2, args.ms, display_id=args.display),
                f"swiped {args.x1},{args.y1} -> {args.x2},{args.y2}", "swipe failed",
            )
        elif cmd == "media":
            rc = _report(dev.media(args.action), f"media {args.action}", f"media {args.action} failed")
        elif cmd == "brightness":
            if args.get:
                _result(dev.get_brightness())
            elif args.level is not None:
                _result(dev.set_brightness(args.level))
            elif args.step is not None:
                _result(dev.adjust_brightness(args.step))
            elif args.fraction is not None:
                rc = _report(
                    dev.display_brightness(args.fraction),
                    f"brightness {args.fraction}",
                    "could not set brightness",
                )
            else:
                print("brightness takes a fraction 0.0-1.0, --level 0-255, --step N or --get",
                      file=sys.stderr)
                return 2
        elif cmd == "notifications":
            if args.state == "expand":
                rc = _report(dev.expand_notifications(), "notifications expanded", "could not expand")
            else:
                rc = _report(dev.collapse_notifications(), "notifications collapsed", "could not collapse")
        elif cmd == "wifi":
            _result(dev.set_wifi(args.state == "on"))
        elif cmd == "bluetooth":
            _result(dev.set_bluetooth(args.state == "on"))
        elif cmd == "airplane":
            _result(dev.set_airplane(args.state == "on"))
        elif cmd == "hotspot":
            _result(dev.set_hotspot(args.state == "on"))
        elif cmd == "mobile-data":
            _result(dev.set_mobile_data(args.state == "on"))
        elif cmd == "screen":
            ok = dev.screen_on() if args.state == "on" else dev.screen_off()
            rc = _report(ok, f"screen {args.state}", f"screen {args.state} failed")
        elif cmd == "settings":
            rc = _report(dev.open_settings(), "opened settings", "could not open settings")
        elif cmd == "unroot":
            _result(dev.unroot())
        elif cmd == "mount-rw":
            _result(dev.mount_rw(args.path))
        elif cmd == "open":
            rc = _report(dev.open_url(args.url), f"opened {args.url}", f"could not open {args.url}")
        elif cmd == "search":
            q = " ".join(_words(args.query))
            rc = _report(dev.web_search(q), f"searched {q!r}", f"could not search {q!r}")
        elif cmd == "camera":
            rc = _report(dev.open_camera(), "opened camera", "no camera app found")
        elif cmd == "gallery":
            rc = _report(dev.open_gallery(), "opened gallery", "no gallery app found")
        elif cmd == "calculator":
            rc = _report(dev.open_calculator(), "opened calculator", "no calculator app found")
        elif cmd == "close-apps":
            _result(dev.close_apps())
        elif cmd == "battery":
            if _JSON["on"]:
                print(json.dumps(dev.battery_status(), indent=2))
            else:
                print(dev.battery())
        elif cmd == "build-info":
            rc = _snapshot(args, dev.build_report, dev.build_properties, dev.build_info)
        elif cmd == "getprop":
            value = dev.getprop(args.name)
            if _JSON["on"]:
                print(json.dumps({args.name: value} if args.name else value, indent=2))
            elif args.name:
                print(value)
            else:
                for key in sorted(value):
                    print(f"[{key}]: [{value[key]}]")
        elif cmd == "remount":
            _result(dev.remount())
        elif cmd == "access":
            status = dev.access_status()
            if _JSON["on"]:
                print(json.dumps(status, indent=2))
            else:
                print(f"adbd root:   {'yes' if status['root'] else 'no'} (uid {status['uid']})")
                print(f"debuggable:  {'yes' if status['debuggable'] else 'no'}"
                      f"  (build type {status['build_type'] or 'unknown'})")
                print(f"verity:      {status['verity'] or 'unknown'}")
                print(f"bootloader:  {status['bootloader'] or 'unknown'}")
        elif cmd == "make-writable":
            report = dev.make_writable(
                root=not args.no_root,
                disable_verity=args.disable_verity,
                remount=not args.no_remount,
                reboot=not args.no_reboot,
                boot_timeout=args.boot_timeout,
                on_step=None if _JSON["on"] else (lambda text: print(f"-> {text}", file=sys.stderr)),
            )
            if _JSON["on"]:
                print(json.dumps({"ok": True, "result": report}, default=str, indent=2))
            else:
                for step, output in report["steps"]:
                    print(f"{step}: {str(output).strip()}")
                if report["reboot_needed"]:
                    print("A reboot is still needed; run it again without --no-reboot.",
                          file=sys.stderr)
        elif cmd in ("disable-verity", "enable-verity"):
            out = dev.disable_verity() if cmd == "disable-verity" else dev.enable_verity()
            if not args.reboot:
                _result(out)
            else:
                dev.shell("sync")
                ok = dev.reboot()
                message = "rebooting to apply it" if ok else "could not reboot"
                if _JSON["on"]:
                    # ONE document — _result plus _report printed two, and jq choked
                    print(json.dumps({"ok": bool(ok), "result": out, "message": message},
                                     default=str, indent=2))
                else:
                    print(out)
                    print(message, file=sys.stdout if ok else sys.stderr)
                rc = 0 if ok else 1
        elif cmd == "dial":
            rc = _report(dev.dial(args.number), f"dialler opened: {args.number}", "could not open the dialler")
        elif cmd == "call":
            rc = _report(dev.call(args.number), f"calling {args.number}", "could not place the call")
        elif cmd == "end-call":
            rc = _report(dev.end_call(), "ended call", "could not end the call")
        elif cmd == "answer":
            rc = _report(dev.answer_call(), "answered", "could not answer")
        elif cmd == "call-state":
            _result(dev.call_state())
        elif cmd == "call-log":
            rows = dev.call_log(args.limit)
            if _JSON["on"]:
                print(json.dumps(rows, indent=2))
            else:
                for r in rows:
                    print(f"{r.get('type', '?'):2} {r.get('number', ''):16} {r.get('date', '')}")
        elif cmd == "sms":
            rows = dev.sms_list(args.limit)
            if _JSON["on"]:
                print(json.dumps(rows, indent=2))
            else:
                for r in rows:
                    print(
                        f"{r.get('type', '?'):2} {r.get('address', ''):14} "
                        f"{(r.get('body') or '')[:60]!r}"
                    )
        elif cmd == "send-sms":
            rc = _report(
                dev.send_sms(args.number, " ".join(_words(args.body))),
                f"compose opened: {args.number}",
                "could not open the SMS composer",
            )
        elif cmd == "phone-support":
            info = dev.phone_support()
            if _JSON["on"]:
                print(json.dumps(info, indent=2))
            else:
                shown = {None: "unknown", "": "none"}
                telephony = info.get("telephony")
                print(f"telephony   {'unknown' if telephony is None else ('yes' if telephony else 'no')}")
                print(f"dialler     {shown.get(info.get('dialer'), info.get('dialer'))}")
                print(f"calls       {shown.get(info.get('caller'), info.get('caller'))}")
                print(f"messages    {shown.get(info.get('messages'), info.get('messages'))}")
                print(f"phone apps  {', '.join(info.get('phone_apps') or []) or 'none'}")
        return rc

    except ADBNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3
    except ADBError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        # bad input (ValueError from port/URL validation), serve failures
        # (RuntimeError), unreachable servers (ConnectionError is an OSError):
        # a clear one-line error instead of a traceback
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


def _block():
    import time

    while True:
        time.sleep(1)


if __name__ == "__main__":
    raise SystemExit(main())
