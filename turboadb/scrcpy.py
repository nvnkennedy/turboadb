"""Launch scrcpy for live screen mirroring + control — the "visual session"
(analogous to launching RDP for an SSH host). Non-blocking: returns a handle
wrapping the scrcpy subprocess."""

from __future__ import annotations

import functools
import os
import re
import socket
import subprocess
import tempfile
import threading
import time
from typing import Optional

import logging

from .config import ScrcpyOptions, adb_server_address, parse_host_port
from .proctree import CONSOLE_LOCK
from .tools import find_scrcpy, tool_version, NO_WINDOW, DEFAULT_ADB_SERVER_PORT
from .exceptions import ScrcpyError

_log = logging.getLogger(__name__)

# A bounded port range for video tunnels to a REMOTE adb server. A single forced
# port made concurrent device tabs race for 27184; scrcpy can safely choose the
# first available port from this firewall-friendly range.
TUNNEL_PORT = 27184
TUNNEL_PORT_LAST = 27199
# scrcpy's own ``--port=FIRST:LAST`` syntax
TUNNEL_PORT_RANGE = f"{TUNNEL_PORT}:{TUNNEL_PORT_LAST}"
# the same range as written for firewall rules / user messages ("FIRST-LAST")
TUNNEL_PORT_FIREWALL_RANGE = f"{TUNNEL_PORT}-{TUNNEL_PORT_LAST}"


# resolve_host() and is_local_host() each do blocking name lookups —
# gethostbyname, getaddrinfo(gethostname()) and getfqdn(), the last of which
# does a reverse lookup and can stall for seconds on a misconfigured network.
# mirror() calls them on the UI thread, so the answers are memoised briefly.
_HOST_TTL_S = 30.0
_HOST_CACHE_MAX = 64


def _ttl_memo(seconds):
    """Memoise a one-argument host lookup for *seconds*."""

    def decorate(fn):
        store = {}

        @functools.wraps(fn)
        def wrapper(host):
            now = time.monotonic()
            hit = store.get(host)
            if hit is not None and hit[0] > now:
                return hit[1]
            value = fn(host)
            if len(store) >= _HOST_CACHE_MAX:
                store.clear()
            store[host] = (now + seconds, value)
            return value

        wrapper.cache_clear = store.clear
        return wrapper

    return decorate


@_ttl_memo(_HOST_TTL_S)
def resolve_host(host: Optional[str]) -> Optional[str]:
    """Resolve a hostname to an IPv4 address. scrcpy's tunnel needs an actual IP
    (it won't resolve a name), so a remote adb server given by hostname must be
    resolved first — otherwise the mirror silently never connects. IP strings and
    failures pass through unchanged so plain IPs always work.

    Any accidental ``:port`` suffix is stripped first (the port is supplied
    separately) so we never produce a doubled ``host:port:port``."""
    if not host:
        return host
    host = parse_host_port(host)[0]
    if not host:
        return host
    try:
        socket.inet_aton(host)  # already a dotted IPv4 — keep as-is
        return host
    except OSError:
        pass
    try:
        socket.inet_pton(socket.AF_INET6, host)  # already an IPv6 — keep as-is
        return host
    except (OSError, AttributeError):
        pass
    try:
        return socket.gethostbyname(host)  # DNS / hosts-file lookup
    except OSError:
        return host  # let adb try; we did our best


@_ttl_memo(_HOST_TTL_S)
def is_local_host(host: Optional[str]) -> bool:
    """True if *host* refers to THIS machine (localhost, 127.0.0.1, or one of this
    machine's own IPs/hostname). When the "remote" adb server is actually local —
    e.g. TurboADB is running on the same PC the device is plugged into, just
    addressed by its LAN IP — scrcpy must run LOCALLY (no network video tunnel),
    which is exactly how running scrcpy directly there works."""
    if not host:
        return True
    h = resolve_host(host)  # strip :port, resolve name → IP
    # resolve_host() has already turned a name into an address, so the
    # literal "localhost" can never reach this test
    if h in ("127.0.0.1", "::1", "0.0.0.0"):
        return True
    try:
        local = set()
        name = socket.gethostname()
        for n in (name, socket.getfqdn()):
            try:
                for info in socket.getaddrinfo(n, None):
                    local.add(info[4][0])
            except OSError:
                pass
        return h in local
    except Exception:
        return False


def _remote_server_host(host: Optional[str]) -> Optional[str]:
    """The address of *host* (resolved, as the tunnel needs it) when it names
    ANOTHER machine's adb server, else None — decided once per launch so the
    tunnel flag and the ``ANDROID_ADB_SERVER_*`` environment always agree (a
    "remote" host that is really this PC must use the local server, not its
    LAN address)."""
    if host and not is_local_host(host):
        return resolve_host(host)
    return None


def is_remote_session() -> bool:
    """True when running inside a Windows Remote Desktop session, where scrcpy's
    default GPU renderer (Direct3D/OpenGL) usually fails — software rendering is
    needed instead."""
    if os.name != "nt":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.user32.GetSystemMetrics(0x1000))  # SM_REMOTESESSION
    except Exception:
        return False


def _server_env(host: Optional[str], port: int, adb_path: Optional[str] = None):
    """Environment for the scrcpy subprocess:

    * ``ADB`` — pin scrcpy to the SAME adb binary TurboADB uses. Otherwise scrcpy
      falls back to its own bundled adb (or PATH adb) of a different version; the
      two servers then fight ("version doesn't match, killing…") and scrcpy dies
      with *"adb start-server exited unexpectedly / server connection failed"* —
      the exact error seen over Remote Desktop.
    * ``ANDROID_ADB_SERVER_HOST/PORT`` — point scrcpy at a remote adb server
      (or, without a host, at a local server on a non-default port).
    """
    env = None
    if adb_path:
        env = os.environ.copy()
        env["ADB"] = adb_path
    if not host and port and int(port) != DEFAULT_ADB_SERVER_PORT:
        env = env or os.environ.copy()
        env["ANDROID_ADB_SERVER_PORT"] = str(port)
    if host:
        ip = resolve_host(host)  # clean IP, no :port suffix
        env = env or os.environ.copy()
        # Point scrcpy's adb at the remote server. VERIFIED against adb v37:
        # ANDROID_ADB_SERVER_ADDRESS must be the **bare host** (just the IP) —
        # adb wraps it ITSELF into "tcp:<addr>:<port>". Passing "tcp:ip:port"
        # gets double-wrapped into the infamous "tcp:tcp:ip:port:port" / "no
        # host" error. HOST+PORT alone are ignored (adb falls back to the LOCAL
        # server → "no adb device found"). So: bare IP in ADDRESS + the port.
        # An IPv6 literal is the exception: adb joins it with the port as it
        # does -H, so a bare "2001:db8::1" dialled "2001:db8::1:5037" on port
        # 5555; it goes in brackets, as in adb_server_args.
        env["ANDROID_ADB_SERVER_ADDRESS"] = adb_server_address(ip) if ip else ip
        env["ANDROID_ADB_SERVER_HOST"] = ip
        env["ANDROID_ADB_SERVER_PORT"] = str(port)
    return env


def list_displays(
    serial: Optional[str] = None,
    *,
    scrcpy_path: Optional[str] = None,
    timeout: float = 25.0,
    adb_server_host: Optional[str] = None,
    adb_server_port: int = 5037,
    adb_path: Optional[str] = None,
) -> list:
    """Enumerate the device's displays via ``scrcpy --list-displays`` — essential
    on Android Automotive / IVI head units, which expose several displays
    (center stack, cluster, passenger). Returns ``[{"id": int, "size": str}, …]``.

    Raises :class:`ScrcpyError` if scrcpy can't reach the device, or has not
    answered within *timeout* seconds: scrcpy and the adb clients it started
    are ended then.
    """
    from .proctree import stop_process

    exe = find_scrcpy(scrcpy_path)
    remote = _remote_server_host(adb_server_host)
    cmd = [exe]
    if serial:
        cmd += ["--serial", serial]
    if remote:
        cmd += ["--tunnel-host", remote]
    cmd += ["--list-displays"]
    # Into a file, not pipes: scrcpy's adb clients inherit its output, and on
    # Windows a pipe is read until the last of them lets go of it.  A push to
    # a head unit that stopped answering held the call long past its timeout.
    with tempfile.TemporaryFile() as captured:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=captured,
            stderr=subprocess.STDOUT,
            creationflags=NO_WINDOW,
            env=_server_env(remote, adb_server_port, adb_path),
        )
        try:
            returncode = proc.wait(timeout=timeout)
        except BaseException as exc:  # out of time, or interrupted
            stop_process(proc, grace=0, tree=True)
            if isinstance(exc, subprocess.TimeoutExpired):
                raise ScrcpyError("scrcpy --list-displays timed out") from exc
            raise
        captured.seek(0)
        # adb's lines are in there too, in bytes of its own choosing (a pushed
        # file's path): decoded strictly, one of them cost the whole output.
        text = captured.read().decode("utf-8", "replace")
    displays = []
    seen = set()
    for m in re.finditer(r"--display(?:-id)?[= ](\d+)\s*(?:\(([^)]*)\))?", text):
        did = int(m.group(1))
        if did not in seen:
            seen.add(did)
            displays.append({"id": did, "size": (m.group(2) or "").strip()})
    if not displays and returncode != 0:
        raise ScrcpyError(
            f"scrcpy could not list displays: {text.strip()[:400] or 'no device reachable'}"
        )
    return displays


def _post_close_to_pid(pid: int) -> bool:
    """Find windows owned by *pid* and post WM_CLOSE so SDL/scrcpy exits cleanly."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        u = ctypes.windll.user32
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        u.PostMessageW.restype = wintypes.BOOL
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        found = []

        def visit(hwnd, _lparam):
            p = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid:
                found.append(hwnd)
                u.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
            return True

        u.EnumWindows(WNDENUMPROC(visit), 0)
        return bool(found)
    except Exception:
        return False


# Raises Ctrl+Break on another process's console from a short-lived helper, for
# a caller that already owns a console (AttachConsole refuses a second one).
_CTRL_BREAK_HELPER = (
    "import ctypes,sys\n"
    "k=ctypes.windll.kernel32\n"
    "p=int(sys.argv[1])\n"
    "k.FreeConsole()\n"
    "sys.exit(0 if k.AttachConsole(p) and k.GenerateConsoleCtrlEvent(1,p) else 1)\n"
)
_ERROR_ACCESS_DENIED = 5
# AttachConsole and FreeConsole act on the whole process, not on the calling
# thread, so only one Ctrl+Break is raised at a time (see _send_ctrl_break),
# and never while a local terminal's Stop is on a shell's console: the one
# lock for both (proctree.CONSOLE_LOCK).
_CTRL_BREAK_LOCK = CONSOLE_LOCK
# How long to wait before asking for a console again after AttachConsole was
# refused: the console of a moment ago may not have let go of this process yet.
_ATTACH_RETRY_S = 0.1


def _send_ctrl_break(pid: int) -> bool:
    """Deliver CTRL_BREAK_EVENT to *pid*'s process group on its own console.

    scrcpy handles Ctrl+Break like a closed window: it quits cleanly and writes
    a recording's MP4 index.  ``Popen.send_signal`` cannot deliver it, because
    GenerateConsoleCtrlEvent only reaches processes on the caller's console and
    scrcpy runs on its own hidden console (CREATE_NO_WINDOW).  A windowless
    (``--no-window``) recorder was therefore always terminated, leaving an MP4
    without its index.  Attach to scrcpy's console just long enough to raise the
    event; the caller is not in scrcpy's process group, so it never receives it.

    A process is attached to one console at a time, so the whole attach, raise,
    free and restore runs under a lock: recorders stopped together (closing the
    displays tab while several displays record) were refused their attach
    (ERROR_ACCESS_DENIED) while another one held it, and were then ended
    without their index, or had the standard handles restored under them.
    """
    if os.name != "nt" or not pid:
        return False
    try:
        import ctypes
        import sys
        from ctypes import wintypes

        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.AttachConsole.restype = wintypes.BOOL
        k.AttachConsole.argtypes = [wintypes.DWORD]
        k.FreeConsole.restype = wintypes.BOOL
        k.GenerateConsoleCtrlEvent.restype = wintypes.BOOL
        k.GenerateConsoleCtrlEvent.argtypes = [wintypes.DWORD, wintypes.DWORD]
        k.GetStdHandle.restype = wintypes.HANDLE
        k.GetStdHandle.argtypes = [wintypes.DWORD]
        k.SetStdHandle.restype = wintypes.BOOL
        k.SetStdHandle.argtypes = [wintypes.DWORD, wintypes.HANDLE]
        std_ids = (0xFFFFFFF6, 0xFFFFFFF5, 0xFFFFFFF4)  # STD_INPUT/OUTPUT/ERROR_HANDLE
        with _CTRL_BREAK_LOCK:
            for attempt in range(2):
                saved = [k.GetStdHandle(n) for n in std_ids]
                if k.AttachConsole(pid):
                    try:
                        return bool(k.GenerateConsoleCtrlEvent(1, pid))  # CTRL_BREAK_EVENT
                    finally:
                        k.FreeConsole()
                        # AttachConsole may have replaced empty standard handles
                        # with console handles that FreeConsole just invalidated.
                        for n, handle in zip(std_ids, saved):
                            k.SetStdHandle(n, handle)
                if ctypes.get_last_error() != _ERROR_ACCESS_DENIED:
                    return False  # the process is gone, or has no console
                if not attempt:
                    time.sleep(_ATTACH_RETRY_S)
        # Still refused: this process has a console of its own (it was run
        # from a terminal) and cannot attach to another, so a helper raises it.
        if getattr(sys, "frozen", False) or not sys.executable:
            return False
        done = subprocess.run(
            [sys.executable, "-I", "-S", "-c", _CTRL_BREAK_HELPER, str(int(pid))],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
            timeout=10,
        )
        return done.returncode == 0
    except Exception:
        return False


# Every scrcpy this process started and has not stopped yet. A mirror window
# outliving TurboADB keeps a device busy (and its adb connection open), so the
# app stops the survivors on the way out — see live_sessions()/stop_all().
_LIVE_SESSIONS: "list" = []
_LIVE_LOCK = threading.Lock()


def live_sessions() -> list:
    """The scrcpy sessions this process started that are still running."""
    with _LIVE_LOCK:
        sessions = list(_LIVE_SESSIONS)
    alive = [s for s in sessions if s.running]
    if len(alive) != len(sessions):
        with _LIVE_LOCK:
            _LIVE_SESSIONS[:] = [s for s in _LIVE_SESSIONS if s.running]
    return alive


# How long stop_all waits, past the sessions' own *timeout* to quit, for the
# ones that did not to be ended (a process-tree kill each).
_STOP_ALL_SLACK_S = 3.0


def stop_all(timeout: float = 5.0) -> int:
    """Stop every scrcpy still running from this process; returns how many.

    Called when TurboADB closes, so no mirror window (and no adb connection
    behind it) is left behind — a scrcpy that was never stopped keeps running
    after the app exits.  The sessions are stopped all at once and share one
    *timeout* to quit cleanly (a recording writes its MP4 index then) before
    they are ended: one after another, a closing app with several mirrors
    open waited up to *timeout* for each of them."""
    stopped = []

    def stop(session):
        try:
            session.stop(timeout=timeout)
        except Exception:
            return
        stopped.append(session)

    workers = [
        threading.Thread(target=stop, args=(session,), name="turboadb-scrcpy-stop", daemon=True)
        for session in live_sessions()
    ]
    for worker in workers:
        worker.start()
    deadline = time.monotonic() + timeout + _STOP_ALL_SLACK_S
    for worker in workers:
        worker.join(max(0.0, deadline - time.monotonic()))
    return len(stopped)


# --------------------------------------------------------------------------- #
# What scrcpy said: did it start, and if not, why
# --------------------------------------------------------------------------- #
# scrcpy's server prints this once it runs on the device ("[server] INFO:
# Device: [Acme] Head Unit (Android 14)"): the device was reached.
SCRCPY_CONNECTED = "[server] INFO: Device:"
_DEVICE_LINE = re.compile(r"\[server\] INFO: Device:\s*(.+)")
# The beginning TurboADB writes to every session log (see launch_scrcpy), and
# the line that ends it; scrcpy's own output follows.
LOG_HEADER = "TurboADB launched scrcpy as:"
LOG_HEADER_END = "\n" + "-" * 60 + "\n"

# Why scrcpy did not start, or stopped: (kind, pattern), the first kind with a
# matching line wins.  The audio kinds come first: with --require-audio scrcpy
# ends on them, and its last line is then only "Demuxer 'audio' …".
_FAILURES = (
    ("audio-unsupported", re.compile(
        r"Audio disabled:[^\n]*|audio playback capture source not supported[^\n]*"
        r"|Demuxer 'audio': stream explicitly disabled by the device", re.I)),
    ("audio-capture", re.compile(
        r"Failed to start audio capture(?!, retrying)[^\n]*|Could not capture audio playback[^\n]*"
        r"|Audio capture error[^\n]*|Audio (?:encoding|recording) error[^\n]*"
        r"|Cannot create AudioRecord[^\n]*|Could not create (?:default )?audio encoder[^\n]*"
        r"|Demuxer 'audio': stream (?:configuration error on the device|disabled due to[^\n]*)"
        r"|Audio stream error[^\n]*", re.I)),
    ("unauthorized", re.compile(r"Device is unauthorized[^\n]*|unauthorized", re.I)),
    ("no-device", re.compile(
        r"Could not find (?:any )?ADB device[^\n]*|Device could not be connected[^\n]*"
        r"|no devices/emulators found|device '[^']*' not found|Could not find USB device[^\n]*",
        re.I)),
    ("disconnected", re.compile(r"Device disconnected[^\n]*", re.I)),
    ("adb", re.compile(
        r"Could not start adb server|Could not execute \"adb[^\n]*|adb server version[^\n]*"
        r"|adb: [^\n]*", re.I)),
    ("options", re.compile(
        r"Unknown option[^\n]*|unrecognized option[^\n]*|Could not parse[^\n]*"
        r"|is specific to[^\n]*|requires a[^\n]*stream[^\n]*|not supported if[^\n]*", re.I)),
    ("record", re.compile(
        r"Recording failed[^\n]*|Failed to open output file[^\n]*|Recorder error"
        r"|Could not record (?:audio|last) packet"
        r"|Recording stopped before headers were processed|Could not open output file[^\n]*",
        re.I)),
    ("server", re.compile(
        r"Server connection failed|Could not connect to[^\n]*|Could not (?:forward|listen on)[^\n]*",
        re.I)),
)
_LEVEL_PREFIX = re.compile(r"^(?:\[server\]\s*)?(?:VERBOSE|DEBUG|INFO|WARN|WARNING|ERROR|FATAL):\s*")
# Kinds that are about the audio: `turboadb audio` / `scrcpy` exit with 4.
AUDIO_FAILURES = ("audio-unsupported", "audio-capture")


def scrcpy_output(log_text: str) -> str:
    """scrcpy's own output from a session log, without TurboADB's header."""
    text = str(log_text or "")
    if text.startswith(LOG_HEADER):
        _header, found, output = text.partition(LOG_HEADER_END)
        if found:
            return output
    return text


def scrcpy_failure(text: str) -> dict:
    """Why scrcpy failed, from what it printed: ``{"kind", "error"}``.

    *kind* is ``"audio-unsupported"`` (the device gives no audio of that
    source: playback capture needs Android 13, audio Android 11),
    ``"audio-capture"`` (capturing or encoding failed), ``"unauthorized"``,
    ``"no-device"``, ``"disconnected"``, ``"adb"``, ``"options"`` (scrcpy
    refused its options), ``"server"`` or ``""``.  *error* is scrcpy's own
    line that says it, without its level prefix, or else its last error line
    (else its last line)."""
    output = scrcpy_output(text)
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    for kind, pattern in _FAILURES:
        for line in lines:
            if pattern.search(line):
                return {"kind": kind, "error": _LEVEL_PREFIX.sub("", line)}
    errors = [line for line in lines if re.match(r"^(?:\[server\]\s*)?(?:ERROR|FATAL)\b", line)]
    last = (errors or lines or [""])[-1]
    return {"kind": "", "error": _LEVEL_PREFIX.sub("", last)}


class _LogFollower:
    """Reads a session log as it grows, a whole line at a time."""

    def __init__(self, path: Optional[str]):
        self.path = path
        self._pos = 0
        self._rest = b""
        self._in_header = True

    def lines(self) -> list:
        """The lines written since the last call (scrcpy's own: TurboADB's
        header is skipped)."""
        if not self.path:
            return []
        try:
            with open(self.path, "rb") as fh:
                fh.seek(self._pos)
                data = fh.read()
                self._pos = fh.tell()
        except OSError:
            return []
        if not data:
            return []
        data = self._rest + data
        complete, sep, self._rest = data.rpartition(b"\n")
        if not sep:
            self._rest = data
            return []
        out = []
        for raw in complete.split(b"\n"):
            line = raw.decode("utf-8", "replace").rstrip("\r")
            if self._in_header:
                if line == "-" * 60:
                    self._in_header = False
                elif not line.startswith((LOG_HEADER, "  ")):
                    self._in_header = False  # no header in this log
                    out.append(line)
                continue
            out.append(line)
        return out

    def rest(self) -> list:
        """The unfinished last line too (for the end of a session)."""
        out = self.lines()
        if self._rest:
            out.append(self._rest.decode("utf-8", "replace").rstrip("\r"))
            self._rest = b""
        return out


class ScrcpySession:
    """A running scrcpy process. Call :meth:`stop` to close the mirror window.

    :attr:`tunnel_host` is the address of the remote adb server scrcpy
    tunnels the video from, or None when it uses this PC's own server.

    :attr:`scrcpy_path` / :attr:`scrcpy_version` name the executable that
    was really started and the release it reports, :attr:`adb_path` /
    :attr:`adb_version` the adb it was given, :attr:`command` the whole
    command line."""

    def __init__(
        self,
        proc: subprocess.Popen,
        serial: Optional[str],
        log_path: Optional[str] = None,
        logfh=None,
        tunnel_host: Optional[str] = None,
    ):
        self._proc = proc
        self.serial = serial
        self.log_path = log_path
        self._logfh = logfh
        self.tunnel_host = tunnel_host
        self.command: list = []
        self.scrcpy_path: Optional[str] = None
        self.scrcpy_version: Optional[str] = None
        self.adb_path: Optional[str] = None
        self.adb_version: Optional[str] = None
        self.device: Optional[str] = None  # what scrcpy's server said the device is
        self._follower = _LogFollower(log_path)
        with _LIVE_LOCK:
            # drop the ones that have since exited, so a long session that
            # starts many screens does not hold on to every finished process
            _LIVE_SESSIONS[:] = [s for s in _LIVE_SESSIONS if s.running]
            _LIVE_SESSIONS.append(self)

    def read_log(self) -> str:
        """Return scrcpy's captured stdout/stderr (for diagnosing a failed start)."""
        if not self.log_path:
            return ""
        try:
            with open(self.log_path, encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except Exception:
            return ""

    def new_lines(self) -> list:
        """scrcpy's output lines written since the last call (needs a
        session log: ``launch_scrcpy(log_path=...)`` or ``capture=True``)."""
        lines = self._follower.lines()
        for line in lines:
            if self.device is None:
                found = _DEVICE_LINE.search(line)
                if found:
                    self.device = found.group(1).strip()
        return lines

    def outcome(self, code: Optional[int] = None) -> dict:
        """How the session ended, from its exit code and what scrcpy printed:
        ``{"exit_code", "error", "kind", "output"}``."""
        if code is None:
            code = self._proc.poll()
        output = scrcpy_output(self.read_log()).strip()
        failure = scrcpy_failure(output)
        error = failure["error"]
        if code not in (0, None) and not error:
            error = f"scrcpy exited with code {code} and printed nothing"
        return {"exit_code": code, "error": error, "kind": failure["kind"], "output": output}

    def wait_started(self, timeout: float = 30.0, settle: float = 1.5, *, on_line=None,
                     cancel=None) -> dict:
        """Wait until scrcpy has started for real, or has failed.  Returns
        ``{"ok", "state", "pid", "device", "exit_code", "error", "kind",
        "output"}``; *state* is ``"started"``, ``"failed"`` (scrcpy ended:
        *error* is its own line saying why, *output* all it printed),
        ``"timeout"`` (it did not reach the device within *timeout* s: it is
        still running, stop it) or ``"cancelled"``.

        Started means: scrcpy's server reported the device
        (:data:`SCRCPY_CONNECTED`) and scrcpy was still running *settle*
        seconds later.  A start that fails (no device, a refused option, no
        audio with ``--require-audio``) ends within that time, so it is never
        reported as started.  Each line scrcpy prints meanwhile goes to
        *on_line*.  Needs a session log (``capture=True``)."""
        from .adbproc import cancel_check

        stop = cancel_check(cancel)
        deadline = time.monotonic() + max(0.0, timeout)
        connected_at = None

        def feed(lines):
            nonlocal connected_at
            for line in lines:
                if connected_at is None and SCRCPY_CONNECTED in line:
                    connected_at = time.monotonic()
                if on_line is not None:
                    try:
                        on_line(line)
                    except Exception:
                        pass

        base = {"pid": self.pid, "device": None, "exit_code": None, "error": None,
                "kind": None, "output": ""}
        while True:
            feed(self.new_lines())
            code = self._proc.poll()
            if code is not None:
                feed(self._follower.rest())
                ended = self.outcome(code)
                if not ended["error"]:
                    ended["error"] = f"scrcpy ended (exit code {code}) before it had started"
                return dict(base, ok=False, state="failed", device=self.device, **ended)
            now = time.monotonic()
            if connected_at is not None and now - connected_at >= settle:
                return dict(base, ok=True, state="started", device=self.device)
            if stop is not None and stop():
                return dict(base, ok=False, state="cancelled", error="cancelled",
                            device=self.device)
            if now >= deadline:
                output = scrcpy_output(self.read_log()).strip()
                reached = "reached the device but did not settle" if connected_at else (
                    "did not reach the device")
                return dict(base, ok=False, state="timeout", kind="timeout", device=self.device,
                            error=f"scrcpy {reached} within {timeout:g} s", output=output)
            time.sleep(0.05)

    @property
    def pid(self) -> int:
        return self._proc.pid

    @property
    def running(self) -> bool:
        if self._proc.poll() is None:
            return True
        # Ended, by stop() or by itself (its window closed, a crash): nothing
        # writes the log any more, and an open handle keeps it from being
        # deleted on Windows.
        self._close_log()
        return False

    def wait(self, timeout: Optional[float] = None) -> int:
        code = self._proc.wait(timeout=timeout)
        self._close_log()
        return code

    def _close_log(self) -> None:
        logfh, self._logfh = self._logfh, None
        if logfh is not None:
            try:
                logfh.close()
            except Exception:
                pass

    def stop(self, timeout: float = 5.0) -> None:
        """Ask scrcpy to quit cleanly, as closing its window does, and wait up to
        *timeout* seconds (a recording's MP4 index is written then) before
        ending the process and the adb clients it started.

        scrcpy.exe is not a job object, so killing it alone orphaned its
        ``adb shell ... app_process`` server client and any ``adb push`` /
        ``forward`` still running, and they lived on until the device side
        gave up: the hard way ends its process tree, sparing an adb server
        one of them had to start (proctree)."""
        from .proctree import stop_process

        try:
            grace = timeout
            if self.running and os.name == "nt":
                # TerminateProcess is no request to quit: close the window, and
                # Ctrl+Break a windowless session (--no-window), which has none
                _post_close_to_pid(self._proc.pid)
                _send_ctrl_break(self._proc.pid)
                try:
                    self._proc.wait(timeout=timeout)
                except Exception:
                    pass
                grace = 0
            # off Windows terminate() is SIGTERM: scrcpy quits as cleanly
            stop_process(self._proc, grace=grace, tree=True)
        except Exception:
            pass

        self._close_log()
        with _LIVE_LOCK:
            if self in _LIVE_SESSIONS:
                _LIVE_SESSIONS.remove(self)

    def __enter__(self) -> "ScrcpySession":
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    def __repr__(self) -> str:
        state = "running" if self.running else "stopped"
        return f"<ScrcpySession serial={self.serial!r} pid={self.pid} {state}>"


def launch_scrcpy(
    serial: Optional[str] = None,
    options: Optional[ScrcpyOptions] = None,
    *,
    scrcpy_path: Optional[str] = None,
    adb_server_host: Optional[str] = None,
    adb_server_port: int = 5037,
    log_path: Optional[str] = None,
    adb_path: Optional[str] = None,
    capture: bool = False,
    in_job: bool = False,
) -> ScrcpySession:
    """
    Start scrcpy for *serial* (or the only device) with *options*. Returns a
    :class:`ScrcpySession` immediately; the mirror runs in its own window.

    With *adb_server_host* set, scrcpy is pointed at that remote adb server (so
    you can mirror a device plugged into another machine); a host that is this
    PC uses its own server (see :attr:`ScrcpySession.tunnel_host`).

    Every start is logged (logger ``turboadb.scrcpy``, and the session log's
    header) with the scrcpy executable that runs and the release it reports,
    and the adb it is given: the one place every screen, recording and audio
    capture of the CLI, the GUI and an embedded TurboADB starts scrcpy.

    *capture* writes scrcpy's output to a session log of its own when no
    *log_path* is given (see :meth:`ScrcpySession.wait_started`).  *in_job*
    starts it in TurboADB's kill-on-close job (see :mod:`turboadb.adbproc`),
    so it ends with the program that started it, a crash too.

    Raises :class:`ADBNotFoundError` if scrcpy is missing, or
    :class:`ScrcpyError` if it cannot be launched.
    """
    exe = find_scrcpy(scrcpy_path)
    scrcpy_release = tool_version("scrcpy", exe)
    adb_release = tool_version("adb", adb_path) if adb_path else None
    if capture and not log_path:
        log_path = new_session_log()
    opts = options or ScrcpyOptions()
    remote = _remote_server_host(adb_server_host)
    cmd = [exe]
    if serial:
        cmd += ["--serial", serial]
    if remote:
        # Remote adb server: scrcpy must tunnel the VIDEO socket across the
        # network. Keep selection inside a known firewall range, while allowing
        # simultaneous tabs to choose different ports instead of colliding.
        cmd += [
            f"--tunnel-host={remote}",
            f"--port={TUNNEL_PORT_RANGE}",
        ]
    cmd += opts.to_args()

    env = _server_env(remote, adb_server_port, adb_path)
    if (opts.render_driver or "").lower() == "software":
        # belt-and-braces: also force SDL software rendering via env, so it holds
        # even if this scrcpy build ignores --render-driver
        env = env or os.environ.copy()
        env["SDL_RENDER_DRIVER"] = "software"
        env["SDL_FRAMEBUFFER_ACCELERATION"] = "0"
        # linear filtering when SDL scales the frame to the window — the default
        # nearest-neighbour is what made the software-rendered (RDP) mirror look
        # jagged/blocky whenever the window size didn't match the video size
        env["SDL_RENDER_SCALE_QUALITY"] = "1"

    which = (f"scrcpy {scrcpy_release or '(release unknown)'} ({exe})"
             + (f" with adb {adb_release or '(release unknown)'} ({adb_path})" if adb_path else ""))
    _log.info("Starting %s for %s", which, serial or "the only device")
    logfh = None
    if log_path:
        try:
            logfh = open(log_path, "w", encoding="utf-8", errors="replace")
            # record EXACTLY what we run, so a failure is fully diagnosable
            logfh.write(LOG_HEADER + "\n  " + " ".join(cmd) + "\n")
            logfh.write(f"  {which}\n")
            if env and env.get("ANDROID_ADB_SERVER_ADDRESS"):
                logfh.write(
                    "  adb server = tcp:{}:{}\n".format(
                        env["ANDROID_ADB_SERVER_ADDRESS"],
                        env.get("ANDROID_ADB_SERVER_PORT", "5037"),
                    )
                )
            logfh.write("-" * 60 + "\n")
            logfh.flush()
        except Exception:
            logfh = None
    flags = NO_WINDOW
    if os.name == "nt":
        flags |= subprocess.CREATE_NEW_PROCESS_GROUP
    start, more = subprocess.Popen, {}
    if in_job:
        from .adbproc import popen as start

        more["stdin"] = subprocess.DEVNULL  # never the caller's (a `stop` line is ours)
    try:
        proc = start(
            cmd,
            creationflags=flags,
            env=env,
            stdout=(logfh or None),
            stderr=(subprocess.STDOUT if logfh else None),
            **more,
        )

    except Exception as exc:  # pragma: no cover
        raise ScrcpyError(f"Failed to launch scrcpy: {exc}") from exc
    finally:
        # scrcpy writes through its own inherited copy of the handle. Ours only
        # kept the file open (on Windows: undeletable) after scrcpy had ended,
        # and leaked outright when the launch failed.
        if logfh is not None:
            try:
                logfh.close()
            except Exception:
                pass
    session = ScrcpySession(proc, serial, log_path=log_path, tunnel_host=remote)
    session.command = list(cmd)
    session.scrcpy_path, session.scrcpy_version = exe, scrcpy_release
    session.adb_path, session.adb_version = adb_path, adb_release
    return session


# Session logs new_session_log() made, in the temp folder: one older than a
# day is a leftover (Windows keeps a running scrcpy's log from being deleted).
# A name of their own: the window's screens keep logs of theirs there too.
_SESSION_LOG_PREFIX = "turboadb-capture-"
_SESSION_LOG_KEEP_S = 24 * 3600


def new_session_log() -> str:
    """A new, empty session log in the temp folder (for ``capture=True``);
    leftovers of earlier sessions older than a day are removed first."""
    folder = tempfile.gettempdir()
    now = time.time()
    try:
        names = os.listdir(folder)
    except OSError:
        names = []
    for name in names:
        if name.startswith(_SESSION_LOG_PREFIX) and name.endswith(".log"):
            path = os.path.join(folder, name)
            try:
                if now - os.path.getmtime(path) > _SESSION_LOG_KEEP_S:
                    os.remove(path)
            except OSError:
                pass
    fd, path = tempfile.mkstemp(prefix=_SESSION_LOG_PREFIX, suffix=".log")
    os.close(fd)
    return path
