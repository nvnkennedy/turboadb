"""Tabbed multi-device main window (the 7.0.0 layout): one top row with the
menus and the toolbar, a session tree on the left (connected devices, saved
targets in folders, recent sessions) that folds to a slim rail while a device
is open, per-device tabs (Terminal, Logcat, Files, Device Control, Apps, Phone…),
a status bar and a colour-coded log dock.

The part names a host program uses are those of 6.x: ``ribbon`` is the toolbar
and ``sidebar`` the tree (``toolbar`` and ``tree`` name them too)."""

from __future__ import annotations

import logging
import os
import re
import threading

from PyQt5.QtCore import Qt, QPoint, QSize, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QIcon, QKeySequence
from PyQt5.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QListWidget, QListWidgetItem, QMenuBar,
                             QDockWidget, QLabel, QLineEdit, QMessageBox,
                             QToolBar, QAction, QShortcut, QToolButton,
                             QApplication, QMenu, QSizePolicy, QProgressDialog,
                             QInputDialog)

from ..config import format_host_port, parse_host_port, user_path
from ..results import OperationResult
from ..scrcpy import TUNNEL_PORT_FIREWALL_RANGE
from . import embedding, icons, theme
from .connect_dialog import firewall_warning
from .log_panel import LogPanel, classify as classify_log_line
from .sessions import SessionStore, session_identity
from .session_dialog import SessionDialog
from .settings_dialog import SettingsDialog
from .status_bar import StatusBar, StatusChip
from .device_tab import DeviceTab
from . import settings as settings_mod
from .adb_path import gui_adb_path
from .qtutil import (BRANCH_OPEN, INDENT, SECOND_LINE, make_two_line_delegate)
from .qtutil import (AnimatedTabWidget, FunctionThread, disconnect_signals,
                     park_thread, thread_running)

_log = logging.getLogger("turboadb.gui")

# ---- the session tree's rows ----
# A folder row of Saved targets holds its folder's name here; a target row
# the name of the folder it is in ("" for none).
FOLDER_NAME = 0x0100 + 4  # Qt.UserRole + 4
IN_FOLDER = 0x0100 + 5
# How far a row sits in from its branch's header, per level.
_TREE_INDENT = 14


def _kind_key(session) -> str:
    """What a device is known by in the device-kinds file: a USB device's
    serial, a network one's host:port, a remote one's server:port/serial."""
    session = session or {}
    kind = session.get("type") or "usb"
    if kind == "network":
        return f"{session.get('host') or ''}:{session.get('port') or 5555}"
    if kind == "remote":
        return (f"{session.get('adb_host') or ''}:{session.get('adb_port') or 5037}/"
                f"{session.get('serial') or ''}")
    return str(session.get("serial") or "")


def _serial_kind(serial) -> str:
    return "emulator" if str(serial or "").startswith("emulator-") else "phone"


def _kinds_path() -> str:
    return user_path("device-kinds.json")


def _known_kinds() -> dict:
    """The kind of every device a tab has seen (head unit, tablet, TV…), by
    :func:`_kind_key`: the tree shows it before the device is open again."""
    import json

    try:
        with open(_kinds_path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if v in icons.DEVICE_KINDS and v != "terminal"}


def _remember_kind(key: str, kind: str) -> bool:
    """Note that the device *key* is a *kind*; True when that is new."""
    if not key or kind not in icons.DEVICE_KINDS or kind == "terminal":
        return False
    kinds = _known_kinds()
    if kinds.get(key) == kind:
        return False
    kinds.pop(key, None)
    kinds[key] = kind
    while len(kinds) > 200:  # the oldest go first
        kinds.pop(next(iter(kinds)))
    try:
        from .settings import _atomic_write_json

        _atomic_write_json(_kinds_path(), kinds)
    except Exception:
        return False  # only a convenience for the tree's icons
    return True


def _when(stamp: float) -> str:
    """"14:05", "yesterday" or "3 Dec" for a Recent row."""
    import datetime

    try:
        then = datetime.datetime.fromtimestamp(float(stamp))
    except (OverflowError, OSError, ValueError):
        return ""
    today = datetime.date.today()
    if then.date() == today:
        return then.strftime("%H:%M")
    if then.date() == today - datetime.timedelta(days=1):
        return "yesterday"
    return f"{then.day} {then.strftime('%b')}"

def _find_icon():
    """Locate icon.ico in both a normal install and the frozen one-file exe
    (PyInstaller extracts bundled data under sys._MEIPASS)."""
    import sys
    here = os.path.dirname(os.path.dirname(__file__))     # …/turboadb
    bases = [here, os.path.join(here, "..")]
    mei = getattr(sys, "_MEIPASS", None)
    if mei:
        bases = [os.path.join(mei, "turboadb"), mei] + bases
    for b in bases:
        p = os.path.join(b, "assets", "icon.ico")
        if os.path.exists(p):
            return os.path.abspath(p)
    return os.path.join(here, "assets", "icon.ico")


ICON_PATH = _find_icon()

# The GUI's local adb daemon.  The device tracker speaks its socket protocol;
# its port is tools.local_adb_port() (5037 unless ANDROID_ADB_SERVER_PORT).
_LOCAL_ADB_HOST = "127.0.0.1"


# The main window's background workers, and every result signal they emit.
# closeEvent disconnects them all before parking; disconnect_signals ignores the
# ones a given worker does not have.
_WORKER_ATTRS = ("_poll", "_tracker", "_adb_init", "_as", "_dl", "_share",
                 "_unshare", "_deploy", "_sc", "_upd_chk", "_tools_chk", "_upd_run",
                 "_upd_quiet", "_disc", "_bcast", "_pair", "_tools_auto")
_WORKER_SIGNALS = ("result", "failed", "ready", "note", "done", "fail", "progress",
                   "stage", "msg", "status", "line", "finished")


def _theme_kind_icon(light):
    """Sun for a light theme, moon for a dark one (menus and the ribbon toggle)."""
    return icons.icon("sun", "amber") if light else icons.icon("moon", "blue")


def _network_target(serial):
    """``(host, port)`` when *serial* is a network device, else ``(None, None)``.

    The one shared parser does the splitting, so a bare IPv6 serial such as
    ``fe80::1`` is no longer read as host ``fe80:`` on port 1.
    """
    host, port = parse_host_port(serial, None)
    return (host, port) if host and port is not None else (None, None)


def _target_address(s) -> str:
    """Where the saved target *s* points: what the sidebar shows beside its
    name."""
    kind = s.get("type") or "usb"
    if kind == "network":
        return f"{s.get('host')}:{s.get('port')}"
    if kind == "remote":
        return f"{s.get('adb_host')}:{s.get('adb_port')} → {s.get('serial') or 'only device'}"
    return s.get("serial") or "only device"


def _discard_dialog(dialog) -> None:
    """Close a finished task's progress dialog and free it.

    Every tools check, deploy or update makes a new one, parented to the
    window; only closed, each stayed behind hidden (with its timer and
    widgets) until TurboADB exited. The task's progress signals all arrive
    before the one whose slot calls this, so nothing updates it afterwards.
    """
    try:
        dialog.close()
        dialog.deleteLater()
    except Exception:  # none was made, or it is already deleted
        pass


def _move_window(window, parent) -> None:
    """Make the top-level *window* (a dialog) a window of *parent*, where it
    was, and shown again if it was shown (``setParent`` hides it)."""
    shown, place = window.isVisible(), window.pos()
    window.setParent(parent, window.windowFlags())
    window.move(place)
    if shown:
        window.show()


def _about_a_host(line, hosts) -> bool:
    """True when a remote-deploy result *line* reports on one of *hosts*
    ("[ERROR] lab-pc: WinRM failed: …"), False for one about the whole run
    ("[ERROR] could not install pywinrm: …"). Without the host list every
    result counts as a host's."""
    if not hosts:
        return True
    text = classify_log_line(line)[1]
    return any(text.startswith(f"{host}:") for host in hosts)


# A "remote" adb server named by one of these (or by 127.x.x.x) is this PC's.
_LOOPBACK_NAMES = ("localhost", "::1", "0.0.0.0")


def _local_server_port(tab):
    """The port of this PC's adb server that *tab* reaches its device through,
    or None when it goes through another machine's (Connect → Remote).

    A restart, a share or a tools update of this PC's server ends the shells
    and logcats of the tabs on it, and only theirs.  Every tab used to be
    paused, so a tab on another machine's server lost its shell for nothing,
    and stayed disconnected when the local restart failed.  A tab that has
    no handler yet counts as on this PC's default port."""
    from ..tools import local_adb_port

    config = getattr(getattr(tab, "handler", None), "config", None)
    host = str(getattr(config, "adb_server_host", None) or "").strip().strip("[]").lower()
    port = getattr(config, "adb_server_port", None)
    try:
        if not host:
            return local_adb_port(port)  # adb's default port follows the environment
        if host in _LOOPBACK_NAMES or host.startswith("127."):
            return int(port)  # given with -P as it is
    except (TypeError, ValueError):
        return local_adb_port()
    return None


def _tabs_on_this_pc(tabs, ports) -> list:
    """The tabs among *tabs* on this PC's adb server on one of *ports*."""
    return [tab for tab in tabs if _local_server_port(tab) in ports]


class _AdbInitThread(QThread):
    """Proactively ensure local ADB server is running and tools environment is configured on app startup."""
    ready = pyqtSignal(bool, str)
    # A log line about the server that answered: another adb's, or another
    # protocol's (which restarts it on every clash, dropping every stream).
    note = pyqtSignal(str)

    # It waits on the pre-warm's launcher rather than starting a second one, so
    # a slow USB scan is not reported as a failure; a launcher that exits with
    # an error still fails within a second.
    TIMEOUT_S = 20.0

    def __init__(self, adb_path: str | None = None, parent=None):
        super().__init__(parent)
        self.adb_path = adb_path

    def run(self):
        try:
            from ..tools import (describe_adb_server, ensure_adb_server, find_adb,
                                 last_adb_server_error, local_adb_port)
            # ``adb_path`` is gui_adb_path(): TURBOADB_ADB, the Settings
            # override or the managed copy.  Only when none exists yet (first
            # run, before the tools download) does find_adb fall back to
            # discovery.
            adb = find_adb(self.adb_path)
            port = local_adb_port()
            # ensure_adb_server performs the one locked health probe itself.
            # Checking here and then checking again inside that function added
            # another network timeout before a cold daemon could even launch.
            ok = ensure_adb_server(adb, timeout=self.TIMEOUT_S, port=port)
            if ok:
                self.ready.emit(True, f"ADB server active ({_LOCAL_ADB_HOST}:{port})")
                found = describe_adb_server(adb, port)
                if found:
                    self.note.emit(f"[{found[0]}] {found[1]}")
            else:
                detail = last_adb_server_error()
                self.ready.emit(
                    False,
                    "ADB server did not start"
                    + (f": {detail}" if detail else
                       f" — another ADB version may own port {port} or the configured "
                       "adb path may be invalid"),
                )
        except Exception as exc:
            self.ready.emit(False, f"ADB initialization note: {exc}")


class _DevicesPoll(QThread):
    result = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, adb_path: str | None = None, *, socket_only: bool = False, parent=None):
        super().__init__(parent)
        self.adb_path = adb_path
        self.socket_only = socket_only

    def run(self):
        try:
            if self.socket_only:
                # A warm ADB daemon can answer this in a few milliseconds.  Do
                # not start a daemon or invoke adb.exe here: the locked startup
                # workers own that work, so this can never create a competing
                # start race.
                from ..devices import _list_devices_socket
                devices = _list_devices_socket(timeout=0.075)
                if devices is not None:
                    self.result.emit(devices)
                return
            from ..devices import list_devices
            # A GUI refresh must never sit behind a long command-line fallback.
            # The socket tracker supplies near-instant changes after this first
            # bounded reconciliation scan.
            self.result.emit(list_devices(adb_path=self.adb_path, timeout=3.0, strict=True))
        except Exception as exc:
            import logging
            logging.getLogger("turboadb").debug("Device poll exception: %s", exc)
            self.failed.emit(str(exc) or type(exc).__name__)


class _DeviceTracker(QThread):
    """Event-driven device tracker using ADB server's 'host:track-devices-l' stream.

    Pushes device updates in < 1ms when a phone is plugged/unplugged, completely
    eliminating the 2-second polling delay.
    """
    result = pyqtSignal(list)

    def __init__(self, adb_path: str | None = None, parent=None):
        super().__init__(parent)
        self.adb_path = adb_path
        self._stopped = False
        self._sock = None

    def stop(self):
        self._stopped = True
        sock = self._sock
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass

    def run(self):
        import socket
        import time
        from ..devices import _parse_line
        from ..tools import adb_reply, adb_request, local_adb_port

        def _backoff():
            # A reset socket fails every recv immediately.  Always leave the
            # broken connection and delay before reconnecting so it cannot spin.
            for _ in range(10):
                if self._stopped:
                    return
                time.sleep(0.1)

        while not self._stopped:
            s = None
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._sock = s
                s.settimeout(2.0)
                s.connect((_LOCAL_ADB_HOST, local_adb_port()))
                if not adb_request(s, "host:track-devices-l"):
                    _backoff()
                    continue

                s.settimeout(1.0)
                while not self._stopped:
                    # a quiet stream between device changes is no error
                    data = adb_reply(s, retry_timeouts=True)
                    if data is None:
                        break

                    text = data.decode("utf-8", errors="replace")
                    devices = []
                    for line in text.splitlines():
                        dev = _parse_line(line)
                        if dev is not None:
                            devices.append(dev)
                    if not self._stopped:
                        self.result.emit(devices)
            except (OSError, TimeoutError, ValueError):
                pass
            except Exception:
                # A tracker must never die silently because a malformed update
                # or platform-specific socket edge case escaped the expected
                # protocol errors.  The finally/backoff path reconnects safely.
                pass
            finally:
                self._sock = None
                if s is not None:
                    try:
                        s.close()
                    except Exception:
                        pass
            if not self._stopped:
                _backoff()


def _adb_restart_worker(adb_path):
    """A worker whose ``done`` carries an ``[OK]``/``[ERROR]`` log line.

    It restarts with the exact executable configured for this GUI: a default
    handler could kill a daemon of one adb version and start a different one,
    a common cause of slow launches and disappearing devices on Windows.

    A server shared on the network (Share, ``turboadb serve``, the startup
    task) comes back shared: the plain restart replaced it with one that
    listens on localhost only, so every other machine lost this PC's devices
    while the log said "restarted".
    """

    def work():
        try:
            from ..core import ADBHandler
            from ..config import ADBConfig
            from ..devices import server_is_shared
            from ..tools import is_adb_server_alive, local_adb_port

            if server_is_shared(local_adb_port()):
                return _restart_shared_server(adb_path, local_adb_port())
            res = ADBHandler(ADBConfig(adb_path=adb_path)).restart_server(safe=True)
            if isinstance(res, OperationResult) and not res.success:
                detail = str(res.error or "").strip().replace("\n", " ")[:300]
                return f"[ERROR] ADB server did not restart{': ' + detail if detail else ''}"
            if not is_adb_server_alive(timeout=0.5):
                return ("[ERROR] ADB server did not restart: nothing answers on port "
                        f"{local_adb_port()}")
            return "[OK] ADB server restarted"
        except Exception as exc:
            return f"[ERROR] restart adb server: {exc}"

    return FunctionThread(work)


def _restart_shared_server(adb_path, port) -> str:
    """Restart the shared adb server on *port* as a shared one: stop it, then
    share this PC's devices again the way a tools update brings it back
    (``devices.restart_shared_server``: the startup task's server when the
    task serves this port, else one started as this user).  The log line."""
    from .. import tools
    from ..devices import restart_shared_server

    try:
        # Held from the stop to the new server's first answer, so that no
        # localhost-only server can be started in between (adb_server_lock).
        with tools.adb_server_lock():
            tools.kill_adb_server(adb_path, port)
            status = restart_shared_server(port, adb_path)
    except Exception as exc:
        return f"[ERROR] ADB server did not restart: {exc}"
    return f"[OK] ADB server restarted, still shared on the network: {status}"


def _discover_worker(adb_path):
    """Find Android 11+ Wireless-debugging devices on the LAN (adb mdns)."""

    def work():
        try:
            from ..devices import mdns_devices
            return mdns_devices(adb_path=adb_path)
        except Exception:
            return []

    return FunctionThread(work)


class _BroadcastThread(QThread):
    """Run one adb shell command on EVERY connected device at once, off the UI
    thread: each device's result is reported as soon as it is in, then
    ``done``."""
    line = pyqtSignal(str)
    done = pyqtSignal()

    # Each device's command stops after this long. A command that never ends
    # on its own (logcat, ping, top) is not what this is for; one device at
    # a time, it used to hold every later device back for the whole timeout.
    TIMEOUT_S = 60.0
    MAX_AT_ONCE = 16  # adb clients running at the same time

    def __init__(self, serials, command, adb_path=None):
        super().__init__()
        self.serials, self.command = serials, command
        self.adb_path = adb_path
        self._called_off = threading.Event()

    def stop(self) -> None:
        """Call off the commands still running, and those not started yet.

        The window is closing.  Parked, the worker ran on, and the process
        stayed alive behind the closed window until the last command had
        ended or timed out; with the adb server left running on exit, so did
        its adb children."""
        self._called_off.set()

    def _run_one(self, serial) -> str:
        """The log line for *serial*'s result (a worker thread: no Qt here)."""
        from ..core import ADBHandler
        from ..config import ADBConfig
        try:
            h = ADBHandler(ADBConfig(serial=serial, adb_path=self.adb_path), safe=True)
            outcome = h.shell(self.command, timeout=self.TIMEOUT_S, cancel=self._called_off,
                              safe=True)
            if isinstance(outcome, OperationResult):
                if not outcome.success:
                    return f"[ERROR] {serial}: {outcome.error}"
                outcome = outcome.value
            res = outcome
            head = (res.text or res.stderr.strip() or "(no output)")
            head = head.splitlines()[0][:200] if head else "(no output)"
            tag = "OK" if res.ok else f"exit {res.exit_code}"
            return f"[{'OK' if res.ok else 'WARNING'}] {serial}: {tag} · {head}"
        except Exception as exc:
            return f"[ERROR] {serial}: {exc}"

    def run(self):
        from concurrent.futures import ThreadPoolExecutor, as_completed

        try:
            if not self.serials:
                return
            # One adb client per device, all at once: a slow device no longer
            # holds the others back, and the whole run takes about as long as
            # its slowest device.
            workers = min(len(self.serials), self.MAX_AT_ONCE)
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(self._run_one, serial) for serial in self.serials]
                for future in as_completed(futures):
                    self.line.emit(future.result())
        except Exception as exc:  # no worker thread could be started, say
            self.line.emit(f"[ERROR] could not run the command: {exc}")
        finally:
            self.done.emit()


class _ToolsDownloadThread(QThread):
    progress = pyqtSignal(int)
    stage = pyqtSignal(str)
    done = pyqtSignal(dict)

    def __init__(self, mode="fetch", force=False):
        super().__init__()
        self.mode, self.force = mode, force
        # whether the local adb server answers afterwards (replacing adb stops it)
        self.server_up = False

    def run(self):
        try:
            from ..toolsdl import fetch_tools, ensure_tools
            if self.mode == "ensure":
                res = ensure_tools(on_progress=self.progress.emit)
            else:
                res = fetch_tools(adb=True, scrcpy=True, force=self.force,
                                  on_progress=self.progress.emit,
                                  on_stage=self.stage.emit)
        except Exception as exc:
            res = {"adb": None, "scrcpy": None, "errors": {"download": str(exc)}}
        # before `done`, whose slot starts the server again
        self.server_up = _server_answers()
        self.done.emit(res or {})


def _server_answers() -> bool:
    """Whether this PC's adb server answers (the device tabs' one)."""
    try:
        from ..tools import is_adb_server_alive

        return bool(is_adb_server_alive())
    except Exception:
        return False


class _ShareThread(QThread):
    """Start a shared adb server (so other machines can drive THIS PC's devices),
    open the firewall, and optionally install the login auto-start."""
    msg = pyqtSignal(str)

    def __init__(self, install_startup=False, adb_path=None):
        super().__init__()
        self.install_startup = install_startup
        self.adb_path = adb_path
        # whether the local adb server (the device tabs') answers afterwards
        self.server_up = False

    def run(self):
        try:
            self._start_sharing()
        finally:
            self.server_up = _server_answers()

    def _start_sharing(self):
        try:
            from ..devices import (start_shared_server, open_firewall,
                                   install_startup)
            from ..tools import local_adb_port
            self.msg.emit("[INFO] Restarting the local ADB server to expose it on the LAN; "
                          "active device sessions may reconnect briefly.")
            self.msg.emit("[OK] " + start_shared_server(adb_path=self.adb_path))
            firewall = open_firewall((local_adb_port(), TUNNEL_PORT_FIREWALL_RANGE))
            # No rule added (that needs Administrator), or a Public network:
            # said last, as a warning, instead of "can now connect".
            kept_out = firewall_warning(firewall)
            if not kept_out:
                self.msg.emit("[INFO] " + firewall)
            if self.install_startup:
                try:
                    # the launcher runs the adb this server was started with
                    path = install_startup(adb_path=self.adb_path)
                except Exception as exc:
                    # The server is shared by now; only the auto-start is missing.
                    self.msg.emit(f"[WARNING] Could not set up the login auto-start: {exc}")
                else:
                    self.msg.emit(f"[OK] Auto-start installed (runs at every login): "
                                  f"{path}")
            if kept_out:
                self.msg.emit("[WARNING] " + kept_out)
            else:
                self.msg.emit("[OK] Other machines can now connect via TurboADB → "
                              "Remote using this PC's IP/hostname.")
        except Exception as exc:
            self.msg.emit(f"[ERROR] share devices: {exc}")


class _StopShareThread(QThread):
    """Undo device sharing on THIS PC: remove both auto-start vectors (login
    launcher + SYSTEM scheduled task) and return the adb server to local-only."""
    msg = pyqtSignal(str)

    def __init__(self, adb_path=None):
        super().__init__()
        self.adb_path = adb_path
        # whether the local adb server (the device tabs') answers afterwards
        self.server_up = False

    def run(self):
        try:
            self._stop_sharing()
        finally:
            self.server_up = _server_answers()

    def _stop_sharing(self):
        try:
            from ..devices import (uninstall_startup, uninstall_serve_task,
                                   stop_shared_server)
            removed = []
            kept = ""
            if uninstall_startup():
                removed.append("login auto-start launcher")
            try:
                if uninstall_serve_task():
                    removed.append("SYSTEM startup task")
            except RuntimeError as exc:
                kept = str(exc)  # still installed: it takes Administrator to remove
            if removed or not kept:
                self.msg.emit("[OK] removed auto-start: " + (", ".join(removed)
                              if removed else "none was installed"))
            self.msg.emit("[OK] " + stop_shared_server(adb_path=self.adb_path))
            if kept:
                self.msg.emit("[WARNING] This PC stopped sharing its devices for now, but "
                              f"{kept}. Start TurboADB as Administrator and stop sharing again.")
            else:
                self.msg.emit("[OK] This PC no longer shares its devices and will not "
                              "start the shared server automatically.")
        except Exception as exc:
            self.msg.emit(f"[ERROR] stop sharing: {exc}")


class _DeployThread(QThread):
    """Deploy + start `turboadb serve` on remote hosts over WinRM, streaming
    per-host status back to the log."""
    status = pyqtSignal(str)

    def __init__(self, hosts, user, pw, port, update, use_ssl=False):
        super().__init__()
        self.hosts, self.user, self.pw = hosts, user, pw
        self.port, self.update, self.use_ssl = port, update, use_ssl

    def run(self):
        try:
            from ..remote_deploy import deploy_serve
            deploy_serve(self.hosts, self.user, self.pw, update=self.update,
                         port=self.port, use_ssl=self.use_ssl,
                         winrm_port=5986 if self.use_ssl else 5985,
                         on_status=self.status.emit)
            self.status.emit("[OK] Remote deploy finished.")
        except Exception as exc:
            self.status.emit(f"[ERROR] remote deploy: {exc}")


def _shortcut_worker(force=False):
    """Create the Desktop + Start-menu shortcuts.  ``done`` carries
    ``(results, reason)``: ``cli.ensure_shortcuts``'s ``{location: ok}``, and
    when a location failed, why nothing may be written from this process
    (``cli._shortcut_blocker``: it runs another TurboADB than a shortcut
    starts), else None.

    Off the UI thread, since the first run spawns PowerShell (and the reason
    may ask a fresh interpreter).  Launch only repairs missing shortcuts:
    rewriting shell links on every launch adds PowerShell work and can trigger
    endpoint protection, so only an explicit refresh from the menu forces it.
    """

    def work():
        try:
            from ..cli import _shortcut_blocker, ensure_shortcuts
            res = ensure_shortcuts(force=force) or {}
            return res, (_shortcut_blocker() if not all(res.values()) else None)
        except Exception:
            return {}, None

    return FunctionThread(work)


def _update_blocker() -> str:
    """Why pip cannot upgrade this copy of TurboADB (the standalone exe, a
    source checkout), or "" when it can.

    Never on the UI thread: the first time, the answer takes a fresh Python
    (``update.running_copy``, up to 20 s), which froze the window while the
    Upgrade button asked it itself."""
    from ..update import can_self_update, self_update_blocker

    if can_self_update():
        return ""
    return self_update_blocker() or "pip does not manage it"


def _update_check_worker(cached=False):
    """Ask GitHub whether a newer TurboADB exists; ``done`` carries ``(latest,
    blocker)``: the newer version or "", and why pip cannot install it here
    (see :func:`_update_blocker`), "" when it can.  *cached=True* uses the
    once-a-day cache (quiet launch check)."""

    def work():
        try:
            from ..update import check, check_cached
            latest = (check_cached() if cached else check()) or ""
            return latest, (_update_blocker() if latest else "")
        except Exception:
            return "", ""

    return FunctionThread(work)


def _upgrade_check_worker():
    """The Upgrade button's check: ``done`` carries ``(can_update, latest,
    blocker)``: whether pip can upgrade this copy of TurboADB, the newer
    newest version on GitHub or "", and, when pip cannot, why not (see
    :func:`_update_blocker`).  A newer version is reported either way: the
    standalone exe and a source checkout were never told of one."""

    def work():
        try:
            from ..update import check
            blocker = _update_blocker()
            return not blocker, check() or "", blocker
        except Exception:
            return False, "", ""

    return FunctionThread(work)


class _AppUpgradeThread(QThread):
    """pip-upgrade TurboADB + refresh adb/scrcpy, reporting progress.

    *expected* is the version the user was offered: pip installs exactly that
    one, and an upgrade that leaves the installed version unchanged (a package
    mirror that lags behind) fails instead of reporting the old version
    as new (see ``update.run_upgrade``)."""
    progress = pyqtSignal(str)
    done = pyqtSignal(dict)

    def __init__(self, expected=None):
        super().__init__()
        self.expected = expected
        # whether the local adb server answers afterwards (the tool refresh stops it)
        self.server_up = False

    def run(self):
        try:
            from ..update import run_upgrade
            res = run_upgrade(notify=self.progress.emit, expected=self.expected)
        except Exception as exc:
            res = {"ok": False, "error": str(exc)}
        # before `done`, whose slot may start the server again
        self.server_up = _server_answers()
        self.done.emit(res or {})


# What the Settings dialog calls each setting, for the line it logs on OK.
_SETTING_LABELS = {
    "theme": "theme",
    "term_font": "terminal font",
    "term_font_size": "terminal font size",
    "adb_path": "adb path",
    "adb_path_pinned": "adb: use exactly this copy",
    "scrcpy_path": "scrcpy path",
    "scrcpy_path_pinned": "scrcpy: use exactly this copy",
    "ffmpeg_path": "ffmpeg path",
    "screen_backend": "screen renderer",
    "logcat_format": "logcat format",
    "auto_update": "automatic updates",
    "auto_save_targets": "saving connected targets",
    "stop_adb_on_exit": "closing ADB and scrcpy on exit",
    "duplicate_device_action": "duplicate device action",
    "make_shortcut_first_run": "desktop shortcut",
    "mute_popups_with_log": "muting popups with the log open",
}
# Written alongside a choice, never chosen: never named back to the user.
_SETTING_BOOKKEEPING = ("settings_version", "theme_last_dark", "theme_last_light")


def _describe_settings(changes: dict) -> str:
    """Name what the user actually changed ("" for nothing).

    Saying "theme: Graphite" after every OK looked like TurboADB had
    changed the theme by itself, whatever the user had come to change."""
    named = []
    groups = []
    for key, value in changes.items():
        if key in _SETTING_BOOKKEEPING:
            continue
        if key == "theme":
            named.append(f"theme: {theme.theme_label(value)}")
        elif key == "screen_backend":
            named.append(f"screen renderer: {value}")
        elif key in _SETTING_LABELS:
            # (before the groups below: "scrcpy_path" is not a screen option)
            named.append(_SETTING_LABELS[key])
        elif key.startswith("scrcpy_audio"):
            if "audio options" not in groups:
                groups.append("audio options")
        elif key.startswith("scrcpy_"):
            if "screen options" not in groups:
                groups.append("screen options")
        else:
            named.append(_SETTING_LABELS.get(key, key.replace("_", " ")))
    named += groups
    if len(named) > 3:
        return ", ".join(named[:3]) + f" and {len(named) - 3} more"
    return ", ".join(named)


class MainWindow(QMainWindow):
    # This PC's devices whenever their list changes (the sidebar's list): the
    # Connect dialog follows it while it is open.
    devices_changed = pyqtSignal(list)
    # Socket tracking is the primary, immediate notification channel.  This is
    # deliberately only a reconciliation fallback, never a second fast poller.
    _DEVICE_POLL_INTERVAL_MS = 15_000
    # A last-confirmed entry lets the sidebar stay useful while a cold Windows
    # adb daemon enumerates USB.  It is explicitly labelled as reconnecting and
    # is replaced as soon as the live socket reports the real state.
    _DEVICE_CACHE_MAX_AGE_SECONDS = 24 * 60 * 60
    _DEVICE_CACHE_HINT_MS = 1_500
    # A failed ADB start is tried again this often, this many times; any device
    # report (the tracker keeps reconnecting) also ends the failed state.
    _ADB_RETRY_MS = 5_000
    _ADB_RETRIES = 3
    # adb's tracker reports the last device leaving exactly once and then stays
    # quiet: an empty report is confirmed with a socket probe this soon, rather
    # than by the next 15 s poll.
    _EMPTY_CONFIRM_MS = 1_500

    def __init__(self):
        super().__init__()
        try:
            from .. import __version__ as _ver
        except Exception:
            _ver = ""
        self._version = _ver
        self.setWindowTitle("TurboADB")
        if os.path.exists(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))
        self.resize(1240, 800)
        # TurboADB is a multi-tool workspace; start maximized so device
        # controls, file tables, and split panes have a usable first layout.
        self.setWindowState(self.windowState() | Qt.WindowMaximized)
        # app.main() applies the saved theme before it builds the window; a
        # second full stylesheet pass here only delayed the first paint. A
        # window built on its own (tests, embedding) is still themed.
        app = QApplication.instance()
        if app is not None and not app.styleSheet():
            theme.apply_to_app(app, settings_mod.get("theme"))

        self.store = SessionStore()
        # Set by closeEvent: worker results arriving during teardown must not
        # restart the poll timer, the tracker or the ADB init thread.
        self._closing = False
        # The status bar has to exist before anything connects to it: replacing
        # it afterwards (setStatusBar) dropped this connection, so a timed
        # message left the bar blank instead of restoring the summary.
        self.setStatusBar(StatusBar(self))
        self.statusBar().messageChanged.connect(
            lambda message: None if message else QTimer.singleShot(0, self._update_status)
        )
        self._poll = None
        self._live_devices = []
        self._last_device_sigs = None
        self._empty_device_count = 0
        self._empty_confirm_pending = False
        self._empty_confirm_tries = 0
        self._tracker = None
        # Reports the tracker has delivered: a device scan that finishes after
        # a newer one is dropped (see _on_polled_devices).
        self._tracker_reports = 0
        self._cached_devices = []
        # What the ADB pill shows ("starting…", "ready", "unavailable", …), the
        # retries a failed start has left, and the last failures logged (a
        # repeat of the same failure is not logged as a new warning).
        self._adb_state = "starting…"
        self._adb_retries_left = self._ADB_RETRIES
        self._last_adb_failure = ""
        self._last_poll_error = ""
        # Device tabs a restart paused (see _hold_tabs), and those a tools
        # update paused that wait for the server's next start to report.
        self._restart_held = []
        self._tabs_awaiting_adb = []
        self._build_menubar()
        self._build_ribbon()
        self._build_sidebar()
        self._build_center()
        self._build_log_dock()

        self._build_status_indicators()
        self._install_shortcuts()
        self.refresh_sessions()
        self._update_status()
        self._seen_serials = None
        # version is shown in the status bar only (not decorated elsewhere)
        self.log_panel.append("[OK] TurboADB ready")
        # Deferred by one event-loop turn: the notification toast is a tool
        # window over this one, which has not been shown yet.
        if self.store.load_error:
            QTimer.singleShot(0, lambda: self._log(
                f"[WARNING] Some saved targets could not be loaded ({self.store.load_error}). "
                "The next change to your targets first keeps a copy of the file as "
                "sessions.json.corrupt-<date>."
            ))
        settings_problem = settings_mod.load_problem()
        if settings_problem:
            QTimer.singleShot(0, lambda: self._log(
                f"[WARNING] settings.json could not be read ({settings_problem}); defaults are "
                "in use. The next saved setting first keeps a copy as settings.json.corrupt-<date>."
            ))
        QTimer.singleShot(0, self._log_adb_environment)

        # A cold adb daemon can take several seconds for Windows USB
        # enumeration.  Show a clearly-labelled, last-confirmed device right
        # away (when one exists) instead of making the sidebar look empty until
        # the server replies.  This is never treated as a current live result.
        self._cached_devices = self._load_recent_devices()
        if self._cached_devices:
            self._show_cached_devices()
            # A cached entry is only a launch hint. Leaving it yellow while an
            # ADB failure is retried makes a broken startup look merely slow.
            QTimer.singleShot(self._DEVICE_CACHE_HINT_MS, self._expire_cached_hint)
        else:
            init_item = QListWidgetItem("Detecting devices…")
            init_item.setFlags(Qt.NoItemFlags)
            self.live_list.addItem(init_item)

        # Give an already-running daemon an immediate socket-only probe and
        # tracker subscription.  Neither can start/restart adb, so the locked
        # startup workers below remain the only daemon owners.  This makes warm
        # launches show real devices before a cold-start check has completed.
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll_devices)
        self._start_device_tracker()
        self._poll_devices(socket_only=True)
        if self._adb_awaits_download():
            # A first launch on a PC without adb: the tools check below
            # downloads it, and the server starts once it is in.  Started now
            # it could only fail, with a warning and a red "ADB unavailable"
            # half a second before the download began.
            self._cached_devices = []
            self._set_adb_indicator(self._ADB_AWAITS_DOWNLOAD)
            self._set_live_message("⬇  Installing ADB (one-time)…")
            QTimer.singleShot(500, self._download_adb_first)
        else:
            self._begin_adb_startup()
            # if adb is missing, offer to download it once the window is up
            QTimer.singleShot(500, self._check_tools)
        # make sure the Desktop + Start-menu shortcuts exist (self-healing);
        # not from inside another program's window, which is that program's
        if not embedding.is_embedded():
            QTimer.singleShot(1000, self._ensure_shortcuts)
        # quiet launch check (Settings → Startup, on by default): if GitHub has a
        # newer TurboADB it only logs a line — installing still happens ONLY via
        # the ribbon 🔄 Upgrade button, never automatically.
        if settings_mod.get("auto_update"):
            QTimer.singleShot(2500, self._quiet_update_check)
        # adb and scrcpy keep to their newest releases by themselves, inside
        # another program's window too: due once a day, looked at every hour
        # (see toolsdl.auto_update; it never stops the adb server).
        self._tools_timer = QTimer(self)
        self._tools_timer.setInterval(self._TOOLS_LOOK_MS)
        self._tools_timer.timeout.connect(self._auto_update_tools)
        self._tools_timer.start()
        QTimer.singleShot(self._TOOLS_FIRST_LOOK_MS, self._auto_update_tools)

    # ---- menu bar (basic actions: sessions, save files, tools, help) ----
    # Menu glyph -> (vector icon, tone); anything unmapped keeps its glyph.
    _MENU_ICONS = {
        "➕": ("plus", "accent"), "🔌": ("plug", "green"), "💾": ("save", "teal"),
        "📝": ("save", "teal"), "🖥": ("monitor", "teal"), "📤": ("upload", "blue"),
        "📥": ("download", "blue"), "✖": ("x", "danger"), "📹": ("video", "red"),
        "🗜": ("columns", "dim"), "🌗": ("moon", "blue"), "📋": ("panel-bottom", "teal"),
        "📱": ("smartphone", "green"), "📸": ("camera", "blue"), "🔄": ("refresh", "amber"),
        "📶": ("wifi", "teal"), "🔗": ("link", "purple"), "📢": ("terminal", "orange"),
        "🛰": ("server", "purple"), "📡": ("upload", "purple"), "⬆": ("download", "green"),
        "⚙": ("settings", "text"), "❓": ("help", "blue"), "ℹ": ("info", "blue"),
        "☀": ("sun", "amber"), "🌙": ("moon", "blue"),
    }

    def menuBar(self):  # noqa: N802 (Qt's name)
        """The menu bar.  It shares the top row with the toolbar (see
        :meth:`_build_ribbon`), so it is not QMainWindow's own."""
        bar = getattr(self, "_menu_bar", None)
        return bar if bar is not None else super().menuBar()

    def _build_menubar(self):
        def ico(glyph, colour=None):
            if glyph in self._MENU_ICONS:
                return icons.icon(*self._MENU_ICONS[glyph])
            return theme.emoji_icon(glyph, colour)

        mb = QMenuBar()
        mb.setObjectName("topMenu")
        self._menu_bar = mb

        m_file = mb.addMenu("&File")
        m_file.addAction(ico("➕"), "New target…", self.new_session, "Ctrl+N")
        m_file.addAction(ico("🔌"), "Connect a device…", self.open_connect)
        m_file.addSeparator()
        m_file.addAction(ico("💾"), "Save active output…",
                         self.save_active_output, "Ctrl+S")
        m_file.addAction(ico("📝"), "Save log…", self.save_log)
        m_file.addSeparator()
        m_file.addAction(ico("🖥"), "Create desktop + Start-menu shortcuts",
                         self.make_shortcuts_now)
        m_file.addSeparator()
        m_file.addAction(ico("📤"), "Export saved targets…", self.export_targets)
        m_file.addAction(ico("📥"), "Import saved targets…", self.import_targets)
        m_file.addSeparator()
        m_file.addAction(ico("✖", theme.DANGER), "Exit", self.close, "Ctrl+Q")

        m_view = mb.addMenu("&View")
        m_view.addAction(ico("📹"), "Open webcam (host camera)", self.open_webcam_tab)
        self.act_webcam_pages = m_view.addAction("Webcam page in device tabs")
        self.act_webcam_pages.setCheckable(True)
        self.act_webcam_pages.setChecked(bool(settings_mod.get("show_webcam_page", False)))
        self.act_webcam_pages.setToolTip(
            "Show a Webcam page in every device tab (off: the page is not built at all)")
        self.act_webcam_pages.toggled.connect(self.set_webcam_pages)
        m_view.addAction(ico("🌗"), "Toggle dark / light theme", self.toggle_theme)
        m_view.addAction(ico("📋"), "Toggle log panel", self.toggle_log)

        m_theme = mb.addMenu("&Themes")
        self._theme_menu_actions = self._add_theme_choices(m_theme)

        m_dev = mb.addMenu("&Device")
        m_dev.addAction(ico("📱"), "Mirror (scrcpy)", self._mirror_current)
        m_dev.addAction(ico("📸"), "Screenshot", self._shot_current)
        m_dev.addSeparator()
        m_dev.addAction(ico("🔄"), "Restart ADB server", self.restart_adb_server)
        m_dev.addAction(ico("📶"), "Discover Wi-Fi devices (Android 11+)…",
                        self.discover_wireless)
        m_dev.addAction(ico("🔗"), "Pair device (Android 11+)…", self.pair_device)
        m_dev.addSeparator()
        m_dev.addAction(ico("📢"), "Run a command on ALL devices…",
                        self.broadcast_command)
        m_dev.addAction(ico("🛰"), "Share this PC's devices over the network…",
                        self.share_devices)
        m_dev.addAction(ico("📡"), "Deploy ‘serve’ to remote machines (WinRM)…",
                        self.deploy_serve_remote)

        m_tools = mb.addMenu("&Tools")
        m_tools.addAction(ico("⬆"), "Check for updates / Upgrade",
                          self.upgrade_tools_gui)
        m_tools.addAction(icons.icon("download", "blue"), "adb & scrcpy (versions, updates)…",
                          self.open_tools_window)
        m_tools.addAction(ico("⚙"), "Settings…", self.show_settings)

        m_help = mb.addMenu("&Help")
        m_help.addAction(ico("❓"), "Documentation", self._open_docs, "F1")
        m_help.addAction(ico("ℹ"), "About TurboADB", self._about)

    def make_shortcuts_now(self):
        if thread_running(getattr(self, "_sc", None)):
            self._log("[INFO] Shortcut update is already running.")
            return
        # Creating shell links spawns PowerShell, so it never runs on the UI thread.
        self._sc = _shortcut_worker(force=True)
        self._sc.done.connect(self._on_shortcuts_refreshed)
        self._sc.start()

    def _on_shortcuts_refreshed(self, done):
        res, reason = done
        bad = [k for k, v in (res or {}).items() if not v]
        if bad and reason:
            # nothing was written: the menu's refresh used to say only that
            # both failed, with no word of why
            self._log(f"[WARNING] The shortcuts were not changed: {reason}.")
        elif bad:
            self._log(f"[WARNING] Could not create: {', '.join(bad)}.")
        else:
            self._log("[OK] Desktop + Start-menu shortcuts refreshed.")

    def export_targets(self):
        from PyQt5.QtWidgets import QFileDialog
        if not self.store.sessions:
            QMessageBox.information(self, "Export targets",
                                    "No saved targets to export yet.")
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export saved targets", "turboadb-targets.json",
            "JSON (*.json);;All files (*)")
        if not path:
            return
        try:
            n = self.store.export_to(path)
            self._log(f"[OK] exported {n} target(s) → {path}")
        except Exception as exc:
            self._log(f"[ERROR] export targets: {exc}")

    def import_targets(self):
        from PyQt5.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(
            self, "Import saved targets", "",
            "JSON (*.json);;All files (*)")
        if not path:
            return
        try:
            n = self.store.import_from(path)
            self.refresh_sessions()
            self._log(f"[OK] imported {n} target(s) from {path}")
        except Exception as exc:
            self._log(f"[ERROR] import targets: {exc}")
            QMessageBox.warning(self, "Import targets",
                                f"Couldn't import that file:\n\n{exc}")

    def save_active_output(self):
        t = self._current_tab()
        if not t:
            QMessageBox.information(self, "Save output", "Open a device first.")
            return
        t.save_active_output()

    def save_log(self):
        self.log_panel._save()

    def _about(self):
        QMessageBox.about(
            self, "About TurboADB",
            f"<b>TurboADB {self._version}</b><br><br>"
            "Android ADB + scrcpy device toolkit for automotive/embedded "
            "(Android Automotive / IVI) &amp; general Android.<br><br>"
            "<a href='https://github.com/NVNKENNEDY/turboadb'>"
            "github.com/NVNKENNEDY/turboadb</a><br><br>"
            "Copyright &copy; 2026 Naveen Daniel Kennedy.<br><br>"
            "TurboADB is free software: you can use, change and share it under the "
            "<a href='https://github.com/NVNKENNEDY/turboadb/blob/main/LICENSE'>"
            "GNU General Public License version 3</a>. It comes with no warranty.<br><br>"
            "This app contains PyQt5 (GNU GPL v3) and Qt (GNU LGPL v3). "
            "<a href='https://github.com/NVNKENNEDY/turboadb/blob/main/turboadb/licenses/THIRD-PARTY-NOTICES.md'>Third-party notices</a>")

    # ---- the toolbar (the ribbon before 7.0.0): global actions only ----
    # (device actions live in each device tab)
    def _build_ribbon(self):
        """The toolbar, beside the menus in one top row (MobaXterm-like, so
        the pages get the room).  Its part name stays ``ribbon``
        (``--hide ribbon``, ``set_ui(ribbon=...)``); ``toolbar`` names it too.
        A host that hides only the menu bar keeps the toolbar, on the row
        alone; hiding both hides the row."""
        tb = _SlimToolBar("TurboADB")
        tb.setObjectName("ribbon")
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setIconSize(QSize(16, 16))
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._ribbon = tb
        self._toolbar = tb
        # buttons that show their label while the window is wide enough
        self._toolbar_labelled = []

        def button(text, tooltip, glyph, tone, slot=None, role=None):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tooltip)
            b.setIcon(icons.icon(glyph, tone))
            b.setIconSize(QSize(16, 16))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            if role:
                b.setProperty("role", role)
            if slot is not None:
                b.clicked.connect(lambda _checked=False: slot())
            tb.addWidget(b)
            self._toolbar_labelled.append(b)
            return b

        def menu_button(text, tooltip, glyph, tone, role=None):
            b = button(text, tooltip, glyph, tone, role=role)
            b.setPopupMode(QToolButton.InstantPopup)
            return b

        # Connect: the unified Connect dialog (USB / Network / Remote PC) plus extras.
        dev_btn = menu_button(
            "Connect ▾", "Connect to a device or save a target", "plug", "on-accent", role="ok",
        )
        dmenu = QMenu(dev_btn)
        dmenu.addAction("Connect to a device…", self.open_connect)
        dmenu.addAction("Save a target (without connecting)…", self.new_session)
        dmenu.addSeparator()
        dmenu.addAction("Discover Wi-Fi devices (Android 11+)…",
                        self.discover_wireless)
        dmenu.addAction("Pair device (Android 11+)…", self.pair_device)
        dmenu.addAction("Restart ADB server", self.restart_adb_server)
        dev_btn.setMenu(dmenu)
        self._dev_btn = dev_btn
        button("New target", "Save a phone or head unit as a target (Ctrl+N)",
               "plus-circle", "green", self.new_session)
        tb.addSeparator()
        button("Discover", "Discover Wi-Fi devices (Android 11+)", "wifi", "teal",
               self.discover_wireless)
        button("Pair", "Pair a device for wireless debugging (Android 11+)", "link", "purple",
               self.pair_device)
        tb.addSeparator()
        button("Run on all", "Run a command on ALL devices", "run-all", "orange",
               self.broadcast_command)

        srv_btn = menu_button(
            "ADB server ▾",
            "Start 'turboadb serve' on a remote machine, or share this PC's devices.",
            "server", "purple",
        )
        smenu = QMenu(srv_btn)
        smenu.addAction(theme.emoji_icon("📡"),
                        "Deploy to remote machine(s) (RDP / WinRM)…",
                        self.deploy_serve_remote)
        smenu.addAction(theme.emoji_icon("🛰"), "Share THIS PC's devices…",
                        self.share_devices)
        smenu.addAction(theme.emoji_icon("🛑", theme.DANGER),
                        "Stop sharing & remove auto-start", self.stop_sharing)
        smenu.addSeparator()
        smenu.addAction(theme.emoji_icon("🔄"), "Restart local ADB server",
                        self.restart_adb_server)
        smenu.addAction(icons.icon("download", "blue"), "adb & scrcpy (versions, updates)…",
                        self.open_tools_window)
        srv_btn.setMenu(smenu)
        self._srv_btn = srv_btn

        # Device sections (Terminal, Logcat, Files, …) are the device tab's own
        # tabs; repeating them here stacked a second navigation row on top.
        self.btn_upgrade = menu_button(
            "Tools ▾", "Updates, tool downloads and utilities", "wrench", "amber"
        )
        m_upg = QMenu(self.btn_upgrade)
        m_upg.addAction(icons.icon("refresh", "green"), "Check for updates…", self.upgrade_tools_gui)
        m_upg.addAction(icons.icon("download", "blue"), "adb & scrcpy (versions, updates)…",
                        self.open_tools_window)
        m_upg.addSeparator()
        m_upg.addAction(icons.icon("video", "red"), "Open host webcam", self.open_webcam_tab)
        m_upg.addAction(
            icons.icon("monitor", "teal"),
            "Create desktop and Start-menu shortcuts",
            self.make_shortcuts_now,
        )
        self.btn_upgrade.setMenu(m_upg)

        spacer = QWidget()
        spacer.setObjectName("barSpacer")
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)

        def icon_action(glyph, tone, tooltip, slot):
            action = QAction(icons.icon(glyph, tone), tooltip, self)
            action.setToolTip(tooltip)
            action.triggered.connect(slot)
            tb.addAction(action)
            widget = tb.widgetForAction(action)
            if widget is not None:
                widget.setToolButtonStyle(Qt.ToolButtonIconOnly)
            return action

        # utility icons on the right: theme toggle (glyph = theme you switch TO),
        # log panel, settings, help.  Compact and Exit stay in the View/File menus.
        self._build_theme_toggle(tb)
        self.act_logs = icon_action("panel-bottom", "teal", "Show or hide the log panel", self.toggle_log)
        icon_action("settings", "text", "Settings", self.show_settings)
        icon_action("help", "blue", "Help and documentation", self._open_docs)

        # The top row: the menus, then the toolbar.
        row = QWidget()
        row.setObjectName("topRow")
        row.setAttribute(Qt.WA_StyledBackground, True)
        line = QHBoxLayout(row)
        line.setContentsMargins(4, 1, 4, 1)
        line.setSpacing(4)
        line.addWidget(self.menuBar(), 0, Qt.AlignVCenter)
        line.addWidget(tb, 1, Qt.AlignVCenter)
        self._top_row = row
        self.setMenuWidget(row)

    def _sync_top_row(self) -> None:
        """The top row shows while the menu bar or the toolbar does."""
        row = getattr(self, "_top_row", None)
        if row is None:
            return
        working = getattr(self, "_work_area_saved", None) is not None
        row.setVisible(not working and (not self.menuBar().isHidden() or not self._ribbon.isHidden()))

    # The toolbar's buttons drop their labels below this window width, so
    # the row never cuts a button off.
    _TOOLBAR_LABELS_MIN_WIDTH = 1180

    def resizeEvent(self, event):  # noqa: N802 (Qt's name)
        super().resizeEvent(event)
        wide = self.width() >= self._TOOLBAR_LABELS_MIN_WIDTH
        style = Qt.ToolButtonTextBesideIcon if wide else Qt.ToolButtonIconOnly
        for b in getattr(self, "_toolbar_labelled", ()):
            if b.toolButtonStyle() != style:
                b.setToolButtonStyle(style)

    # ---- the session tree (the sidebar; "sidebar" stays its part name) ----
    def _build_sidebar(self):
        """The session tree: Connected devices, Saved targets (in folders) and
        Recent sessions, each a branch that opens and closes.  It folds to the
        rail on the left edge while a device tab is open, unless it is pinned
        open (see :meth:`_fold_tree_for_tab`)."""
        dock = QDockWidget("Sessions", self)
        dock.setObjectName("sidebarDock")
        dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        # A fixed navigation panel, not a floatable/closable tool window.
        dock.setFeatures(QDockWidget.NoDockWidgetFeatures)
        dock.setTitleBarWidget(QWidget())
        panel = QWidget()
        panel.setObjectName("sidebarPanel")
        panel.setMinimumWidth(240)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(4)

        header = QHBoxLayout()
        header.setSpacing(2)
        title = QLabel("SESSIONS")
        title.setObjectName("sidebarSection")
        add = QToolButton()
        add.setObjectName("iconButton")
        add.setIcon(icons.icon("plus", "accent"))
        add.setToolTip("New target (Ctrl+N)")
        add.clicked.connect(self.new_session)
        pin = QToolButton()
        pin.setObjectName("iconButton")
        pin.setCheckable(True)
        pin.setIcon(icons.icon("pin", "accent"))
        pin.setChecked(bool(settings_mod.get("tree_pinned", False)))
        pin.setToolTip("Keep the tree open while a device is open (off: it folds to the "
                       "rail on the left edge, and › or Ctrl+B brings it back)")
        pin.toggled.connect(self._set_tree_pinned)
        self._tree_pin = pin
        collapse = QToolButton()
        collapse.setObjectName("iconButton")
        collapse.setIcon(icons.icon("chevron-left", "dim"))
        collapse.setToolTip("Hide the tree (Ctrl+B)")
        collapse.clicked.connect(lambda: self._toggle_devices(False))
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(add)
        header.addWidget(pin)
        header.addWidget(collapse)
        lay.addLayout(header)
        from PyQt5.QtWidgets import QShortcut

        QShortcut(QKeySequence("Ctrl+B"), self, activated=lambda: self._toggle_devices())

        self.quick = QLineEdit()
        self.quick.setPlaceholderText("Search or quick connect…")
        self.quick.setToolTip("Filter saved targets; press Enter to open the first match")
        self.quick.addAction(icons.icon("search", "dim"), QLineEdit.LeadingPosition)
        self.quick.textChanged.connect(self._filter_sessions)
        self.quick.returnPressed.connect(self._quick_enter)
        lay.addWidget(self.quick)

        def branch(title, glyph, tone, badge=None):
            """A branch of the tree: its header (a click opens or closes it)
            over its list."""
            from PyQt5.QtWidgets import QFrame
            frame = QFrame()
            frame.setObjectName("sidebarCard")
            box = QVBoxLayout(frame)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(0)
            head = _BranchHeader(title, glyph, tone, badge)
            box.addWidget(head)
            return frame, box, head

        self._device_count = QLabel("0")
        self._device_count.setObjectName("countBadge")
        self._device_count.setToolTip("Devices currently attached")
        self._live_card, live_box, self._live_branch = branch(
            "Connected", "phone-link", "green", self._device_count)
        self.live_list = QListWidget()
        self.live_list.setTextElideMode(Qt.ElideRight)
        self.live_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # name, and under it the serial and state (a narrow sidebar cut the
        # serial off a one-line row)
        self.live_list.setItemDelegate(make_two_line_delegate(self.live_list))
        # Sized to its rows so "Saved targets" starts right below instead of
        # after a large empty gap.
        self.live_list.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        live_model = self.live_list.model()
        live_model.rowsInserted.connect(lambda *_: self._fit_live_list())
        live_model.rowsRemoved.connect(lambda *_: self._fit_live_list())
        live_model.modelReset.connect(self._fit_live_list)
        # itemActivated already fires for both Enter and a double-click.  Wiring
        # itemDoubleClicked too opened the same device twice on one double-click.
        self.live_list.itemActivated.connect(self._open_live)
        live_box.addWidget(self.live_list)
        self._live_branch.toggled.connect(self.live_list.setVisible)
        lay.addWidget(self._live_card)

        self._saved_count = QLabel("0")
        self._saved_count.setObjectName("countBadge")
        self._saved_count.setToolTip("Saved targets")
        self._saved_card, saved_box, self._saved_branch = branch(
            "Saved targets", "bookmark", "blue", self._saved_count)
        self.session_list = QListWidget()
        self.session_list.setItemDelegate(make_two_line_delegate(self.session_list))
        self.session_list.itemDoubleClicked.connect(self._session_double_clicked)
        self.session_list.itemClicked.connect(self._session_clicked)
        self.session_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.session_list.customContextMenuRequested.connect(self._session_menu)
        saved_box.addWidget(self.session_list, 1)
        self._saved_empty = QLabel("No saved targets yet.\nUse + above to add a phone or head unit.")
        self._saved_empty.setObjectName("emptyState")
        self._saved_empty.setWordWrap(True)
        self._saved_empty.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        saved_box.addWidget(self._saved_empty, 1)
        self._saved_branch.toggled.connect(self._show_saved_branch)
        lay.addWidget(self._saved_card, 1)

        self._recent_card, recent_box, self._recent_branch = branch("Recent", "clock", "purple")
        self.recent_list = QListWidget()
        self.recent_list.setItemDelegate(make_two_line_delegate(self.recent_list))
        self.recent_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recent_list.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.recent_list.itemActivated.connect(self._open_recent)
        recent_box.addWidget(self.recent_list)
        self._recent_branch.toggled.connect(self.recent_list.setVisible)
        lay.addWidget(self._recent_card)
        # takes the room the saved targets leave while their branch is closed
        lay.addStretch(0)
        self._tree_layout = lay
        self._closed_folders = set()

        dock.setWidget(panel)
        self.addDockWidget(Qt.LeftDockWidgetArea, dock)
        self._sidebar_dock = dock
        self.refresh_recent()

    def _show_saved_branch(self, shown: bool) -> None:
        """Open or close the Saved targets branch: closed, it gives its room
        to the branches below it."""
        empty = not self.store.sessions
        self.session_list.setVisible(shown and not empty)
        self._saved_empty.setVisible(shown and empty)
        self._tree_layout.setStretchFactor(self._saved_card, 1 if shown else 0)

    def _set_tree_pinned(self, pinned: bool) -> None:
        try:
            settings_mod.update({"tree_pinned": bool(pinned)})
        except (OSError, ValueError) as exc:
            self._log(f"[WARNING] could not save the tree's pin: {exc}")
        if pinned and getattr(self, "_sidebar_auto_hidden", False):
            self._toggle_devices(True)

    # The server's state while a first launch downloads adb (see __init__).
    _ADB_AWAITS_DOWNLOAD = "waiting for the download of adb"
    # What the ADB chip says, its colour, and whether it pulses, per server state.
    _ADB_STATES = {
        "ready": ("ADB ready", "ok", False),
        _ADB_AWAITS_DOWNLOAD: ("Downloading ADB…", "warn", True),
        "starting…": ("ADB starting…", "warn", True),
        "restarting…": ("ADB restarting…", "warn", True),
        "scan issue": ("ADB scan issue", "warn", False),
        "unavailable": ("ADB unavailable", "error", False),
        "restart failed": ("ADB restart failed", "error", False),
    }

    def _build_status_indicators(self):
        """Persistent, compact status facts complement the contextual message.

        The message on the left changes with what happens; these chips keep
        the ADB server, the devices and the version in sight, each coloured by
        its state, and a click opens what belongs to it."""
        bar = self.statusBar()
        self._status_adb = StatusChip()
        self._status_devices = StatusChip()
        self._status_version = StatusChip()
        self._status_adb.set_clickable()
        self._status_adb.clicked.connect(self._show_adb_menu)
        self._status_devices.set_clickable()
        self._status_devices.clicked.connect(lambda: self._toggle_devices(True))
        self._status_version.set_clickable()
        self._status_version.clicked.connect(self.upgrade_tools_gui)
        for chip in (self._status_adb, self._status_devices, self._status_version):
            bar.addPermanentWidget(chip)
        self._set_adb_indicator(self._adb_state)
        self._set_device_indicator([])
        self._set_version_indicator(None)

    def _set_adb_indicator(self, state: str):
        self._adb_state = state
        if not hasattr(self, "_status_adb"):
            return
        text, tone, busy = self._ADB_STATES.get(state, (f"ADB {state}", "info", False))
        self._status_adb.set_state(
            text, tone, busy=busy,
            tooltip=f"ADB server: {state}. Click for the server's options.")

    def _set_device_indicator(self, devices):
        if not hasattr(self, "_status_devices"):
            return
        devices = list(devices or [])
        online = sum(bool(getattr(device, "is_online", False)) for device in devices)
        total = len(devices)
        waiting = [f"{getattr(d, 'serial', '?')}: {getattr(d, 'state', '?')}"
                   for d in devices if not getattr(d, "is_online", False)]
        if not total:
            text, tone = "No devices", "idle"
        elif online == total:
            text, tone = f"{online} device{'' if online == 1 else 's'} online", "ok"
        else:
            text, tone = f"{online} of {total} online", "warn"
        tip = "Click to show the device list."
        if waiting:
            tip = "Not ready:\n" + "\n".join(waiting) + "\n\n" + tip
        self._status_devices.set_state(text, tone, tooltip=tip)

    def _set_version_indicator(self, latest, blocker=""):
        """The version chip; *latest* is a newer TurboADB when one was found,
        *blocker* why pip cannot install it here ("" when it can)."""
        if not hasattr(self, "_status_version"):
            return
        version = self._version or "—"
        if latest:
            click = "Click for how to get it." if blocker else "Click to update."
            self._status_version.set_state(
                f"v{version} · {latest} available", "accent",
                tooltip=f"TurboADB {latest} is available. {click}")
        else:
            self._status_version.set_state(
                f"TurboADB v{version}", "idle", tooltip="Click to check for updates.")

    def _show_adb_menu(self):
        """The ADB server menu (the ribbon's), opened above the ADB chip."""
        menu = getattr(getattr(self, "_srv_btn", None), "menu", lambda: None)()
        if menu is None:
            return
        chip = self._status_adb
        menu.popup(chip.mapToGlobal(chip.rect().topLeft()) - QPoint(0, menu.sizeHint().height()))

    def _build_center(self):
        # The open device tab carries a stripe along its top in its device's colour.
        self.tabs = AnimatedTabWidget(transition_ms=0, indicator_edge="top")
        self.tabs.setObjectName("mainTabs")
        # Paint the stylesheet background (the tab-bar colour) behind the whole
        # tab row, including the strip behind the "+" new-tab corner button.
        self.tabs.setAttribute(Qt.WA_StyledBackground, True)
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        # don't truncate device-tab titles; scroll when there are many
        self.tabs.setElideMode(Qt.ElideNone)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabBar().setExpanding(False)
        self.tabs.tabBar().setDrawBase(False)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._on_main_tab_changed)
        # right-click a tab for the standard close actions
        tb = self.tabs.tabBar()
        tb.setContextMenuPolicy(Qt.CustomContextMenu)
        tb.customContextMenuRequested.connect(self._tab_context_menu)
        corner = QWidget()
        corner.setObjectName("tabCorner")
        corner_row = QHBoxLayout(corner)
        corner_row.setContentsMargins(0, 0, 4, 0)
        corner_row.setSpacing(2)
        plus = QToolButton()
        plus.setObjectName("iconButton")
        plus.setIcon(icons.icon("plus", "accent"))
        plus.setToolTip("Open another device")
        plus.clicked.connect(self.new_session)
        work = QToolButton()
        work.setObjectName("iconButton")
        work.setCheckable(True)
        work.setIcon(icons.icon("maximize", "accent"))
        work.setToolTip("Work area (F11): only the device tabs and their pages; "
                        "press again or F11 to bring back the menus, toolbar, tree and status bar")
        work.toggled.connect(self.toggle_work_area)
        self._work_button = work
        corner_row.addWidget(plus)
        corner_row.addWidget(work)
        self.tabs.setCornerWidget(corner, Qt.TopRightCorner)
        QShortcut(QKeySequence(Qt.Key_F11), self, activated=lambda: self.toggle_work_area())
        # central STACK: a MobaXterm-style welcome page when nothing is open,
        # the device tabs otherwise (so the app never shows a blank rectangle).
        from PyQt5.QtWidgets import QStackedWidget
        from .welcome import WelcomeScreen
        self._center = QStackedWidget()
        self.welcome = WelcomeScreen(self)
        self._center.addWidget(self.welcome)      # index 0 — landing page
        self._center.addWidget(self.tabs)         # index 1 — tabs
        # A slim bar on the left edge, shown while the device list is hidden
        # (by hand or while a device screen is showing), reopens the list.
        self._sidebar_handle = _EdgeHandle()
        self._sidebar_handle.clicked.connect(lambda: self._toggle_devices(True))
        self._sidebar_handle.device_clicked.connect(self.open_live_device)
        self._sidebar_handle.hide()
        central = QWidget()
        central_row = QHBoxLayout(central)
        central_row.setContentsMargins(0, 0, 0, 0)
        central_row.setSpacing(0)
        central_row.addWidget(self._sidebar_handle)
        central_row.addWidget(self._center, 1)
        self.setCentralWidget(central)
        self._update_center()

    def _on_main_tab_changed(self, index):
        """Max view belongs to the device tab on screen: restore the docks for
        every other tab first, then let the current one re-apply its own."""
        current = self.tabs.widget(index)
        for tab in self._device_tabs():
            if tab is not current:
                tab.set_workspace_active(False)
        if isinstance(current, DeviceTab):
            current.set_workspace_active(True)
        self._update_status()

    def _update_center(self):
        """Show the welcome landing page while no device tab is open, and the tab
        area as soon as one is."""
        stack = getattr(self, "_center", None)
        if stack is None:
            return
        stack.setCurrentWidget(self.welcome if self.tabs.count() == 0
                               else self.tabs)

    def _build_log_dock(self):
        self.log_panel = LogPanel()
        dock = QDockWidget("Log", self)
        dock.setWidget(self.log_panel)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        dock.hide()
        self._log_dock = dock

    def _log(self, text: str):
        """Record *text* in the log panel and surface it outside the log.

        Every meaningful message updates the status bar. Unless the log panel
        is open with Silent ticked, every one also shows its toast: actions
        update the one small activity toast in place, and errors update the
        one large red toast at the bottom, which counts a burst ("Error (3)")
        and sounds its alert at most once per burst. Nothing is skipped: a
        second message right after the first ("Wi-Fi on", then "Bluetooth
        off") replaces the first one's text instead of never appearing.
        """
        if not text:
            return
        self.log_panel.append(text)
        # The log panel's own reading of the [TAG], so a message shows the
        # same level (and text) in the panel, the status bar and the toast.
        level, clean, _tag = classify_log_line(text)
        clean = clean.strip()
        # The raw adb command trace is DEBUG noise; it stays in the log only.
        if level == "DEBUG" or not clean or clean.startswith(("$ ", "-> ")):
            return
        tone = {"ERROR": "error", "WARNING": "warn", "OK": "ok"}.get(level, "info")
        first = clean.splitlines()[0]
        timeout = 10000 if tone in ("error", "warn") else 6000
        bar = self.statusBar()
        if hasattr(bar, "show_message"):
            bar.show_message(first, tone, timeout)  # in the colour of its kind
        else:  # a plain QStatusBar: the kind as a word in front
            bar.showMessage({"error": "Error: ", "warn": "Warning: "}.get(tone, "") + first, timeout)
        silent = bool(
            getattr(self.log_panel, "chk_silent", None) and self.log_panel.chk_silent.isChecked()
        )
        dock_open = bool(getattr(self, "_log_dock", None) and self._log_dock.isVisible())
        # "Silent" only mutes popups while the log itself is on screen; it used
        # to mute them always, so with the log closed nothing was ever shown.
        if dock_open and silent:
            return
        from . import fileutil

        if level == "ERROR":
            fileutil.error_toast(self, clean, action_text="Show log", action=self._show_log_dock)
        else:
            fileutil.activity_toast(
                self,
                clean,
                level={"WARNING": "warning", "OK": "ok"}.get(level, "info"),
                action_text="Show log" if level == "WARNING" else "",
                action=self._show_log_dock,
            )

    def _log_trace(self, text: str) -> None:
        """Record an engine diagnostic line in the log panel only: no status
        bar, no toast. A device tab's engine reports every failure itself
        before the page that ran the action reports it, and a car head unit's
        expected refusals must stay the calm hints the pages show."""
        if text:
            self.log_panel.append(text)

    def _show_log_dock(self):
        """Reveal and focus the diagnostic dock from a notification action.

        Notification toasts are tool windows and may be clicked while the main
        window is behind another app or minimised.  Merely showing the dock in
        that state changes its visibility flag without giving the user anything
        to see, which made the toast's ``Show log`` action look inert.
        """
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
        dock = self._log_dock
        dock.setVisible(True)
        dock.show()
        dock.raise_()
        self.log_panel.show()
        self.log_panel.view.setFocus(Qt.OtherFocusReason)
        # A dock can be tabified behind another bottom dock. Raising it again
        # on the next event-loop turn, after the parent has been restored,
        # makes the toast action deterministic.
        def finish_reveal():
            dock.show()
            dock.raise_()
            self.log_panel.view.setFocus(Qt.OtherFocusReason)

        QTimer.singleShot(0, finish_reveal)

    def _install_shortcuts(self):
        # Ctrl+N (New target) and F1 (Docs) live on the menu bar now, so they're
        # not duplicated here (avoids "ambiguous shortcut" warnings).
        for seq, slot in (("Ctrl+T", self.new_session),
                          ("Ctrl+W", self._close_current_tab),
                          ("Ctrl+Return", self.open_selected)):
            QShortcut(QKeySequence(seq), self, activated=slot)

    # ---- live devices ----
    def _start_poll_timer(self):
        if self._closing:
            return
        if not self._timer.isActive():
            # The socket tracker publishes changes immediately.  Poll only as a
            # low-frequency reconciliation fallback rather than duplicating every
            # request and racing tracker updates.
            self._timer.start(self._DEVICE_POLL_INTERVAL_MS)

    def _set_live_message(self, text: str) -> None:
        """Show a meaningful non-device state without pretending it is empty."""
        self.live_list.clear()
        item = QListWidgetItem(text)
        item.setFlags(Qt.NoItemFlags)
        self.live_list.addItem(item)
        # The device rows are gone: the next report must rebuild them even when
        # it lists the same devices (the tracker only reports changes, so a
        # skipped report left the message up for good).
        self._last_device_sigs = None

    @staticmethod
    def _recent_devices_path() -> str:
        return user_path("recent-devices.json")

    def _load_recent_devices(self) -> list[dict]:
        """Return a small, fresh last-confirmed-device cache for launch UI."""
        import json
        import time

        try:
            with open(self._recent_devices_path(), "r", encoding="utf-8") as fh:
                data = json.load(fh)
            saved_at = float(data.get("saved_at", 0))
            devices = data.get("devices")
            if time.time() - saved_at > self._DEVICE_CACHE_MAX_AGE_SECONDS:
                return []
            if not isinstance(devices, list):
                return []
            return [
                {"serial": str(d["serial"]), "label": str(d.get("label") or "device")}
                for d in devices
                if isinstance(d, dict) and str(d.get("serial") or "").strip()
            ]
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return []

    def _save_recent_devices(self, devices) -> None:
        """Persist only real online-device identities, never a transient empty scan."""
        import time

        records = [
            {"serial": d.serial, "label": d.label or d.model or "device"}
            for d in devices
            if getattr(d, "is_online", False) and getattr(d, "serial", "")
        ]
        if not records:
            return
        try:
            from .settings import _atomic_write_json

            _atomic_write_json(
                self._recent_devices_path(),
                {"saved_at": time.time(), "devices": records},
            )
        except Exception:
            # The cache is only a launch-time convenience; device detection
            # must still work when a profile directory is read-only.
            pass

    def _show_cached_devices(self) -> None:
        """Display last-confirmed devices while retaining honest live state."""
        self.live_list.clear()
        for dev in self._cached_devices:
            serial = dev["serial"]
            label = dev["label"]
            item = QListWidgetItem(f"🔄  {label}")
            item.setData(SECOND_LINE, f"{serial}  ·  verifying…")
            # Do not let a stale item launch a second `adb start-server` while
            # the startup worker already owns the daemon.  It becomes a normal
            # live, connectable item as soon as ADB confirms it.
            item.setFlags(Qt.NoItemFlags)
            item.setToolTip(
                f"{label}\n{serial}\n\nThis device was confirmed on the previous session. "
                "TurboADB is verifying the current ADB connection."
            )
            self.live_list.addItem(item)

    def _expire_cached_hint(self) -> None:
        """Do not leave a stale-device hint masquerading as a live result."""
        if self._cached_devices and not self._last_device_sigs:
            self._set_live_message("🔄  Starting bundled ADB…")

    def _begin_adb_startup(self, *, retry: bool = False) -> None:
        """Start a cold local daemon once, without blocking the live tracker."""
        if self._closing or thread_running(getattr(self, "_adb_init", None)):
            return
        if self._adb_state == self._ADB_AWAITS_DOWNLOAD:
            self._set_adb_indicator("starting…")  # the download is over
        if not retry:
            self._adb_retries_left = self._ADB_RETRIES
        # Do not replace a result which the tracker/socket probe may already
        # have delivered during a warm launch.  A cold daemon is still started
        # in the worker below, but the rest of the UI remains ready at once.
        # A retry keeps the "unavailable" message until something answers.
        if not retry and not self._last_device_sigs and not self._cached_devices:
            self._set_live_message("🔄  Connecting to ADB…")
        self._adb_init = _AdbInitThread(adb_path=gui_adb_path())
        self._adb_init.ready.connect(self._on_adb_ready)
        self._adb_init.note.connect(self._log)
        self._adb_init.start()

    def _log_adb_environment(self) -> None:
        """Say once, at launch, when the environment moves the adb server or
        pins the adb TurboADB uses."""
        from ..tools import adb_server_env_note

        note = adb_server_env_note()
        if note:
            self._log(f"[{note[0]}] {note[1]}")
        self._log_stale_adb_setting()
        env = (os.environ.get("TURBOADB_ADB") or "").strip()
        if env:
            from ..tools import _path_candidate

            found = _path_candidate("adb", env)
            if found:
                self.log_panel.append(f"[INFO] Using the adb from TURBOADB_ADB: {found}")
            else:
                # The window goes on with the Settings path or the managed
                # copy (gui_adb_path); it used to say it ran the variable's.
                self._log(f"[WARNING] TURBOADB_ADB={env} names no adb, so TurboADB uses "
                          f"{gui_adb_path() or 'the adb it finds'} instead. Correct or "
                          "remove the variable.")

    def _log_stale_adb_setting(self) -> None:
        """Say in the log panel when the adb path in Settings names no adb and
        another one is used instead (``tools.stale_setting_note``): the
        warning used to reach only turboadb.log."""
        try:
            from ..tools import stale_setting_note

            stale = stale_setting_note("adb")
        except Exception:
            return
        if stale:
            self._log(f"[WARNING] {stale}")

    def _start_device_tracker(self):
        if self._closing or thread_running(getattr(self, "_tracker", None)):
            return
        self._tracker = _DeviceTracker(adb_path=gui_adb_path())
        self._tracker.result.connect(self._on_tracked_devices)
        self._tracker.start()

    def _on_tracked_devices(self, devices):
        """A report from the device tracker: adb's own change feed, so the
        newest device list there is."""
        self._tracker_reports += 1
        self._on_devices(devices)

    def _on_adb_ready(self, ok: bool, msg: str):
        if ok:
            self._last_adb_failure = ""
            self._adb_retries_left = self._ADB_RETRIES
            self._set_adb_indicator("ready")
            self._log(f"[OK] {msg}")
            self._poll_devices()
            self._start_device_tracker()
            self._start_poll_timer()
        else:
            # A retry that fails the same way is not a new warning.
            repeated = msg == self._last_adb_failure
            self._last_adb_failure = msg
            self._log(f"[DEBUG] {msg}" if repeated else f"[WARNING] {msg}")
            self._set_adb_indicator("unavailable")
            self._cached_devices = []
            self._set_live_message("⚠  ADB unavailable — see the log")
            # The daemon often answers moments after a slow start.  The tracker
            # keeps reconnecting and the fallback poll keeps scanning (either one
            # ends this state), and the start itself is tried again a few times.
            self._start_device_tracker()
            if not self._server_task_running():
                self._start_poll_timer()
            self._schedule_adb_retry()
        # Tabs a tools update paused go on now that this start is known.
        waiting, self._tabs_awaiting_adb = self._tabs_awaiting_adb, []
        self._release_tabs(waiting, ok, "the tools update")

    def _schedule_adb_retry(self) -> None:
        if self._closing or self._adb_retries_left <= 0:
            return
        self._adb_retries_left -= 1
        QTimer.singleShot(self._ADB_RETRY_MS, self._retry_adb_startup)

    def _retry_adb_startup(self) -> None:
        if self._closing or self._adb_state == "ready":
            return
        if self._server_task_running():
            return  # the restart, share or download starts ADB itself when done
        self._begin_adb_startup(retry=True)

    def _adb_answering(self) -> None:
        """A device report arrived, so the daemon answers: end a failed or
        slow start (the pill and the sidebar stayed on "unavailable" for the
        rest of the session) and make sure the fallback poll runs."""
        was_down = self._adb_state in ("unavailable", "scan issue", "restart failed")
        self._set_adb_indicator("ready")
        self._last_adb_failure = self._last_poll_error = ""
        if was_down:
            self._log("[OK] ADB server is answering again")
        self._start_poll_timer()

    def _server_task_running(self) -> bool:
        """True while a worker kills, restarts, re-shares or replaces the daemon
        (a self-update replaces adb.exe too)."""
        return any(
            thread_running(getattr(self, name, None))
            for name in ("_as", "_share", "_unshare", "_dl", "_upd_run")
        )

    def _poll_devices(self, *, socket_only: bool = False):
        if getattr(self, "_closing", False) or thread_running(self._poll):
            return
        if self._server_task_running():
            # `adb devices` would auto-start a daemon in the kill→start gap (or
            # re-lock adb.exe mid-replace).  A socket probe can't start one.
            socket_only = True
        self._poll = _DevicesPoll(adb_path=gui_adb_path(), socket_only=socket_only)
        since = getattr(self, "_tracker_reports", 0)
        self._poll.result.connect(
            lambda devices, since=since: self._on_polled_devices(devices, since))
        self._poll.failed.connect(
            lambda detail, since=since: self._on_poll_failed(detail, since))
        self._poll.start()

    def _on_polled_devices(self, devices, since: int) -> None:
        """A device scan's result, unless the tracker reported while it ran.

        A scan can take seconds (``adb devices`` behind a slow server), and
        its list, older than the tracker's report, replaced that report until
        the next change or poll."""
        if self._tracker_reports == since:
            self._on_devices(devices)

    def _on_poll_failed(self, detail: str, since: int) -> None:
        """A scan that failed while the tracker was reporting says nothing
        about the server now: the tracker's report shows it answers."""
        if self._tracker_reports == since:
            self._on_device_poll_error(detail)

    def _on_device_poll_error(self, detail: str):
        """Keep a known device list stable, but never hide a real ADB failure."""
        # The fallback poll keeps running while ADB is down: the same failure
        # every 15 s is logged once.
        repeated = detail == self._last_poll_error
        self._last_poll_error = detail
        self._log(f"[{'DEBUG' if repeated else 'WARNING'}] Device scan failed: {detail[:400]}")
        if self._adb_state == "unavailable":
            return  # the startup failure is already on screen
        self._set_adb_indicator("scan issue")
        if not self._last_device_sigs:
            self._cached_devices = []
            self._set_live_message("⚠  Device scan failed — see the log")

    def _confirm_empty_soon(self) -> None:
        if self._closing or self._empty_confirm_pending:
            return
        self._empty_confirm_pending = True
        QTimer.singleShot(self._EMPTY_CONFIRM_MS, self._confirm_empty_devices)

    def _confirm_empty_devices(self) -> None:
        """Ask the server again after an empty report, until the answer is in
        (a socket probe that cannot answer is tried up to three times)."""
        self._empty_confirm_pending = False
        if (self._closing or not self._empty_device_count or not self._last_device_sigs
                or self._empty_confirm_tries >= 3):
            # a device came back, the empty list is shown, or no answer came
            self._empty_confirm_tries = 0
            return
        self._empty_confirm_tries += 1
        if not thread_running(self._poll):
            self._poll_devices(socket_only=True)
        self._confirm_empty_soon()

    def _on_devices(self, devices):
        # Any report, even an empty one, proves the daemon answers.
        if self._adb_state != "ready" and not self._server_task_running():
            self._adb_answering()
        # Debounce: if devices is empty but we previously had devices, require 2 consecutive
        # empty reports before clearing the UI or logging disconnection. This avoids UI
        # flicker and false disconnect alarms during transient socket hiccups.
        if not devices:
            self._empty_device_count += 1
            if self._empty_device_count < 2 and self._last_device_sigs:
                self._set_device_indicator(self._live_devices)
                # The tracker reports a removal once, then stays quiet: the
                # second report is a probe, not the next 15 s poll.
                self._confirm_empty_soon()
                return
        else:
            self._empty_device_count = 0

        # Signature of current device list
        new_sigs = tuple((d.serial, d.state, d.label, d.is_online) for d in devices) if devices else ()
        if self._last_device_sigs is not None and new_sigs == self._last_device_sigs:
            # Device list has not changed at all! Do not clear live_list or rebuild items.
            self._set_device_indicator(devices)
            return
        self._last_device_sigs = new_sigs

        self._live_devices = devices
        self.devices_changed.emit(list(devices))
        self._set_device_indicator(devices)
        # A live result replaces the last session's "verifying…" hint, empty or not.
        self._cached_devices = []
        if devices:
            self._save_recent_devices(devices)
        if hasattr(self, "welcome"):
            self.welcome.refresh_status(devices)
        if hasattr(self, "_device_count"):
            self._device_count.setText(str(len(devices)))
        self.live_list.clear()
        if not devices:
            it = QListWidgetItem("No devices connected")
            it.setFlags(Qt.NoItemFlags)
            it.setData(INDENT, _TREE_INDENT)
            self.live_list.addItem(it)
            if getattr(self, "_sidebar_handle", None) is not None:
                self._sidebar_handle.set_devices([])
            if self._seen_serials:
                self._log("[INFO] All devices disconnected")
                self._seen_serials = set()
            self._update_status()
            return

        current_serials = {d.serial for d in devices}
        if self._seen_serials is None or current_serials != self._seen_serials:
            for d in devices:
                if self._seen_serials is None or d.serial not in self._seen_serials:
                    self._log(
                        f"[OK] Device found: {d.label or d.model or 'device'} · {d.serial} ({d.state})"
                    )
            self._seen_serials = current_serials

        kinds = _known_kinds()
        for d in devices:
            # The name, and under it the serial and state (a line of its own,
            # so a narrow sidebar never cuts the serial off); the serial in
            # UserRole is the exact session connection.  The status dot is the
            # row icon, drawn in the theme's colour each time (a colour fixed
            # here outlived a theme switch).
            it = QListWidgetItem(d.label or d.model or "device")
            it.setData(SECOND_LINE, f"{d.serial}  ·  {d.state}")
            it.setIcon(icons.device_icon(kinds.get(d.serial) or _serial_kind(d.serial),
                                         "ok" if d.is_online else "warn"))
            it.setData(Qt.UserRole, d.serial)
            it.setData(INDENT, _TREE_INDENT)
            it.setToolTip(f"{d.label or d.model or 'device'}\n{d.serial}\nState: {d.state}")
            self.live_list.addItem(it)
        handle = getattr(self, "_sidebar_handle", None)
        if handle is not None:
            handle.set_devices([(d.serial, d.label or d.model or d.serial,
                                 kinds.get(d.serial) or _serial_kind(d.serial),
                                 "ok" if d.is_online else "warn") for d in devices])
        self._update_status()

    def _open_live(self, item):
        serial = item.data(Qt.UserRole)
        if serial:
            self.open_live_device(serial)

    def _live_session(self, serial):
        """``(target, tab name)`` for the connected device *serial*: a network
        device (``host:port``) by its host and port, any other by serial, and
        named after its model."""
        live = next((d for d in self._live_devices if d.serial == serial), None)
        friendly = (
            getattr(live, "model", "")
            or getattr(live, "product", "")
            or getattr(live, "device", "")
            or serial
        )
        host, port = _network_target(serial)
        is_net = host is not None
        session = {"name": friendly, "type": "network" if is_net else "usb",
                   "serial": "" if is_net else serial,
                   "host": host or "",
                   "port": port if is_net else 5555}
        return session, friendly

    def open_live_device(self, serial) -> None:
        """Open the connected device *serial* exactly as double-clicking it in
        the sidebar does (an already open device is offered, not duplicated)."""
        session, friendly = self._live_session(serial)
        self._open_session(session, friendly)

    # ---- saved sessions ----
    # Distinct glyphs per target type, muted to match the calm palettes; the
    # light-theme colours are deep enough to read on the stone sidebar.
    #   type -> (glyph, dark-theme colour, light-theme colour)
    _TYPE_ICON = {
        "usb": ("usb", "green"),         # local USB device
        "network": ("wifi", "blue"),     # device by IP
        "remote": ("server", "purple"),  # device on another PC
    }

    def refresh_sessions(self):
        """List the saved targets: folders first (each opens and closes with a
        click), then the targets in no folder."""
        self.session_list.clear()
        closed = getattr(self, "_closed_folders", set())
        kinds = _known_kinds()
        folders, loose = {}, []
        for s in self.store.sessions:
            folder = str(s.get("folder") or "").strip()
            if folder:
                folders.setdefault(folder, []).append(s)
            else:
                loose.append(s)

        def add_target(s, folder):
            t = s.get("type") or "usb"
            tgt = _target_address(s)
            name = s.get("name") or tgt
            # The name, and under it where it points: the serial of a USB
            # target, host:port of a network one (a line of its own, so a
            # narrow sidebar never cuts it off).
            it = QListWidgetItem(name)
            it.setData(SECOND_LINE, f"{tgt} (USB)" if t == "usb" else tgt)
            it.setToolTip(f"{name}\n{tgt}")
            kind = kinds.get(_kind_key(s))
            if kind:
                it.setIcon(icons.device_icon(kind))
            else:
                glyph, tone = self._TYPE_ICON.get(t, self._TYPE_ICON["usb"])
                it.setIcon(icons.icon(glyph, tone))
            it.setData(Qt.UserRole, s.get("name"))
            it.setData(IN_FOLDER, folder)
            it.setData(INDENT, _TREE_INDENT * (2 if folder else 1))
            self.session_list.addItem(it)

        for folder in sorted(folders, key=str.casefold):
            head = QListWidgetItem(folder)
            head.setIcon(icons.icon("folder", "amber"))
            head.setData(FOLDER_NAME, folder)
            head.setData(BRANCH_OPEN, folder not in closed)
            head.setData(INDENT, _TREE_INDENT)
            count = len(folders[folder])
            head.setToolTip(f"{folder}: {count} target{'' if count == 1 else 's'}. "
                            "Click to open or close it; right-click to rename or remove it.")
            head.setFlags(Qt.ItemIsEnabled)
            self.session_list.addItem(head)
            for s in folders[folder]:
                add_target(s, folder)
        for s in loose:
            add_target(s, "")
        count = getattr(self, "_saved_count", None)
        if count is not None:
            count.setText(str(len(self.store.sessions)))
        if hasattr(self, "_saved_empty"):
            empty = not self.store.sessions
            branch = getattr(self, "_saved_branch", None)
            shown = branch is None or branch.is_open()
            self.session_list.setVisible(shown and not empty)
            self._saved_empty.setVisible(shown and empty)
        self._filter_sessions(self.quick.text())

    def _fit_live_list(self):
        """Height = its rows (1 to 6), so the sidebar has no dead gap."""
        rows = self.live_list.count()
        heights = [max(self.live_list.sizeHintForRow(i), 24) for i in range(min(rows, 6))]
        content = sum(heights) if heights else 24
        self.live_list.setFixedHeight(content + 2 * self.live_list.frameWidth() + 2)

    def _filter_sessions(self, text):
        """Show the targets *text* finds (by name or address), and every
        target of an open folder while nothing is typed."""
        text = (text or "").lower()
        closed = getattr(self, "_closed_folders", set())
        heads, found = {}, set()
        for i in range(self.session_list.count()):
            it = self.session_list.item(i)
            folder = it.data(FOLDER_NAME)
            if folder is not None:
                heads[folder] = it
                continue
            inside = it.data(IN_FOLDER) or ""
            shown = f"{it.text()}\n{it.data(SECOND_LINE) or ''}".lower()  # a serial finds it too
            match = not text or text in shown
            if match:
                found.add(inside)
            it.setHidden(not match or (not text and bool(inside) and inside in closed))
        for folder, head in heads.items():
            head.setHidden(bool(text) and folder not in found)

    def _quick_enter(self):
        for i in range(self.session_list.count()):
            it = self.session_list.item(i)
            if not it.isHidden() and it.data(Qt.UserRole):
                self.session_list.setCurrentItem(it)
                self.open_selected()
                return
        host = self.quick.text().strip()
        if host:
            # treat free text as a host[:port] network target
            self.new_session(prefill_host=host)

    def _session_clicked(self, item) -> None:
        """A click on a folder opens or closes it."""
        folder = item.data(FOLDER_NAME) if item is not None else None
        if folder is None:
            return
        closed = self._closed_folders
        if folder in closed:
            closed.discard(folder)
        else:
            closed.add(folder)
        item.setData(BRANCH_OPEN, folder not in closed)
        self._filter_sessions(self.quick.text())

    def _session_double_clicked(self, item) -> None:
        """A double-click opens a target; on a folder, the click already
        opened or closed it."""
        if item is not None and item.data(FOLDER_NAME) is None:
            self.open_selected()

    def _session_menu(self, pos):
        menu = QMenu(self)
        menu.addAction(icons.icon("plus", "accent"), "New target…", self.new_session)
        item = self.session_list.itemAt(pos)
        folder = item.data(FOLDER_NAME) if item is not None else None
        if folder is not None:
            menu.addSeparator()
            menu.addAction(icons.icon("rename", "blue"), "Rename folder…",
                           lambda: self._rename_folder(folder))
            menu.addAction(icons.icon("folder", "amber"), "Remove folder (keep its targets)",
                           lambda: self._rename_folder(folder, ""))
        elif item is not None:
            self.session_list.setCurrentItem(item)
            menu.addSeparator()
            menu.addAction(icons.icon("plug", "green"), "Open / Connect", self.open_selected)
            menu.addAction(icons.icon("edit", "blue"), "Edit…", self.edit_session)
            menu.addAction(icons.icon("copy", "blue"), "Duplicate", self._duplicate_session)
            move = menu.addMenu(icons.icon("folder", "amber"), "Move to folder")
            self._fill_move_menu(move, item.data(Qt.UserRole), item.data(IN_FOLDER) or "")
            menu.addSeparator()
            menu.addAction(icons.icon("trash", "danger"), "Delete", self.delete_session)
        menu.exec_(self.session_list.viewport().mapToGlobal(pos))

    # ---- folders of saved targets ----
    def _folders(self) -> list:
        return sorted({str(s.get("folder") or "").strip() for s in self.store.sessions} - {""},
                      key=str.casefold)

    def _fill_move_menu(self, menu, name, current: str) -> None:
        """Move to folder ▸ every folder, a new one, or out of its folder."""
        for folder in self._folders():
            action = menu.addAction(folder, lambda f=folder: self._move_to_folder(name, f))
            action.setCheckable(True)
            action.setChecked(folder == current)
        if self._folders():
            menu.addSeparator()
        menu.addAction(icons.icon("folder-plus", "amber"), "New folder…",
                       lambda: self._move_to_new_folder(name))
        if current:
            menu.addAction("Out of the folder", lambda: self._move_to_folder(name, ""))

    def _move_to_new_folder(self, name) -> None:
        folder, ok = QInputDialog.getText(self, "New folder", f"Folder for '{name}':")
        folder = str(folder or "").strip()
        if ok and folder:
            self._move_to_folder(name, folder)

    def _move_to_folder(self, name, folder: str) -> None:
        try:
            self.store.set_folder(name, folder)
        except (OSError, ValueError) as exc:
            self._targets_error(f"move '{name}'", exc)
            return
        self._closed_folders.discard(folder)
        self.refresh_sessions()
        self._log(f"[OK] '{name}' is now in {folder!r}" if folder
                  else f"[OK] '{name}' is in no folder now")

    def _rename_folder(self, folder: str, new: str = None) -> None:
        """Rename *folder*, or (``new=""``) remove it and keep its targets."""
        if new is None:
            new, ok = QInputDialog.getText(self, "Rename folder", "New name:", text=folder)
            new = str(new or "").strip()
            if not ok or not new or new == folder:
                return
        try:
            self.store.rename_folder(folder, new)
        except (OSError, ValueError) as exc:
            self._targets_error(f"change the folder '{folder}'", exc)
            return
        if folder in self._closed_folders:
            self._closed_folders.discard(folder)
            if new:
                self._closed_folders.add(new)
        self.refresh_sessions()
        self._log(f"[OK] Folder '{folder}' renamed to '{new}'" if new
                  else f"[OK] Folder '{folder}' removed; its targets are kept")

    # ---- recent sessions (the tree's Recent branch) ----
    _RECENT_MAX = 8

    @staticmethod
    def _recent_sessions_path() -> str:
        return user_path("recent-sessions.json")

    def _load_recent_sessions(self) -> list:
        import json

        from .sessions import normalize_session
        try:
            with open(self._recent_sessions_path(), "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return []
        entries = []
        for entry in data if isinstance(data, list) else []:
            try:
                session = normalize_session(entry["session"])
                entries.append({"name": str(entry.get("name") or session["name"]),
                                "session": session, "terminal": bool(entry.get("terminal")),
                                "at": float(entry.get("at") or 0)})
            except (KeyError, TypeError, ValueError):
                continue
        return entries[: self._RECENT_MAX]

    def _remember_recent(self, session, name: str, terminal_only: bool) -> None:
        """Put the session just opened at the top of Recent."""
        import time

        from .sessions import normalize_session
        try:
            session = normalize_session(dict(session, name=session.get("name") or name))
        except (ValueError, TypeError):
            return
        key = (_kind_key(session), bool(terminal_only))
        entries = [e for e in self._load_recent_sessions()
                   if (_kind_key(e["session"]), e["terminal"]) != key]
        entries.insert(0, {"name": name, "session": session, "terminal": bool(terminal_only),
                           "at": time.time()})
        try:
            from .settings import _atomic_write_json

            _atomic_write_json(self._recent_sessions_path(), entries[: self._RECENT_MAX])
        except Exception:
            pass  # Recent is a convenience; a read-only profile must not stop a tab
        self.refresh_recent()

    def refresh_recent(self) -> None:
        recent = getattr(self, "recent_list", None)
        if recent is None:
            return
        recent.clear()
        kinds = _known_kinds()
        entries = self._load_recent_sessions()
        for entry in entries:
            session = entry["session"]
            label = entry["name"] + (" · Terminal" if entry["terminal"] else "")
            it = QListWidgetItem(label)
            it.setData(SECOND_LINE, f"{_target_address(session)}  ·  {_when(entry['at'])}")
            kind = "terminal" if entry["terminal"] else (kinds.get(_kind_key(session)) or "phone")
            it.setIcon(icons.device_icon(kind))
            it.setData(Qt.UserRole, entry)
            it.setData(INDENT, _TREE_INDENT)
            it.setToolTip(f"{label}\n{_target_address(session)}\nDouble-click to open it again")
            recent.addItem(it)
        self._recent_card.setVisible(bool(entries))
        rows = min(len(entries), 4)
        height = sum(max(recent.sizeHintForRow(i), 24) for i in range(rows))
        recent.setFixedHeight(height + 2 * recent.frameWidth() + 2)

    def _open_recent(self, item) -> None:
        entry = item.data(Qt.UserRole) if item is not None else None
        if not isinstance(entry, dict):
            return
        if entry.get("terminal"):
            self._add_device_tab(dict(entry["session"]), entry["name"], terminal_only=True)
        else:
            self._open_session(dict(entry["session"]), entry["name"])

    def _selected_name(self):
        it = self.session_list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _targets_error(self, what: str, exc: BaseException) -> None:
        """Say plainly that a change to the saved targets was not written.

        The store raises OSError or ValueError, and leaves sessions.json
        alone, when the file can't be read (nor copied aside first) or keeps
        failing to open; that used to reach the user as the generic
        "Unexpected error" popup."""
        self._log(f"[ERROR] Could not {what}: {exc}")
        QMessageBox.warning(self, "Saved targets", f"Could not {what}.\n\n{exc}")

    def _duplicate_session(self):
        name = self._selected_name()
        s = dict(self.store.get(name) or {}) if name else {}
        if not s:
            return
        # "HU (copy)", then "HU (copy) (2)": a second Duplicate replaced the
        # first copy, and any change made to it since.
        s["name"] = self.store.unique_name(f"{s.get('name') or 'device'} (copy)")
        try:
            self.store.save(s)
        except (OSError, ValueError) as exc:
            self._targets_error(f"duplicate '{name}'", exc)
            return
        self.refresh_sessions()
        self._log(f"[OK] Duplicated '{name}' as '{s['name']}'")

    def new_session(self, *_, prefill_host=None):
        dlg = SessionDialog(self)
        if prefill_host:
            dlg.mode.setCurrentIndex(1)
            host, port = parse_host_port(prefill_host, None)
            dlg.host.setText(host)
            if port is not None:
                dlg.port.setValue(port)
        # SessionDialog validates the target (name included) before accepting,
        # and deletes itself once closed.
        if dlg.exec_() != dlg.Accepted:
            return
        s = dlg.result_session()
        try:
            self.store.save(s)
        except (OSError, ValueError) as exc:
            self._targets_error(f"save the target '{s['name']}'", exc)
            return
        self.refresh_sessions()
        self._log(f"[OK] Saved target '{s['name']}'")

    def edit_session(self):
        name = self._selected_name()
        if not name:
            return
        dlg = SessionDialog(self, existing=self.store.get(name))
        if dlg.exec_() == dlg.Accepted:
            # result_session() carries previous_name, so a rename replaces the
            # old entry instead of leaving a copy behind.
            changed = dlg.result_session()
            folder = (self.store.get(name) or {}).get("folder")
            if folder and "folder" not in changed:
                changed["folder"] = folder  # the dialog does not show folders
            try:
                self.store.save(changed)
            except (OSError, ValueError) as exc:
                self._targets_error(f"save the changes to '{name}'", exc)
                return
            self.refresh_sessions()

    def delete_session(self):
        name = self._selected_name()
        if name and QMessageBox.question(self, "Delete",
                                         f"Delete '{name}'?") == QMessageBox.Yes:
            try:
                self.store.delete(name)
            except (OSError, ValueError) as exc:
                self._targets_error(f"delete '{name}'", exc)
                return
            self.refresh_sessions()

    def open_selected(self):
        name = self._selected_name()
        if not name:
            QMessageBox.information(self, "Connect", "Select a target first.")
            return
        s = self.store.get(name)
        self._open_session(s, name)

    @staticmethod
    def _session_identity(session):
        """A stable device identity, independent of a user-editable tab name."""
        return session_identity(session)

    def _resolve_identity(self, identity):
        """Map an 'only device' USB target (empty serial) to the one live USB
        device adb would pick, so it matches a tab opened from that device.

        A USB target whose serial is a network address (``host:port``) is
        that network device: adb reaches it the same way, and a second tab of
        it must be noticed as one."""
        if identity and identity[0] == "usb" and identity[1]:
            host, port = _network_target(identity[1])
            if host is not None:
                return ("network", host.strip("[]").lower(), str(port))
            return identity
        if identity != ("usb", ""):
            return identity
        online = [d for d in self._live_devices if getattr(d, "is_online", False)]
        if len(online) == 1:
            serial = str(getattr(online[0], "serial", "") or "")
            if serial and _network_target(serial) == (None, None):
                return ("usb", serial)
        return identity

    def _tab_identity(self, tab):
        identity = self._session_identity(getattr(tab, "session", None))
        if identity == ("usb", ""):
            serial = str(getattr(getattr(tab, "handler", None), "serial", "") or "")
            if serial:
                identity = ("usb", serial)
        return self._resolve_identity(identity)

    def _open_session(self, s, name):
        from .sessions import normalize_session

        try:
            # Unsaved targets from Connect intentionally have an empty name.
            # Give the transient tab its display label before applying the same
            # validation used for persistent session files.
            if isinstance(s, dict) and not str(s.get("name") or "").strip():
                s = dict(s)
                s["name"] = name or "device"
            s = normalize_session(s)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid target", str(exc))
            self._log(f"[ERROR] cannot open '{name}': {exc}")
            return
        identity = self._resolve_identity(self._session_identity(s))
        if identity is not None:
            for index in range(self.tabs.count()):
                tab = self.tabs.widget(index)
                # A terminal-only tab is intentionally an extra shell session,
                # not a replacement for the full device workspace.  It must
                # never prevent the user from opening Device Control later.
                if (
                    not getattr(tab, "_terminal_only", False)
                    and getattr(tab, "session", None) is not None
                    and self._tab_identity(tab) == identity
                ):
                    self._open_duplicate_device(s, name, index)
                    return
        self._add_device_tab(s, name)

    def _open_terminal_session(self, tab, name: str) -> None:
        """*tab* asked for another terminal session: the same extra terminal
        tab that opening an already-open device offers, without the question
        (the user just asked for exactly this)."""
        session = getattr(tab, "session", None)
        if session is None:
            return
        self._add_device_tab(dict(session), name, terminal_only=True)

    def _open_duplicate_device(self, session, name: str, existing_index: int) -> None:
        """Handle a second request for an open device without silently refusing
        the useful case: an independent trio of shell terminals."""
        action = settings_mod.get("duplicate_device_action") or "ask"
        if action == "ask":
            answer = QMessageBox.question(
                self,
                "Device already open",
                f"'{name}' already has a full Device Control tab.\n\n"
                "Open an additional terminal session with Android Shell, "
                "PowerShell and Command Prompt?\n\n"
                "You can remember this choice in Settings → Startup.",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            action = "terminal" if answer == QMessageBox.Yes else "focus"
        if action == "terminal":
            self._add_device_tab(session, name, terminal_only=True)
            return
        self.tabs.setCurrentIndex(existing_index)
        self._update_center()
        self._log(f"[INFO] '{name}' is already open; focused its Device Control tab.")

    def _add_device_tab(self, session, name: str, *, terminal_only: bool = False) -> None:
        """Create either the full workspace or a deliberately slim terminal
        session.  Both use independent interactive terminal processes."""
        w = DeviceTab(session, terminal_only=terminal_only)
        w.log.connect(self._log)
        # The engine's own diagnostics (the adb command trace and its
        # "[ERROR] <action> failed" lines) go to the log only: the page that ran
        # the action reports the outcome once, so one failure is one toast.
        trace = getattr(w, "trace", None)
        if trace is not None:
            trace.connect(self._log_trace)
        self._watch_connection(w)
        w.screen_active.connect(self._on_screen_active)
        # More -> New terminal session / right-click the Terminal tab
        # (a stand-in tab may not have the signal)
        request = getattr(w, "terminal_session_requested", None)
        if request is not None:
            request.connect(lambda ww=w, n=name: self._open_terminal_session(ww, n))
        if terminal_only:
            w.title_changed.connect(
                lambda title, ww=w: self._set_tab_title(ww, f"{title} · Terminal")
            )
            label = f"{name} · Terminal"
            kind = "terminal"
        else:
            w.title_changed.connect(lambda title, ww=w: self._set_tab_title(ww, title))
            label = name
            kind = _known_kinds().get(_kind_key(session)) or _serial_kind(session.get("serial"))
        # The tab's icon: what the device is, with a dot for its state
        # (amber until it has connected).
        w._tab_kind, w._tab_state = kind, "warn"
        for signal, slot in (("kind_changed", getattr(self, "_on_tab_kind", None)),
                             ("state_changed", getattr(self, "_on_tab_state", None))):
            sig = getattr(w, signal, None)
            if sig is not None and slot is not None:
                sig.connect(lambda value, ww=w, f=slot: f(ww, value))
        idx = self.tabs.addTab(w, label)
        self.tabs.setTabIcon(idx, icons.device_icon(kind, "warn"))
        tone = getattr(self.tabs, "set_tab_tone", None)
        if tone is not None:
            tone(w, icons.DEVICE_KINDS[kind][1])
        self.tabs.setCurrentIndex(idx)
        self._update_center()
        for hook in ("_remember_recent", "_fold_tree_for_tab"):
            method = getattr(self, hook, None)
            if method is None:
                continue
            if hook == "_remember_recent":
                method(session, name, terminal_only)
            else:
                method()
        self._log(
            f"Opening terminal session for '{name}'…"
            if terminal_only
            else f"Opening '{name}'…"
        )
        if hasattr(w, "start_connect"):
            w.start_connect()

    # ---- saving connected devices as targets ----
    # Tab labels that say nothing about which device a target is.
    _PLACEHOLDER_NAMES = frozenset({"", "device", "android"})

    def _watch_connection(self, tab) -> None:
        """Offer *tab*'s device to :meth:`_auto_save_target` once it connects
        (``DeviceTab.connected`` fires once, after the tab is named)."""
        tab.connected.connect(lambda: self._auto_save_target(tab))

    def _connected_target(self, tab):
        """The saved-target entry for a connected *tab*: USB by serial, network
        by host:port, remote by adb server and serial. None when there is
        nothing specific to save (a USB device without a serial)."""
        session = getattr(tab, "session", None)
        if not isinstance(session, dict):
            return None
        kind = str(session.get("type") or "usb").lower()
        handler = getattr(tab, "handler", None)
        serial = str(getattr(handler, "serial", "") or session.get("serial") or "").strip()
        vague = set()
        try:
            if kind == "remote":
                adb_host = str(session.get("adb_host") or "").strip()
                adb_port = int(session.get("adb_port") or 5037)
                server = format_host_port(adb_host, adb_port)
                target = {"type": "remote", "adb_host": adb_host, "adb_port": adb_port,
                          "serial": serial}
                address = serial or server
                # A remote tab opened without a name is labelled with its server.
                vague = {adb_host.lower(), server.lower()}
            else:
                if kind == "network":
                    host, port = session.get("host"), session.get("port") or 5555
                else:
                    host, port = _network_target(serial)  # an "only device" on Wi-Fi
                if host:
                    bare = str(host).strip().strip("[]")
                    target = {"type": "network", "host": bare, "port": int(port)}
                    address = format_host_port(bare, int(port))
                    # An unnamed Connect -> Network tab is labelled with the bare
                    # host; the saved name keeps the port.
                    vague = {bare.lower(), f"[{bare.lower()}]"}
                elif serial:
                    target = {"type": "usb", "serial": serial}
                    address = serial
                else:
                    return None
        except (TypeError, ValueError):
            return None
        label = getattr(tab, "title_label", None)
        try:
            shown = str(label.text()).strip() if label is not None else ""
        except RuntimeError:  # the label is already deleted
            shown = ""
        if shown.lower() in self._PLACEHOLDER_NAMES or shown.lower() in vague:
            shown = ""
        target["name"] = shown or address
        return target

    def _auto_save_target(self, tab) -> None:
        """Add a freshly connected device to Saved targets unless it is there.

        Targets match by device identity, never by name, and the target the
        tab was opened from counts as saved, so opening a saved target or
        reconnecting adds nothing. The name comes from the device ("vivo
        V2318") or its serial / host:port, numbered when another device has
        it. Controlled by the ``auto_save_targets`` setting. A failed save is
        a warning in the log, never an error popup.
        """
        from .fileutil import _alive

        if getattr(self, "_closing", False) or not _alive(tab):
            return
        if getattr(tab, "_session_closed", False) or getattr(tab, "handler", None) is None:
            return
        if not settings_mod.get("auto_save_targets"):
            return
        target = self._connected_target(tab)
        if target is None:
            return
        try:
            outcome, saved = self.store.remember(
                target, also=(session_identity(getattr(tab, "session", None)),)
            )
        except Exception as exc:
            _log.warning("could not save target %r: %s", target.get("name"), exc)
            self._log(f"[WARNING] Could not add '{target.get('name')}' to Saved targets: {exc}")
            return
        if outcome == "known":
            return
        self.refresh_sessions()
        if outcome == "updated":
            self._log(f"[OK] Saved target '{saved['name']}' now uses port {saved['port']}")
        else:
            self._log(f"[OK] Saved target '{saved['name']}'")

    # ---- parts of the window a host program may leave out ----
    def ui_parts(self) -> dict:
        """Which parts of the window show (see :meth:`set_ui_parts`)."""
        dock = getattr(self, "_sidebar_dock", None)
        log = getattr(self, "_log_dock", None)
        parts = {
            "menubar": not self.menuBar().isHidden(),
            "ribbon": not self._ribbon.isHidden(),
            "sidebar": dock is not None and not dock.isHidden(),
            "statusbar": not self.statusBar().isHidden(),
            "log": log is not None and not log.isHidden(),
        }
        # the 7.0.0 names of the same parts
        for alias, part in embedding.PART_ALIASES.items():
            parts[alias] = parts[part]
        return parts

    def set_ui_parts(self, **shown) -> dict:
        """Show or hide parts of the window: ``menubar``, ``ribbon`` (the
        toolbar; also ``toolbar``), ``sidebar`` (the session tree; also
        ``tree``), ``statusbar`` and ``log``.  A program that holds
        TurboADB in its own window may want the device pages alone
        (``--hide``, or the control API).  Returns :meth:`ui_parts`."""
        unknown = [part for part in shown if part not in embedding.HIDE_PARTS]
        if unknown:
            raise ValueError(f"no part called {', '.join(unknown)}: the parts are "
                             + ", ".join(embedding.HIDE_PARTS))
        if getattr(self, "_work_area_saved", None) is not None:
            self.toggle_work_area(False)  # the parts asked for, not the work area's
        shown = {embedding.PART_ALIASES.get(part, part): visible for part, visible in shown.items()}
        for part, visible in shown.items():
            visible = bool(visible)
            if part == "menubar":
                self.menuBar().setVisible(visible)
            elif part == "ribbon":
                self._ribbon.setVisible(visible)
            elif part == "sidebar":
                self._toggle_devices(visible)
            elif part == "statusbar":
                self.statusBar().setVisible(visible)
            elif part == "log" and getattr(self, "_log_dock", None) is not None:
                self._log_dock.setVisible(visible)
        self._sync_top_row()
        return self.ui_parts()

    def set_webcam_pages(self, shown: bool) -> None:
        """Show or hide the Webcam page in every device tab, now and from now
        on (View → Webcam page in device tabs, or the control API)."""
        shown = bool(shown)
        try:
            settings_mod.update({"show_webcam_page": shown})
        except (OSError, ValueError) as exc:
            self._log(f"[WARNING] could not save the Webcam page choice: {exc}")
        action = getattr(self, "act_webcam_pages", None)
        if action is not None and action.isChecked() != shown:
            action.blockSignals(True)
            action.setChecked(shown)
            action.blockSignals(False)
        for tab in self._device_tabs():
            tab.set_webcam_page(shown)
        self._log("[INFO] Webcam page in device tabs: " + ("shown" if shown else "hidden"))

    def open_webcam_tab(self):
        """Open the host Webcam as a standalone tab — available right away, with no
        device connected. Focuses the existing one if it's already open."""
        from .camera_widget import CameraPanel
        existing = getattr(self, "_webcam_tab", None)
        if existing is not None and self.tabs.indexOf(existing) >= 0:
            self.tabs.setCurrentWidget(existing)
            return
        cam = CameraPanel()
        cam.log.connect(self._log)
        self._webcam_tab = cam
        idx = self.tabs.addTab(cam, "Webcam")
        self.tabs.setTabIcon(idx, icons.icon("video", "red"))
        self.tabs.setCurrentIndex(idx)
        self._update_center()
        self._log("[OK] Opened the host Webcam (no device needed).")

    def _set_tab_title(self, widget, title):
        idx = self.tabs.indexOf(widget)
        if idx >= 0:
            # the icon (kind and state) + plain text, so the label never truncates
            self.tabs.setTabText(idx, title)
            self._refresh_tab_icon(widget)
        self._update_status()

    def _refresh_tab_icon(self, widget) -> None:
        """The tab's icon: its device's kind with a dot for its state, and its
        stripe in that kind's colour."""
        idx = self.tabs.indexOf(widget)
        if idx < 0:
            return
        if getattr(widget, "_terminal_only", False):
            kind = "terminal"
        else:
            kind = getattr(widget, "_tab_kind", None) or "phone"
        kind = kind if kind in icons.DEVICE_KINDS else "phone"
        self.tabs.setTabIcon(idx, icons.device_icon(kind, getattr(widget, "_tab_state", None) or "warn"))
        tone = getattr(self.tabs, "set_tab_tone", None)
        if tone is not None:
            tone(widget, icons.DEVICE_KINDS[kind][1])

    def _on_tab_kind(self, widget, kind: str) -> None:
        """A device tab learnt what its device is (head unit, tablet…): its
        icon follows, and the tree remembers it for the next time."""
        if kind not in icons.DEVICE_KINDS or getattr(widget, "_terminal_only", False):
            return
        widget._tab_kind = kind
        self._refresh_tab_icon(widget)
        session = getattr(widget, "session", None) or {}
        keys = {_kind_key(session)}
        serial = getattr(getattr(widget, "handler", None), "serial", None)
        if serial:
            keys.add(str(serial))
        if any([_remember_kind(key, kind) for key in keys if key]):
            self.refresh_sessions()
            self.refresh_recent()
            self._last_device_sigs = None  # the Connected rows' icons too
            if self._live_devices:
                self._on_devices(list(self._live_devices))

    def _on_tab_state(self, widget, state: str) -> None:
        widget._tab_state = state if state in icons.STATE_TONES else "warn"
        self._refresh_tab_icon(widget)

    def _update_status(self):
        """Reflect the real connection state in the status bar (instead of always
        showing the idle 'ready' message)."""
        try:
            online = [t for t in self._device_tabs()
                      if getattr(t, "handler", None) is not None]
        except Exception:
            online = []
        bar = self.statusBar()
        if not online:
            attached = len(getattr(self, "_live_devices", None) or [])
            if attached:
                # Devices are plugged in but none is open yet; "no device
                # connected" contradicted the sidebar's Connected list.
                many = "s" if attached != 1 else ""
                bar.set_summary("double-click one in the sidebar to open it", "info",
                                "smartphone", label=f"{attached} device{many} attached")
            else:
                bar.set_summary("click Connect to add one", "idle", "plug",
                                label="No device connected")
            return
        name = ""
        cur = self.tabs.currentWidget()
        if isinstance(cur, DeviceTab) and getattr(cur, "handler", None):
            i = self.tabs.indexOf(cur)
            name = self.tabs.tabText(i).replace("📱", "").strip()
        msg = name or f"{len(online)} devices"
        if name and len(online) > 1:
            msg += f"  ·  {len(online)} devices open"
        bar.set_summary(msg, "ok", "smartphone", label="Connected")

    # ---- ribbon helpers acting on the open device(s) ----
    def _device_tabs(self):
        """All currently open device tabs."""
        return [self.tabs.widget(i) for i in range(self.tabs.count())
                if isinstance(self.tabs.widget(i), DeviceTab)]

    def _current_tab(self):
        w = self.tabs.currentWidget()
        return w if isinstance(w, DeviceTab) else None

    def _subtab(self, name):
        tab = self._current_tab()
        if tab is None:
            QMessageBox.information(self, "TurboADB", "Select an open device tab first.")
            return
        tab.show_subtab(name)

    def _mirror_current(self):
        t = self._current_tab()
        if t:
            t.mirror()
        else:
            QMessageBox.information(self, "Scrcpy", "Open a device first.")

    def _shot_current(self):
        t = self._current_tab()
        if t:
            t.screenshot()
        else:
            QMessageBox.information(self, "Screenshot", "Open a device first.")

    # ---- one unified Connect dialog (USB / Network / Remote PC) ----
    def open_connect(self, *_):
        from .connect_dialog import ConnectDialog
        # It lists this PC's devices at once and follows them while it is
        # open: a phone that reboots meanwhile comes back by itself.
        dlg = ConnectDialog(self, devices=self._live_devices, device_feed=self.devices_changed)
        try:
            s = dlg.session() if dlg.exec_() == dlg.Accepted else None
        finally:
            dlg.deleteLater()
        if not s:
            return
        name = s.get("name")
        if name:                              # a name was given -> also save it
            name = s["name"] = self._name_to_save_as(s)
            try:
                self.store.save(s)
            except (OSError, ValueError) as exc:
                # Connecting is what was asked for: it goes ahead unsaved.
                self._targets_error(f"save the target '{name}'", exc)
            else:
                self.refresh_sessions()
        label = name or s.get("serial") or s.get("host") or s.get("adb_host") or "device"
        self._open_session(s, label)

    def _name_to_save_as(self, s) -> str:
        """The name the Connect dialog's target *s* is saved under: its own,
        unless a saved target of another device has it.  Saving replaces a
        target by name, so that one is replaced only when the user says so
        (the saved-target dialog asks the same); otherwise it stays and *s*
        gets a numbered name."""
        name = s["name"]
        try:
            saved = SessionStore()  # the file as it is now, not this window's list
        except Exception:  # an unreadable store must not keep a device from connecting
            saved = self.store
        taken = saved.get(name)
        if taken is None or (self._resolve_identity(session_identity(taken))
                             == self._resolve_identity(session_identity(s))):
            return name
        numbered = saved.unique_name(name)
        answer = QMessageBox.question(
            self, "Saved targets",
            f"A saved target named '{name}' is another device ({_target_address(taken)}).\n\n"
            f"Replace it? No keeps it and saves this one as '{numbered}'.",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        return name if answer == QMessageBox.Yes else numbered

    def discover_wireless(self):
        """Find Android 11+ Wireless-debugging devices on the LAN (adb mdns) and
        offer to connect to a 'connect'-ready one."""
        if thread_running(getattr(self, "_disc", None)):
            return
        if self._server_task_running():
            # `adb mdns services` starts a server when none answers: in the gap
            # of a restart, a share or a tools update, one TurboADB never
            # recorded (it outlived the app), running the adb being replaced.
            self._log("[WARNING] The adb server is busy (a restart, a share, a tools "
                      "download or an update) — discover again once it has finished.")
            return
        self._log("Scanning the LAN for Wireless-debugging devices (adb mdns)…")
        self._disc = _discover_worker(gui_adb_path())
        self._disc.done.connect(self._on_discovered)
        self._disc.start()

    def _on_discovered(self, found):
        connectable = [d for d in found if d.get("service") == "connect"]
        pairing = [d for d in found if d.get("service") == "pairing"]
        for d in found:
            self.log_panel.append(f"[OK] found {d['service']}: {d['address']} "
                                  f"({d['name']})")
        if not found:
            self._log("[INFO] no Wireless-debugging devices found. "
                      "On the device: Settings → Developer options → "
                      "Wireless debugging (same Wi-Fi as this PC).")
            QMessageBox.information(
                self, "Discover Wi-Fi devices",
                "No Android 11+ Wireless-debugging devices were found on the "
                "LAN.\n\nOn the device, turn on Settings → Developer options → "
                "Wireless debugging, and make sure it's on the same network as "
                "this PC. New devices usually need Pair (with a code) once first.")
            return
        if pairing and not connectable:
            self._log("[INFO] found only PAIRING entries — use "
                      "Pair device to enter the code shown on-screen.")
        saved = True
        for d in connectable:
            # Named after the device's service ("adb-<serial>-<id>"), which
            # stays when Wireless debugging restarts on another port: remember()
            # then moves the saved target to the new port.  Saved as "IP:PORT",
            # each restart added one more target.
            s = {"name": d.get("name") or d["address"], "type": "network",
                 "host": d["host"], "port": d["port"]}
            try:
                outcome, target = self.store.remember(s)
            except (OSError, ValueError) as exc:
                saved = False
                self._log(f"[WARNING] Could not add {d['address']} to Saved targets: {exc}")
                continue
            if outcome == "updated":
                self.log_panel.append(
                    f"[OK] Saved target '{target['name']}' now uses port {target['port']}")
        if connectable:
            self.refresh_sessions()
            self._log(f"[OK] Found {len(connectable)} Wireless-debugging device(s)"
                      + ("; saved to Saved targets" if saved else ""))
            first = connectable[0]
            if QMessageBox.question(
                    self, "Discover Wi-Fi devices",
                    f"Found {len(connectable)} connectable device(s). Connect to "
                    f"{first['address']} now?"
                    + ("\n\n(All were saved to the sidebar.)" if saved else "")
                    ) == QMessageBox.Yes:
                self._open_session({"name": first["address"], "type": "network",
                                    "host": first["host"], "port": first["port"]},
                                   first["address"])

    def broadcast_command(self):
        """Run a single adb shell command on EVERY connected device at once."""
        online = [d for d in self._live_devices if d.is_online]
        if not online:
            QMessageBox.information(self, "Run on all devices",
                                    "No connected devices. Plug in / connect "
                                    "some first.")
            return
        cmd, ok = QInputDialog.getText(
            self, "Run on all devices",
            f"adb shell command to run on all {len(online)} connected device(s) at once.\n"
            f"Each device's command stops after {_BroadcastThread.TIMEOUT_S:g} s, so commands "
            "that keep running (logcat, ping, top) are not supported:",
            text="getprop ro.build.version.release")
        if not ok or not cmd.strip():
            return
        if getattr(self, "_bcast", None) and self._bcast.isRunning():
            self._log("[WARNING] a broadcast is already running.")
            return
        self._log(f"Running on {len(online)} device(s):  {cmd}")
        self._bcast = _BroadcastThread(
            [d.serial for d in online], cmd.strip(), gui_adb_path()
        )
        self._bcast_failed = 0
        self._bcast.line.connect(self._on_broadcast_line)
        self._bcast.done.connect(lambda total=len(online): self._on_broadcast_done(total))
        self._bcast.start()

    def _on_broadcast_line(self, line: str) -> None:
        """One device's result: a success is detail for the log, a failure is
        surfaced like any other (the error toast counts a burst in place)."""
        if line.startswith("[OK]"):
            self.log_panel.append(line)
            return
        self._bcast_failed = getattr(self, "_bcast_failed", 0) + 1
        self._log(line)

    def _on_broadcast_done(self, total: int) -> None:
        failed = getattr(self, "_bcast_failed", 0)
        if failed:
            self._log(f"[WARNING] Broadcast finished: {failed} of {total} device(s) "
                      "reported a failure — see the log")
        else:
            self._log(f"[OK] Broadcast finished on {total} device(s)")

    def pair_device(self):
        addr, ok = QInputDialog.getText(
            self, "Pair device (Android 11+)",
            "Pairing address shown on the device (host:pairing_port):")
        if not ok or not addr.strip():
            return
        code, ok = QInputDialog.getText(self, "Pair device (Android 11+)",
                                        "6-digit pairing code shown on the device:")
        if not ok or not code.strip():
            return
        host, port = parse_host_port(addr, None)
        if not host or port is None:
            self._log("[ERROR] pairing address must be host:port "
                      "(an IPv6 address in brackets: [fe80::1]:37000)")
            return
        from ..core import ADBHandler
        from ..config import ADBConfig

        if thread_running(getattr(self, "_pair", None)):
            self._log("[INFO] Pairing is already in progress.")
            return
        adb_path = gui_adb_path()
        pair_code = code.strip()

        def work():
            # `adb pair` can block for its full 30 s timeout on a wrong address.
            return ADBHandler(ADBConfig(adb_path=adb_path)).pair(
                host, int(port), pair_code, safe=True
            )

        self._log(f"[INFO] Pairing with {host}:{port}…")
        self._pair = FunctionThread(work)
        self._pair.done.connect(self._on_paired)
        self._pair.fail.connect(lambda msg: self._log(f"[ERROR] pair: {msg}"))
        self._pair.start()

    def _on_paired(self, res):
        if isinstance(res, OperationResult) and not res.success:
            self._log(f"[ERROR] pair: {res.error}")
        else:
            val = res.value if isinstance(res, OperationResult) else res
            self._log(f"[OK] {val}")
        self._poll_devices()

    def share_devices(self):
        """Turn THIS machine into the remote adb host (what `turboadb serve`
        does): start a shared adb server + open the firewall so other PCs can
        drive the devices plugged in here — handy for RDP / lab setups."""
        from ..tools import local_adb_port

        if thread_running(getattr(self, "_share", None)):
            self._log("[WARNING] Share is already starting…")
            return
        if self._server_task_running():
            self._log("[WARNING] The adb server is busy (a restart, a share or a tools "
                      "download) — share again once it has finished.")
            return
        # The firewall rules and the login auto-start (a launcher in the
        # Startup folder) are Windows things. Elsewhere "run at login" could
        # only fail, after the server had already started, and the share was
        # then reported as failed while it was running.
        windows = os.name == "nt"
        port = local_adb_port()
        box = QMessageBox(self)
        box.setWindowTitle("Share devices over the network")
        box.setIcon(QMessageBox.Question)
        text = ("Start a shared adb server so OTHER machines can use the devices "
                "plugged into THIS PC (TurboADB → Remote, or `adb -H <this-pc>`)?")
        if windows:
            text += (
                f"\n\nIt also opens TCP {port} + {TUNNEL_PORT_FIREWALL_RANGE} in the Windows "
                "firewall, for Domain and Private networks only. Run it automatically "
                "at every login too?\n\n"
                "Tip: opening the firewall needs Administrator — if it can't, run "
                "TurboADB as Administrator once.")
        text += ("\n\nThe adb server has no password: anyone who can reach this PC on "
                 f"port {port} can control its devices. Share only on networks you trust.")
        box.setText(text)
        b_start_login = (box.addButton("Start + run at login", QMessageBox.AcceptRole)
                         if windows else None)
        b_once = box.addButton("Start once", QMessageBox.YesRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.exec_()
        clicked = box.clickedButton()
        if clicked is None or clicked not in (b_start_login, b_once):
            return
        self._log("Starting shared adb server (network device sharing)…")
        thread = _ShareThread(
            install_startup=(clicked is b_start_login),
            adb_path=gui_adb_path(),
        )
        thread.msg.connect(self._log)
        self.run_share_task(thread)

    def stop_sharing(self):
        """Stop sharing this PC's devices and remove BOTH auto-start vectors (the
        login launcher and the SYSTEM startup task), so nothing runs on its own at
        boot/login anymore. Addresses 'turboadb keeps auto-starting locally'."""
        if thread_running(getattr(self, "_unshare", None)):
            self._log("[WARNING] Stop-sharing is already running…")
            return
        if self._server_task_running():
            self._log("[WARNING] The adb server is busy (a restart, a share or a tools "
                      "download) — stop sharing once it has finished.")
            return
        if QMessageBox.question(
                self, "Stop sharing & remove auto-start",
                "Stop sharing this PC's devices and remove the auto-start "
                "(login launcher + SYSTEM startup task)?\n\n"
                "The adb server returns to local-only. Removing the SYSTEM task "
                "may need Administrator.",
                QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        self._log("Stopping device sharing and removing auto-start…")
        thread = _StopShareThread(adb_path=gui_adb_path())
        thread.msg.connect(self._log)
        self.run_share_task(thread, stop=True)

    def server_busy(self) -> bool:
        """True while a restart, a share or its undoing, a tools download or a
        self-update has the adb server: nothing else may stop or start it."""
        return self._server_task_running()

    def run_share_task(self, thread, port=None, *, stop=False, log=False) -> None:
        """Start *thread*, which stops this PC's adb server and starts it again
        to share its devices (with *stop*: to stop sharing them), the way
        Restart ADB server runs.

        It is the window's server task meanwhile: the device list asks the
        socket only (``adb devices`` would start a localhost-only server in the
        gap between the stop and the start), no other server task starts, and
        the fallback poll pauses.  The device tabs on the server on *port*
        (None: this PC's default one) pause their shells and logcats and
        reconnect once *thread* has finished (``thread.server_up`` says
        whether that server answers then), instead of retrying against a
        server that is gone; tabs on another server are left alone.  The
        Connect dialog's share runs through here too, with *log*: what it
        reports (its ``msg`` signal) is logged here, where it still arrives
        once that dialog has closed."""
        from ..tools import local_adb_port

        if log:
            thread.msg.connect(self._log)
        attr = "_unshare" if stop else "_share"
        tabs = []
        for tab in _tabs_on_this_pc(self._device_tabs(), {local_adb_port(port)}):
            try:
                tab.prepare_for_adb_restart()
                tabs.append(tab)
            except Exception:
                pass
        self._timer.stop()
        setattr(self, attr, thread)

        def finished():
            if getattr(self, attr, None) is thread:
                setattr(self, attr, None)
            open_now = self._device_tabs()
            for tab in tabs:
                if tab not in open_now:
                    continue  # closed meanwhile
                try:
                    tab.finish_adb_restart(bool(getattr(thread, "server_up", False)))
                except Exception:
                    pass
            self._start_poll_timer()
            self._poll_devices()

        thread.finished.connect(finished)
        thread.start()

    def deploy_serve_remote(self):
        """Install/start `turboadb serve` on remote Windows hosts FROM here, over
        WinRM — so you don't have to RDP into each one to enable device sharing."""
        if getattr(self, "_deploy", None) and self._deploy.isRunning():
            self._log("[WARNING] A remote deploy is already running.")
            return
        from .deploy_dialog import DeployDialog
        dlg = DeployDialog(self)
        try:
            vals = dlg.values() if dlg.exec_() == dlg.Accepted else None
        finally:
            dlg.deleteLater()
        if vals is None:
            return
        # No re-validation here: DeployDialog refuses to accept until its own
        # check passes, so hosts/user/password are always present by now.
        try:
            for h in reversed(vals["hosts"]):
                settings_mod.add_recent("recent_remote_hosts", h)
        except (OSError, ValueError) as exc:
            # Only the list of recent hosts is lost; the deploy goes ahead.
            self._log(f"[WARNING] Could not remember the deploy hosts: {exc}")
        n = len(vals["hosts"])
        self._log(f"Deploying ‘serve’ to {n} host(s) over WinRM…")
        # a MODAL progress popup while the deploy runs — it takes a while
        # (pip update + server start per host) and used to happen invisibly in
        # the background, which made it look like the click did nothing
        self._dep_dlg = QProgressDialog(
            f"Deploying ‘serve’ to {n} host(s) over WinRM…\n"
            f"(updating turboadb + starting the shared adb server on each — "
            f"this can take a couple of minutes)", None, 0, 0, self)
        self._dep_dlg.setWindowTitle("TurboADB — remote deploy")
        self._dep_dlg.setWindowModality(Qt.WindowModal)
        self._dep_dlg.setMinimumDuration(0)
        self._dep_dlg.setMinimumWidth(460)
        self._dep_dlg.setAutoClose(False); self._dep_dlg.setAutoReset(False)
        self._dep_dlg.show()
        self._dep_results = []
        self._dep_hosts = n
        self._dep_host_names = list(vals["hosts"])
        self._dep_skipped = 0
        self._deploy = _DeployThread(vals["hosts"], vals["user"],
                                     vals["password"], vals["port"],
                                     vals["update"], vals.get("use_ssl", False))
        self._deploy.status.connect(self._on_deploy_status)
        self._deploy.finished.connect(self._on_deploy_finished)
        self._deploy.start()

    def _on_deploy_status(self, msg):
        # Per-host progress is narration inside the modal popup, but a host that
        # failed or was skipped has to reach the status bar and a toast like
        # any other problem.
        skipped = re.match(r"^\[WARNING\]\s*Skipped (\d+) host", msg)
        if skipped:
            self._dep_skipped = getattr(self, "_dep_skipped", 0) + int(skipped.group(1))
        if msg.startswith(("[ERROR]", "[WARNING]")):
            self._log(msg)
        else:
            self.log_panel.append(msg)
        if msg.startswith(("[OK]", "[ERROR]")) or skipped:
            self._dep_results.append(msg)
        try:                                     # live line in the popup
            self._dep_dlg.setLabelText(classify_log_line(msg)[1][:200])
        except Exception:
            pass

    def _on_deploy_finished(self):
        _discard_dialog(getattr(self, "_dep_dlg", None))
        self._dep_dlg = None
        results = [r for r in getattr(self, "_dep_results", [])
                   if r != "[OK] Remote deploy finished."]
        host_names = getattr(self, "_dep_host_names", None)
        ok = [r for r in results if r.startswith("[OK]")]
        errors = [r for r in results if r.startswith("[ERROR]")]
        bad = [r for r in errors if _about_a_host(r, host_names)]
        lines = "\n".join("• " + classify_log_line(r)[1][:160]
                          for r in results) or "(no per-host output)"
        hosts = getattr(self, "_dep_hosts", 0) or 0
        if errors and not ok and not bad:
            # The run failed before it reached any host (pywinrm could not be
            # installed, say): nothing was deployed, and no host was skipped.
            self._log("[WARNING] Remote deploy finished: nothing was deployed")
            QMessageBox.warning(
                self, "Remote deploy failed",
                f"Nothing was deployed to the {hosts} host(s):\n\n{lines}")
            self._poll_devices()
            return
        # Hosts the time budget skipped report neither OK nor ERROR: count them
        # (and any host with no result at all) instead of calling it a success.
        missing = max(getattr(self, "_dep_skipped", 0), hosts - len(ok) - len(bad))
        if bad or missing:
            problems = ", ".join(
                part for part in (f"{len(bad)} failed" if bad else "",
                                  f"{missing} skipped" if missing else "") if part
            )
            self._log(f"[WARNING] Remote deploy finished: {len(ok)} host(s) deployed, {problems}")
            QMessageBox.warning(
                self, "Remote deploy finished (with errors)",
                f"{len(ok)} host(s) OK, {problems}:\n\n{lines}")
            self._poll_devices()
            return
        self._log(f"[OK] Remote deploy finished: {len(ok)} host(s) deployed")
        QMessageBox.information(
            self, "Remote deploy finished",
            f"All {len(ok)} host(s) deployed:\n\n{lines}\n\n"
            f"Connect to them via Connect → Remote.")
        self._poll_devices()

    def _hold_tabs(self, ports, what: str) -> list:
        """Pause the shells and logcats of the device tabs on this PC's adb
        server on *ports* before *what* stops it (see
        DeviceTab.prepare_for_adb_restart); returns the tabs that paused, for
        :meth:`_release_tabs`.  Killing the daemon necessarily closes every adb
        shell on it, and the tabs' own reconnect loops then hammered the old
        serial while Windows re-enumerated USB, filling the terminal with
        misleading "device not found" errors; their plain adb commands also
        started a server of adb's own that TurboADB never recorded."""
        held = []
        for tab in _tabs_on_this_pc(self._device_tabs(), ports):
            try:
                tab.prepare_for_adb_restart()
            except Exception as exc:
                self._warn_teardown(f"pause a device shell for {what}", exc)
            else:
                held.append(tab)
        return held

    def _release_tabs(self, tabs, server_up: bool, what: str) -> None:
        """Let *tabs* (see :meth:`_hold_tabs`) reconnect now that the server
        answers again, or tell them it does not (they offer Reconnect).  A tab
        closed meanwhile is left alone."""
        open_now = self._device_tabs()
        for tab in tabs:
            if tab not in open_now:
                continue
            try:
                tab.finish_adb_restart(server_up)
            except Exception as exc:
                self._warn_teardown(f"resume a device shell after {what}", exc)

    def restart_adb_server(self):
        from ..tools import local_adb_port

        if thread_running(getattr(self, "_as", None)):
            self._log("[INFO] ADB restart is already in progress.")
            return
        if self._server_task_running():
            # A restart on top of a share, its undoing, a tools download or an
            # update ran into it: it stopped a server that task had just
            # started, or started one from the folder being replaced.
            self._log("[WARNING] The adb server is busy (a share, a tools download or an "
                      "update) — restart it once that has finished.")
            return
        self._log("Restarting ADB server… (fixes 'device not visible' from adb "
                  "version mismatches)")
        self._set_adb_indicator("restarting…")
        self._restart_held = self._hold_tabs({local_adb_port()}, "the ADB restart")
        # Keep the fallback poll out of the kill→start gap; _poll_devices also
        # falls back to a socket-only probe while this worker runs.
        self._poll_timer_was_active = self._timer.isActive()
        self._timer.stop()
        # No Qt parent: a parented thread is destroyed with the window even when
        # closeEvent parks it, which aborts Qt if the restart is still running.
        self._as = _adb_restart_worker(gui_adb_path())
        self._as.done.connect(self._on_adb_restarted)
        self._as.start()

    def _on_adb_restarted(self, message: str) -> None:
        success = message.startswith("[OK]")
        # A restart that fixed a failed startup starts the fallback poll, which
        # that failure had never started.
        if success or getattr(self, "_poll_timer_was_active", False):
            self._start_poll_timer()
        self._log(message)
        self._set_adb_indicator("ready" if success else "restart failed")
        if success:
            self._poll_devices()
            self._start_device_tracker()
        held, self._restart_held = self._restart_held, []
        self._release_tabs(held, success, "the ADB restart")

    # ---- tool download (adb / scrcpy, auto on install/upgrade) ----
    @staticmethod
    def _adb_awaits_download() -> bool:
        """Whether no adb is installed yet and the tools check of this launch
        downloads it by itself: a first launch on a PC without adb, where
        Google builds adb for it (elsewhere none is downloaded, and the
        startup check says that adb is missing)."""
        try:
            from ..tools import adb_available
            from ..toolsdl import adb_download_supported, auto_fetch_enabled

            return auto_fetch_enabled() and adb_download_supported() and not adb_available()
        except Exception:
            return False

    def _download_adb_first(self) -> None:
        """The tools check of a launch without adb (see ``__init__``).  The
        download it starts ends in the server's start; when it starts none
        after all, the startup check runs now and says what is wrong."""
        before = getattr(self, "_dl", None)
        self._check_tools()
        if getattr(self, "_dl", None) is before:
            self._begin_adb_startup()

    def _check_tools(self):
        """On startup, auto-fetch the latest adb/scrcpy when enabled (default),
        or fall back to a one-off prompt if auto-fetch is disabled."""
        try:
            from ..tools import adb_available, scrcpy_available
            from ..toolsdl import auto_fetch_enabled, _pkg_version, _write_stamp
        except Exception:
            return
        if auto_fetch_enabled():
            # Only fetch when adb or scrcpy is actually MISSING
            need = not adb_available() or not scrcpy_available()
            if need:
                self._run_tools("ensure", "Installing adb and scrcpy (only needed once)…")
            else:
                try:
                    _write_stamp(_pkg_version())  # mark current; skip re-checking
                except Exception:
                    pass
            return
        if not adb_available():
            msg = ("adb (Android platform-tools) wasn't found.\n\n"
                   "Install adb and scrcpy now?")
            if QMessageBox.question(self, "Install tools", msg) == QMessageBox.Yes:
                self._run_tools("fetch", "Installing adb and scrcpy…")

    def upgrade_tools_gui(self):
        """Ribbon ‘Upgrade’: the ONE place updates happen. First check TurboADB
        itself on GitHub; if newer, self-update (which also refreshes adb + scrcpy)
        and restart. Otherwise just check/refresh adb + scrcpy."""
        if thread_running(getattr(self, "_upd_run", None)):
            self._log("[WARNING] An update is already running.")
            return
        if any(thread_running(getattr(self, name, None))
               for name in ("_dl", "_upd_chk")):
            self._log("[WARNING] A tool task is already running.")
            return
        if self._server_task_running():
            self._log("[WARNING] The adb server is busy (a restart or a share) — check "
                      "for updates once it has finished.")
            return
        self._log("Checking for updates…")
        self._upd_chk = _upgrade_check_worker()
        self._upd_chk.done.connect(self._upgrade_after_appcheck)
        self._upd_chk.start()

    def _upgrade_after_appcheck(self, found):
        """What the Upgrade button's check found (see _upgrade_check_worker)."""
        from .. import update as _upd
        can_update, latest, blocker = found
        newer = bool(latest) and _upd.is_newer(latest)
        if newer and can_update:
            self._do_self_update(latest)        # also updates adb/scrcpy, then restarts
            return
        if newer:
            # the standalone executable or a source checkout: pip cannot
            # install it here, so say how this copy is updated instead
            self._set_version_indicator(latest, blocker)
            self._log(self._newer_release_line(latest, blocker))
            QMessageBox.information(
                self, "Update available",
                f"A newer TurboADB is available:\n\n    {self._version}  →  {latest}\n\n"
                f"pip cannot update this copy: {blocker}.\n\n"
                "adb and scrcpy are checked next.")
        elif can_update:
            self._log(
                f"[OK] TurboADB {self._version} is the latest — now checking "
                f"adb/scrcpy…")
        # adb and scrcpy: the adb & scrcpy window checks them now and updates
        # what is outdated, with its progress and any error under each tool
        self.open_tools_window(update=True)

    def open_tools_window(self, update: bool = False, owner=None):
        """The "adb & scrcpy" window (gui/tools_window.py): one per window,
        brought to the front when open.  *update*: check now and update what
        is outdated (Check for updates).

        *owner*: the dialog it is opened from (Settings, which runs modally).
        The window becomes that dialog's child: in front of it, and usable
        while it is open (a window of the main window is blocked by a modal
        dialog until that closes).  When the dialog closes, the window comes
        back to the main window, still open."""
        from .tools_window import ToolsWindow

        owner = self if owner is None else owner
        win = getattr(self, "_tools_window", None)
        try:
            if win is not None:
                win.isVisible()  # still there?
        except RuntimeError:
            win = None
        if win is None:
            win = ToolsWindow(owner, log=self._log)
            self._tools_window = win
        elif win.parentWidget() is not owner:
            _move_window(win, owner)
        if owner is not self and not owner.property("_returnsToolsWindow"):
            finished = getattr(owner, "finished", None)
            if finished is not None:
                owner.setProperty("_returnsToolsWindow", True)
                finished.connect(lambda _result, w=win: self._take_back_tools_window(w))
        win.show()
        win.raise_()
        win.activateWindow()
        if update:
            win.refresh(check=True, then_update=True)
        return win

    def _take_back_tools_window(self, win) -> None:
        """The dialog that held the adb & scrcpy window closed: the window
        goes back to this main window (as it was: open, or closed)."""
        try:
            if self.__dict__.get("_tools_window") is win and win.parentWidget() is not self:
                _move_window(win, self)
        except RuntimeError:  # (gone with that dialog)
            pass

    def _newer_release_line(self, latest, blocker="") -> str:
        """The log line about a newer TurboADB, with how to get it: the
        Upgrade button, or, for a copy pip cannot update, *blocker*."""
        line = f"[INFO] TurboADB {latest} is available (you have {self._version})"
        if blocker:
            return f"{line}, but pip cannot update this copy: {blocker}."
        return f"{line} — click the 🔄 Upgrade button to update."

    def _tools_dialog(self, text, title):
        dialog = QProgressDialog(text, None, 0, 100, self)
        dialog.setWindowTitle(title)
        dialog.setAutoClose(True)
        dialog.setMinimumDuration(0)
        dialog.setValue(0)
        return dialog

    def _start_tools_task(self, mode, text, title, on_done, *, force=False,
                          show_stage=False) -> bool:
        """Run one adb/scrcpy install (a first one, or a reinstall through
        winget) with a progress dialog.  It may stop the adb server (winget's
        copy is replaced in place), so the device tabs on it pause meanwhile.
        Updates are the adb & scrcpy window's (gui/tools_window.py): they
        never stop the server."""
        if thread_running(getattr(self, "_dl", None)):
            self._log("[WARNING] A tool task is already running.")
            return False
        if self._server_task_running():
            self._log("[WARNING] The adb server is busy (a restart, a share or an update) "
                      "— download the tools once it has finished.")
            return False
        self._dlg = self._tools_dialog(text, title)
        # Pause the fallback device poll: its `adb devices` can restart the adb
        # server and re-lock adb.exe in the middle of the replace.
        self._timer.stop()
        thread = _ToolsDownloadThread(mode=mode, force=force)
        self._dl = thread
        thread.progress.connect(self._dlg.setValue)
        if show_stage:
            thread.stage.connect(lambda s: self._dlg.setLabelText(f"Installing {s}…"))
        thread.done.connect(on_done)
        self._run_tools_task(thread, "the tools update")
        return True

    def _tools_update_ports(self) -> set:
        """The ports of this PC's adb servers a tools update stops: the local
        one, and those this account shared (see toolsdl._kill_adb_server)."""
        from ..tools import local_adb_port

        ports = {local_adb_port()}
        try:
            from ..devices import recorded_shared_ports

            ports.update(local_adb_port(port) for port in recorded_shared_ports())
        except Exception:
            pass
        return ports

    def _run_tools_task(self, thread, what: str) -> None:
        """Start *thread*, a tools download or upgrade or a self-update, which
        stops this PC's adb server to replace adb, with the device tabs on
        that server paused meanwhile as a restart pauses them.

        Left running, their shells ended with the server, and the tabs'
        shell-lost and reconnect paths ran plain adb commands: adb started the
        server again itself, from the folder being replaced (the swap then
        failed, "a file in it is still in use"), and TurboADB never recorded
        that server, so it kept running after the app closed.  They reconnect
        once the task has finished and the server answers (see
        :meth:`_after_tools_task`)."""
        held = self._hold_tabs(self._tools_update_ports(), what)
        thread.finished.connect(
            lambda: self._after_tools_task(thread, held, what))
        thread.start()

    def _after_tools_task(self, thread, held, what: str) -> None:
        """*thread* (see :meth:`_run_tools_task`) has finished: the tabs it
        paused reconnect now when the local server answers, else once the
        start that follows the task reports (:meth:`_on_adb_ready`), never
        with plain adb commands that would start one of adb's own."""
        if not held:
            return
        if getattr(thread, "server_up", False):
            self._release_tabs(held, True, what)
            return
        self._tabs_awaiting_adb.extend(held)
        self._begin_adb_startup()  # unless one is under way already, which reports too

    def _run_tools(self, mode, label, force=False):
        if self._start_tools_task(
            mode,
            label,
            "TurboADB — tools",
            self._tools_done,
            force=force,
            show_stage=True,
        ):
            self.log_panel.append(label)

    def _tools_done(self, res):
        _discard_dialog(getattr(self, "_dlg", None))
        self._dlg = None
        self._start_poll_timer()             # resume the fallback device poll
        if res.get("note") == "already-ensured":
            self._log(
                "[INFO] tools were already checked earlier in this session — "
                "use the 🔄 Upgrade button to force a fresh check.")
        if res.get("adb"):
            self.log_panel.append(f"[OK] adb ready: {res['adb']}")
        if res.get("scrcpy"):
            self.log_panel.append(f"[OK] scrcpy ready: {res['scrcpy']}")
        errors = res.get("errors") or {}
        ready = [tool for tool in ("adb", "scrcpy") if res.get(tool)]
        if errors:
            # One outcome line: a failed download followed by a green "Tools
            # ready" read as a success.
            detail = "; ".join(f"{tool}: {err}" for tool, err in errors.items())
            self._log(f"[WARNING] {detail}" + (f" ({', '.join(ready)} ready)" if ready else ""))
        elif res.get("note") == "up-to-date":
            self._log("[OK] adb / scrcpy already up to date")
        elif ready and res.get("note") != "already-ensured":
            # A finished download used to close its progress dialog silently.
            self._log(f"[OK] Tools ready: {', '.join(ready)}")
        if not res.get("adb") and errors:
            QMessageBox.warning(self, "Download failed",
                                "Could not download the tools. Check your network, "
                                "or install them manually (see Help).")
        self._begin_adb_startup()

    # The automatic adb / scrcpy update: first looked at once the window has
    # settled, then every hour (it runs when a day has passed since the last).
    _TOOLS_FIRST_LOOK_MS = 8000
    _TOOLS_LOOK_MS = 3600 * 1000

    def _auto_update_tools(self, force: bool = False):
        """Bring adb and scrcpy to their newest releases when it is due
        (``toolsdl.auto_update``), on a worker thread.  The adb server keeps
        running, so the device tabs carry on; new screens use the new scrcpy
        at once, and the server runs the new adb from its next start."""
        if getattr(self, "_closing", False):
            return
        window = self.__dict__.get("_tools_window")
        try:
            busy_window = window is not None and window.updating
        except RuntimeError:
            busy_window = False
        if busy_window or any(
                thread_running(getattr(self, name, None))
                for name in ("_tools_auto", "_dl", "_upd_run")):
            return

        def work():
            from ..toolsdl import auto_update

            return auto_update(force=force)

        self._tools_auto = FunctionThread(work)
        self._tools_auto.done.connect(self._on_auto_update_tools)
        self._tools_auto.start()

    def _on_auto_update_tools(self, res):
        from ..toolsdl import describe_update

        results = (res or {}).get("results") or {}
        for result in results.values():
            level, text = describe_update(result)
            if level:
                self._log(f"[{level}] {text}")
        if (results.get("adb") or {}).get("updated"):
            self._log("[INFO] the adb server keeps running on its adb until its next start; "
                      "every new adb command uses the new one")

    def _quiet_update_check(self):
        self._upd_quiet = _update_check_worker(cached=True)  # daily cache
        self._upd_quiet.done.connect(lambda found: self._on_quiet_update(*found))
        self._upd_quiet.start()

    def _on_quiet_update(self, latest, blocker=""):
        self._set_version_indicator(latest, blocker)
        if latest:
            self._log(self._newer_release_line(latest, blocker))

    def _ensure_shortcuts(self):
        if not settings_mod.get("make_shortcut_first_run"):
            return           # the user opted out of shortcut self-healing
        if thread_running(getattr(self, "_sc", None)):
            return
        self._sc = _shortcut_worker()
        self._sc.done.connect(self._on_shortcuts)
        self._sc.start()

    def _on_shortcuts(self, done):
        res, _reason = done  # a launch leaves blocked shortcuts alone quietly
        made = [k for k, v in (res or {}).items() if v]
        failed = [k for k, v in (res or {}).items() if not v]
        if made:
            self._log(
                f"[OK] Added TurboADB shortcut to your {', '.join(made)}.")
        if failed:
            self._log(
                f"[WARNING] Could not create the {', '.join(failed)} shortcut "
                f"(try: turboadb shortcut).")

    # ---- TurboADB self-update (pip), triggered only by the Upgrade button ----
    def _do_self_update(self, latest):
        if getattr(self, "_upd_run", None) and self._upd_run.isRunning():
            return
        if self._server_task_running():
            self._log("[WARNING] The adb server is busy (a restart, a share or a tools "
                      "download) — update once it has finished.")
            return
        msg = (f"A newer TurboADB is available:\n\n    {self._version}  →  {latest}"
               "\n\nUpdate now? TurboADB will pip-install the new version "
               "(with the latest adb & scrcpy) and restart.")
        if QMessageBox.question(self, "Update available", msg,
                                QMessageBox.Ok | QMessageBox.Cancel,
                                QMessageBox.Ok) != QMessageBox.Ok:
            return
        self._upd_dlg = QProgressDialog("Updating TurboADB…", None, 0, 0, self)
        self._upd_dlg.setWindowTitle("TurboADB — updating")
        self._upd_dlg.setMinimumDuration(0)
        self._upd_dlg.setAutoClose(False); self._upd_dlg.setAutoReset(False)
        self._upd_dlg.show()
        self._log(f"Updating TurboADB {self._version} -> {latest}…")
        # The update also replaces adb.exe: pause the fallback device poll, as a
        # tools download does, or its `adb devices` restarts the server from
        # the old folder and locks adb.exe again in the middle of the swap.
        # The device tabs on that server pause too (_run_tools_task).
        self._timer.stop()
        thread = _AppUpgradeThread(expected=latest)
        self._upd_run = thread
        thread.progress.connect(
            lambda m: (self._upd_dlg.setLabelText(m), self.log_panel.append(m)))
        thread.done.connect(self._on_self_update_done)
        self._run_tools_task(thread, "the update")

    def _on_self_update_done(self, res):
        _discard_dialog(getattr(self, "_upd_dlg", None))
        self._upd_dlg = None
        from .. import update as _upd
        if not res.get("ok"):
            err = res.get("error") or "unknown error"
            self._log(f"[ERROR] update failed: {err}")
            self._start_poll_timer()  # pip failed before the tools were touched
            QMessageBox.warning(
                self, "Update failed",
                "Could not update automatically:\n\n"
                f"{err}\n\nThe new version is at:\n    {_upd.RELEASES_PAGE}")
            return
        for tool, err in (res.get("tools_errors") or {}).items():
            self._log(f"[WARNING] {tool} refresh failed: {err}")
        bits = []
        if res.get("adb"):
            bits.append(f"adb {res['adb']}")
        if res.get("scrcpy"):
            bits.append(f"scrcpy {res['scrcpy']}")
        tools = ("  ·  " + ", ".join(bits)) if bits else ""
        self._log(
            f"[OK] Updated to TurboADB {res.get('new')}{tools}. Restarting…")
        # Inside another program's window a restart would come back as a
        # window of its own: that program starts the new version instead.
        relaunched = False if embedding.is_embedded() else _upd.relaunch_on_exit()
        manual = res.get("tools_manual") or {}
        by_hand = "".join(
            f"\n{tool} could not be updated. Update it yourself:\n    {steps}\n"
            for tool, steps in manual.items()
        )
        QMessageBox.information(
            self, "Updated",
            f"Updated to TurboADB {res.get('new')}.\n"
            + (f"Latest tools: {', '.join(bits)}.\n" if bits else "")
            + by_hand
            + ("\nTurboADB will now restart." if relaunched
               else "\nReopen TurboADB to use the new version."))
        if relaunched:
            # close() runs closeEvent, the same teardown as File > Exit: the
            # device tracker stops, every tab ends its shells, logcat and
            # screens, and their scrollback files are removed. quit() alone
            # skipped all of that. quit() then ends the event loop even when
            # another window (a dialog, a floating panel) is still open.
            self.close()
            QApplication.instance().quit()
        else:
            self._resume_after_self_update()

    def _resume_after_self_update(self) -> None:
        """Bring the device poll and the adb server back after a self-update
        that did not restart the app (the tool refresh stopped the server)."""
        self._start_poll_timer()
        self._begin_adb_startup()

    def toggle_log(self):
        show = not self._log_dock.isVisible()
        self._log_dock.setVisible(show)
        if show:                                 # bring it to front when restoring
            self._log_dock.raise_()

    def show_settings(self):
        # Screens that follow the Settings renderer switch over only when it
        # changes, so remember the one in force before the dialog opens.
        old_backend = settings_mod.get("screen_backend", "scrcpy")
        dlg = SettingsDialog(self)
        # On OK the dialog itself persists only the keys that changed (merged
        # into the current file) and deletes itself afterwards.
        if dlg.exec_() != dlg.Accepted:
            return
        changes = dlg.changed_settings()
        # The dialog already saved the theme (and the remembered theme per
        # kind); apply exactly the one chosen there, not a re-derived one.
        name = changes.get("theme") or settings_mod.get("theme")
        self._apply_theme(name, persist=False, announce=False)
        described = _describe_settings(changes)
        self._log(f"[OK] Settings saved — {described}" if described
                  else "[INFO] Settings closed — nothing changed")
        if "screen_backend" in changes:
            from .mirror_panel import MirrorPanel

            MirrorPanel.apply_default_backend(self, old_backend)
        if "scrcpy_audio" in changes:
            from .mirror_panel import MirrorPanel

            # every open screen takes it, a running one started again in place
            MirrorPanel.apply_audio_setting(self, bool(changes["scrcpy_audio"]))
        if {"scrcpy_path", "scrcpy_path_pinned"} & set(changes):
            self._log_tool_choice("scrcpy", "from the next screen start")
        if {"adb_path", "adb_path_pinned"} & set(changes):
            self._log_tool_choice("adb", "for new device tabs")
            self._offer_adb_restart_for_new_binary()

    def _log_tool_choice(self, tool: str, when: str) -> None:
        """Say which copy of *tool* runs after a Settings change, and why: the
        newest of the Settings copy and TurboADB's own, unless pinned."""
        try:
            from ..tools import SOURCE_TEXT, clear_tools_cache, locate, tool_version

            clear_tools_cache()
            where = locate(tool)
            path = where.get("path")
            if not path:
                self._log(f"[WARNING] {tool}: {where.get('error') or where.get('note') or 'none found'}")
                return
            source = SOURCE_TEXT.get(where.get("source"), where.get("source"))
            self._log(
                f"[INFO] {tool} {tool_version(tool, path) or '(release unknown)'} ({path}, "
                f"{source}{', used exactly' if where.get('pinned') else ''}) runs {when}"
            )
            if where.get("note"):
                self._log(f"[INFO] {where['note']}")
        except Exception:
            pass

    def _offer_adb_restart_for_new_binary(self):
        """A new adb path only takes over once that binary owns the daemon;
        until then two adb versions take turns on port 5037."""
        self._log_stale_adb_setting()  # a path that names no adb is not used
        answer = QMessageBox.question(
            self, "Restart ADB server",
            "The adb executable changed.\n\n"
            "Restart the ADB server now so it runs the new binary? Open device "
            "shells reconnect automatically; reopen device tabs to use the new "
            "adb for their own commands too.\n\n"
            "(Two different adb versions sharing port 5037 make devices disconnect.)",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if answer == QMessageBox.Yes:
            self.restart_adb_server()
        else:
            self._log(
                "[WARNING] adb path changed but the running ADB server still uses the "
                "previous binary — use Restart ADB server to switch.")

    def _apply_theme(self, name: str, *, persist: bool = True, announce: bool = True) -> None:
        """Apply any theme from ``theme.THEMES`` from any entry point (menu,
        toolbar, or Settings) and keep every chooser in sync. A retired theme
        name applies the default theme of its kind."""
        name = theme.resolve_name(name)
        save_error = None
        if persist:
            # One write: the theme plus the remembered dark/light choice that
            # the toggle returns to (the theme being left is recorded too).
            try:
                settings_mod.update(theme.theme_choice(name, previous=theme.current_name()))
            except (OSError, ValueError) as exc:
                save_error = exc  # the switch itself still happens
        theme.apply_to_app(QApplication.instance(), name)
        # Terminal widgets have a small inline stylesheet for monospace
        # rendering; refresh it explicitly after a switch.
        from .console import AnsiConsole
        from .mirror_panel import MirrorPanel
        for console in self.findChildren(AnsiConsole):
            console.refresh_theme()
        # The screen options popover paints its own surface and headings.
        for mirror in self.findChildren(MirrorPanel):
            mirror.refresh_theme()
        self._sync_theme_action()
        self._sync_theme_menu()
        self.refresh_sessions()
        if save_error is not None:
            self._log(f"[WARNING] Theme: {theme.theme_label(name)}, but it could not be saved "
                      f"({save_error}); TurboADB will open with the previous one.")
        elif announce:
            self._log(f"[OK] Theme: {theme.theme_label(name)}")

    def _add_theme_choices(self, menu) -> dict:
        """List every theme in *menu* as a checkable item that applies exactly
        that theme; dark and light palettes are two clearly separate groups.
        Returns ``{theme key: action}`` for :meth:`_sync_theme_menu`.

        The sun/moon sits on the group heading only: under the stylesheet a
        menu item's icon replaces its check mark, so iconed items looked the
        same checked or not and the active theme was never marked."""
        actions = {}
        for light in (False, True):
            if light:
                menu.addSeparator()
            heading = menu.addAction(
                _theme_kind_icon(light), "Light themes" if light else "Dark themes"
            )
            heading.setEnabled(False)
            for key in theme.theme_names():
                if theme.is_light(key) != light:
                    continue
                action = menu.addAction(theme.theme_label(key))
                action.setCheckable(True)
                action.triggered.connect(lambda _checked=False, name=key: self._apply_theme(name))
                actions[key] = action
        return actions

    def _build_theme_toggle(self, tb):
        """The ribbon's light/dark toggle, a split button: clicking it toggles,
        its arrow lists every theme to pick an exact one.

        Only the action's own ``triggered`` toggles. QToolButton.triggered (and
        QToolBar.actionTriggered) also fire for the dropdown's items, so neither
        may be connected to the toggle: picking Mist would then also flip to
        a dark theme."""
        self.act_theme = QAction(self)
        self.act_theme.triggered.connect(self.toggle_theme)
        menu = QMenu(self)
        self._theme_button_actions = self._add_theme_choices(menu)
        self.act_theme.setMenu(menu)
        tb.addAction(self.act_theme)
        button = tb.widgetForAction(self.act_theme)
        if button is not None:
            button.setObjectName("themeToggle")
            button.setPopupMode(QToolButton.MenuButtonPopup)
            button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self._sync_theme_action()

    def _sync_theme_action(self):
        """Point the ribbon toggle at the theme you'll switch TO — the most recent
        theme of the other kind (moon = go dark, sun = go light)."""
        if not hasattr(self, "act_theme"):
            return
        target = theme.toggle_target()
        label = theme.theme_label(target)
        self.act_theme.setIcon(_theme_kind_icon(theme.is_light(target)))
        self.act_theme.setText(label)
        self.act_theme.setToolTip(f"Switch to the {label} theme (arrow: choose any theme)")
        self._sync_theme_menu()

    def _sync_theme_menu(self):
        current = theme.current_name()
        for attr in ("_theme_menu_actions", "_theme_button_actions"):
            for key, action in getattr(self, attr, {}).items():
                action.setChecked(key == current)

    def toggle_theme(self):
        """Switch between light and dark, live: to the most recently chosen
        theme of the other kind (Slate -> Porcelain -> Slate), never to the
        current theme's table pair (Slate -> Mist)."""
        self._apply_theme(theme.toggle_target())

    def _close_tab(self, index):
        w = self.tabs.widget(index)
        label = self.tabs.tabText(index)
        try:
            w.close_session()
        except Exception as exc:
            # The tab still closes, but a failed teardown is how an orphaned
            # scrcpy survives a closed tab — say so instead of hiding it.
            self._warn_teardown(f"close {label!r} cleanly", exc)
        self.tabs.removeTab(index)
        if w is not None and w is getattr(self, "_webcam_tab", None):
            # Forget the deleted panel so View -> Open webcam can reopen it.
            self._webcam_tab = None
        if w is not None:
            # Deleted once its screens have closed: destroying a tab with a
            # scrcpy window still inside froze the window while scrcpy hung.
            from .mirror_panel import delete_when_released

            delete_when_released(w)
        self._update_center()
        self._update_status()
        if not self._device_tabs() and getattr(self, "_sidebar_auto_hidden", False):
            self._sidebar_auto_hidden = False
            if getattr(self, "_work_area_saved", None) is None:
                self._set_sidebar_visible(True)

    def _close_current_tab(self):
        i = self.tabs.currentIndex()
        if i >= 0:
            self._close_tab(i)

    def _tab_context_menu(self, pos):
        bar = self.tabs.tabBar()
        idx = bar.tabAt(pos)
        if idx < 0:
            return
        n = self.tabs.count()
        menu = QMenu(self)
        act_close = menu.addAction(icons.icon("x"), "Close tab")
        act_others = menu.addAction("Close other tabs")
        act_left = menu.addAction("Close tabs to the left")
        act_right = menu.addAction("Close tabs to the right")
        menu.addSeparator()
        act_all = menu.addAction(icons.icon("x", "danger"), "Close all tabs")
        act_others.setEnabled(n > 1)
        act_left.setEnabled(idx > 0)
        act_right.setEnabled(idx < n - 1)
        chosen = menu.exec_(bar.mapToGlobal(pos))
        if chosen is None:
            return
        # close by INDEX from the right so earlier indices stay valid
        if chosen is act_close:
            targets = [idx]
        elif chosen is act_others:
            targets = [i for i in range(n) if i != idx]
        elif chosen is act_left:
            targets = list(range(0, idx))
        elif chosen is act_right:
            targets = list(range(idx + 1, n))
        elif chosen is act_all:
            targets = list(range(n))
        else:
            return
        for i in sorted(targets, reverse=True):
            self._close_tab(i)

    # ---- device list visibility ----
    def _set_sidebar_visible(self, visible: bool) -> None:
        dock = getattr(self, "_sidebar_dock", None)
        if dock is not None:
            dock.setVisible(visible)
        handle = getattr(self, "_sidebar_handle", None)
        if handle is not None:
            handle.setVisible(not visible)

    def _toggle_devices(self, show=None) -> None:
        """Show, hide or (``None``) flip the device list; the user's own choice
        wins over the automatic hide."""
        dock = getattr(self, "_sidebar_dock", None)
        if show is None:
            # isHidden, not isVisible: the list's own state, even while the
            # window itself is minimised or not shown yet.
            show = dock is None or dock.isHidden()
        self._sidebar_auto_hidden = False
        self._set_sidebar_visible(bool(show))

    def _fold_tree_for_tab(self) -> None:
        """A device tab opened: the tree folds to the rail so the page gets
        the width, unless it is pinned open (its pin, or Settings)."""
        dock = getattr(self, "_sidebar_dock", None)
        if dock is None or dock.isHidden() or settings_mod.get("tree_pinned", False):
            return
        self._sidebar_auto_hidden = True
        self._set_sidebar_visible(False)

    def toggle_work_area(self, on=None) -> None:
        """F11 / the ⛶ button: show only the device tabs and their pages (the
        menus, toolbar, tree, rail, status bar and log go), or bring back what
        showed before."""
        saved = getattr(self, "_work_area_saved", None)
        if on is None:
            on = saved is None
        on = bool(on)
        if on and saved is None:
            self._work_area_saved = {
                "parts": self.ui_parts(),
                "rail": not self._sidebar_handle.isHidden(),
            }
            for widget in (self._sidebar_dock, self._sidebar_handle, self.statusBar()):
                widget.hide()
            if getattr(self, "_log_dock", None) is not None:
                self._log_dock.hide()
            self._sync_top_row()
        elif not on and saved is not None:
            self._work_area_saved = None
            parts = saved["parts"]
            self.menuBar().setVisible(parts["menubar"])
            self._ribbon.setVisible(parts["ribbon"])
            self.statusBar().setVisible(parts["statusbar"])
            if getattr(self, "_log_dock", None) is not None:
                self._log_dock.setVisible(parts["log"])
            self._sidebar_dock.setVisible(parts["sidebar"])
            self._sidebar_handle.setVisible(not parts["sidebar"] and saved["rail"])
            self._sync_top_row()
        button = getattr(self, "_work_button", None)
        if button is not None and button.isChecked() != on:
            button.blockSignals(True)
            button.setChecked(on)
            button.blockSignals(False)

    def _on_screen_active(self, active: bool) -> None:
        """Give a showing device screen the room; restore the list afterwards."""
        dock = getattr(self, "_sidebar_dock", None)
        if dock is None:
            return
        if active:
            if dock.isVisible():
                self._sidebar_auto_hidden = True
                self._set_sidebar_visible(False)
        elif getattr(self, "_sidebar_auto_hidden", False) and (
                settings_mod.get("tree_pinned", False) or not self._device_tabs()):
            # (unpinned, the tree stays folded while a device tab is open)
            self._sidebar_auto_hidden = False
            if getattr(self, "_work_area_saved", None) is None:
                self._set_sidebar_visible(True)

    def _open_docs(self):
        import webbrowser
        webbrowser.open("https://nvnkennedy.github.io/turboadb/")

    def closeEvent(self, event):
        # Every starter below checks this, so a worker finishing during teardown
        # can no longer restart the poll timer, the device tracker or the ADB
        # init thread on a window that is going away.
        self._closing = True
        try:
            self._timer.stop()
        except Exception:
            pass
        if getattr(self, "_tracker", None):
            try:
                self._tracker.stop()
            except Exception:
                pass
        self._release_workers()
        if not settings_mod.get("stop_adb_on_exit", True):
            self._keep_separate_screens()
        for i in range(self.tabs.count()):
            tab = self.tabs.widget(i)
            try:
                tab.close_session()
            except Exception as exc:
                # A tab that cannot close cleanly can leave an orphaned scrcpy
                # behind; the app still closes, but never silently.
                self._warn_teardown(f"close {self.tabs.tabText(i)!r}", exc)
        # A recording still being saved needs its device and the adb server:
        # the window stays, saying so, until it is on this PC.
        from .mirror_panel import finish_recordings

        finish_recordings(self)
        super().closeEvent(event)

    def _keep_separate_screens(self) -> None:
        """Settings → Startup "Close ADB and scrcpy when TurboADB closes" is
        off: leave every separate scrcpy window open.  Closing the tabs used to
        close them anyway.  A screen shown inside a tab goes with the tab."""
        from .mirror_panel import MirrorPanel

        kept = 0
        for panel in self.findChildren(MirrorPanel):
            try:
                kept += bool(panel.keep_window_open())
            except Exception as exc:
                self._warn_teardown("leave a screen window open", exc)
        if kept:
            _log.info("left %d separate screen window(s) open (Settings → Startup)", kept)

    def _release_workers(self) -> None:
        """Detach every worker's result signals, then park it.

        A parked thread outlives the window, so its completion slot would
        otherwise still run during teardown — restarting the device poll,
        popping message boxes over a closed window, or spawning a tracker
        nobody stops.  Parking afterwards re-arms finished->deleteLater (Qt
        aborts if a QThread object is destroyed while its thread is alive).
        """
        for attr in _WORKER_ATTRS:
            worker = getattr(self, attr, None)
            disconnect_signals(worker, _WORKER_SIGNALS)
            park_thread(worker)
        # A broadcast's adb commands end with the window: each may run for a
        # minute, and Python waits for them all before the process exits.
        broadcast = getattr(self, "_bcast", None)
        if broadcast is not None:
            broadcast.stop()

    def _warn_teardown(self, what: str, exc: BaseException) -> None:
        """Record a non-fatal teardown failure instead of swallowing it."""
        _log.warning("could not %s: %s: %s", what, type(exc).__name__, exc)
        text = f"[WARNING] could not {what}: {exc}"
        try:
            # While the window itself is closing there is nothing left to toast
            # over, so the line goes straight to the log.
            if getattr(self, "_closing", False):
                self.log_panel.append(text)
            else:
                self._log(text)
        except Exception:  # the panel may already be gone during teardown
            pass


class _SlimToolBar(QToolBar):
    """A toolbar without the frame a style keeps around its buttons (4-6 px
    above and below): in the top row the buttons are the row's height."""

    def _slim(self) -> None:
        layout = self.layout()
        if layout is not None and layout.contentsMargins().top() != 1:
            layout.setContentsMargins(2, 1, 2, 1)

    def changeEvent(self, event):  # noqa: N802 (Qt's name)
        super().changeEvent(event)
        if event.type() == event.StyleChange:
            self._slim()

    def showEvent(self, event):  # noqa: N802 (Qt's name)
        self._slim()
        super().showEvent(event)


class _EdgeHandle(QWidget):
    """The rail: the slim left-edge bar shown while the tree is folded, with a
    › at its top that brings the tree back (a click anywhere on the bar does
    too), and under it each connected device's icon with its state; a click
    on one opens that device's tab (or brings it up)."""

    clicked = pyqtSignal()
    device_clicked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebarHandle")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setFixedWidth(26)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip("Show the tree (Ctrl+B)")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 8, 0, 8)
        column.setSpacing(6)
        arrow = QToolButton()
        arrow.setObjectName("sidebarHandleArrow")
        arrow.setIcon(icons.icon("chevron-right", "accent", width=2.6))
        arrow.setIconSize(QSize(16, 16))
        arrow.setFixedSize(22, 34)
        arrow.setToolTip(self.toolTip())
        arrow.clicked.connect(self.clicked)
        column.addWidget(arrow, 0, Qt.AlignHCenter | Qt.AlignTop)
        self._devices_column = QVBoxLayout()
        self._devices_column.setSpacing(4)
        column.addLayout(self._devices_column)
        column.addStretch(1)
        self.arrow = arrow
        self._device_buttons = []

    def set_devices(self, devices) -> None:
        """*devices*: ``(serial, name, kind, state)`` of each connected device."""
        for button in self._device_buttons:
            button.deleteLater()
        self._device_buttons = []
        for serial, name, kind, state in list(devices)[:12]:
            button = QToolButton()
            button.setObjectName("railDevice")
            button.setIcon(icons.device_icon(kind, state))
            button.setIconSize(QSize(16, 16))
            button.setFixedSize(22, 22)
            button.setToolTip(f"{name}\n{serial}\nClick to open it")
            button.clicked.connect(lambda _=False, s=serial: self.device_clicked.emit(s))
            self._devices_column.addWidget(button, 0, Qt.AlignHCenter)
            self._device_buttons.append(button)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class _BranchHeader(QWidget):
    """The header of a branch of the session tree: ▾ icon TITLE … count.
    A click opens or closes the branch (``toggled(open)``)."""

    toggled = pyqtSignal(bool)

    def __init__(self, title: str, glyph: str, tone: str, badge=None, parent=None):
        super().__init__(parent)
        self.setObjectName("treeBranchHeader")
        self.setCursor(Qt.PointingHandCursor)
        self._open = True
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 4, 2, 2)
        row.setSpacing(5)
        self._twisty = QToolButton()
        self._twisty.setObjectName("treeBranch")
        self._twisty.setIconSize(QSize(12, 12))
        self._twisty.clicked.connect(lambda: self.set_open(not self._open))
        row.addWidget(self._twisty)
        mark = QToolButton()
        mark.setObjectName("iconButton")
        mark.setIcon(icons.icon(glyph, tone))
        mark.setIconSize(QSize(16, 16))
        mark.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        mark.setFocusPolicy(Qt.NoFocus)
        mark.setProperty("flush", "true")
        row.addWidget(mark)
        label = _section(title)
        label.setObjectName("treeBranchTitle")
        row.addWidget(label)
        row.addStretch(1)
        if badge is not None:
            row.addWidget(badge)
        self.setToolTip(f"{title}: click to open or close")
        self._sync()

    def is_open(self) -> bool:
        return self._open

    def set_open(self, shown: bool) -> None:
        shown = bool(shown)
        if shown == self._open:
            return
        self._open = shown
        self._sync()
        self.toggled.emit(shown)

    def _sync(self) -> None:
        self._twisty.setIcon(icons.icon("chevron-down" if self._open else "chevron-right", "dim"))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.set_open(not self._open)
        super().mousePressEvent(event)


def _section(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    # Theme styling belongs in the application stylesheet, not inline: an
    # inline colour was frozen at construction time and survived a theme switch.
    lbl.setObjectName("sidebarSection")
    return lbl
