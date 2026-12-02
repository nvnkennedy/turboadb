"""Shared pytest fixtures: a fake adb that records argv and returns canned
output, so the real ADBHandler code paths (arg building, parsing, safe-mode) run
without a device or a real adb binary — portable across Linux/Windows CI."""
import gc
import os
import sys
import tempfile

repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if sys.path[0] != repo_root:
    sys.path.insert(0, repo_root)

# Never let GUI tests read or write the developer's real ~/.turboadb profile.
# Besides leaking state between runs, a redirected/profile-scanned home directory
# can make a tiny settings or terminal-log write hang the suite.
_TEST_HOME = tempfile.mkdtemp(prefix="turboadb-tests-")
os.environ["HOME"] = _TEST_HOME
os.environ["USERPROFILE"] = _TEST_HOME
# A MainWindow built by a test runs its startup tool check.  With auto-fetch on
# it downloaded platform-tools on a worker thread that outlived the test, and
# Qt later crashed the whole run (access violation).  Tests that exercise
# auto-fetch opt back in with monkeypatch.setenv.
os.environ["TURBOADB_AUTO_FETCH"] = "0"
# A GUI launch on Windows builds TurboADB.exe and starts the GUI in it: tests
# keep it in-process.  Those of the launcher itself delete this.
os.environ["TURBOADB_NO_LAUNCHER"] = "1"
# Qt's platform plugin is chosen once per process, by whichever test happens to
# create the QApplication first.  Several test modules set this themselves, so a
# GUI test could pass when run alone and crash natively in the full run.  conftest
# is imported before any test module, so setting it here decides it for everyone.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

# The ports an adb server of this PC may be listening on (the default, and the
# one its environment names): no test reaches them, see _no_adb_server_of_this_pc.
ADB_PORTS_OF_THIS_PC = {5037}
if os.environ.get("ANDROID_ADB_SERVER_PORT", "").isdigit():
    ADB_PORTS_OF_THIS_PC.add(int(os.environ["ANDROID_ADB_SERVER_PORT"]))


class FakeCompleted:
    def __init__(self, args, returncode=0, stdout=b"", stderr=b""):
        self.args = args
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class FakeAdb:
    """Records every adb argv and answers a configurable set of responses.

    responses: maps a matching function OR a substring (matched against the
    joined argv after the adb path) to (returncode, stdout, stderr). bytes or str
    stdout both accepted. Default: success with empty output.

    For ``adb shell`` it is the device's shell too: a command that ends with
    the mark of a change that worked (``… && echo TURBOADB_DONE``, see
    remotefs._marked) prints the mark after an answer whose return code is 0.
    With ``exit_status = False`` it is a device before Android 7: adb exits 0
    whatever the command did, and its errors arrive with its output.
    """

    exit_status = True

    def __init__(self):
        self.calls = []  # list of argv lists
        self.rules = []  # (predicate, (rc, out, err))

    def add(self, needle, stdout=b"", returncode=0, stderr=b""):
        if isinstance(stdout, str):
            stdout = stdout.encode()
        if isinstance(stderr, str):
            stderr = stderr.encode()
        if callable(needle):
            pred = needle
        else:

            def pred(argv, n=needle):
                return n in " ".join(argv)

        self.rules.append((pred, (returncode, stdout, stderr)))
        return self

    def _answer(self, argv):
        for pred, resp in self.rules:
            if pred(argv):
                return resp
        return (0, b"", b"")

    def run(self, cmd, **kw):
        argv = list(cmd)
        self.calls.append(argv)
        rc, out, err = self._answer(argv)
        if "shell" in argv:
            rc, out, err = self._as_the_device_shell(str(argv[-1]), rc, out, err)
        text = kw.get("text") or kw.get("universal_newlines")
        if text:
            out = out.decode() if isinstance(out, bytes) else out
            err = err.decode() if isinstance(err, bytes) else err
        return FakeCompleted(argv, rc, out, err)

    def adbproc_run(self, cmd, *, timeout=None, cancel=None, input=None, **kw):
        """turboadb.adbproc.run (every adb client goes through it): the answer
        of subprocess.run, which the fixture makes this fake's (a test may
        replace it again: one that raises), as the result of a client run to
        its end.  A TimeoutExpired it raises is a client ended at its time
        limit; an OSError goes on (adb could not be started)."""
        import subprocess

        from turboadb import adbproc

        try:
            done = subprocess.run(cmd, timeout=timeout, input=input, **kw)
        except subprocess.TimeoutExpired as exc:
            return adbproc.Finished(adbproc.TIMEOUT_EXIT_CODE, exc.stdout or b"",
                                    exc.stderr or b"", "timeout")

        def raw(data):
            return data.encode() if isinstance(data, str) else (data or b"")

        return adbproc.Finished(done.returncode, raw(done.stdout), raw(done.stderr), "")

    def _as_the_device_shell(self, command, rc, out, err):
        from turboadb.remotefs import DONE_MARK

        done = rc == 0 and command.endswith("&& echo " + DONE_MARK)
        if not self.exit_status:
            rc, out, err = 0, out + err, err[:0]  # one stream, and no status
        if done:  # after everything the command itself said
            mark = DONE_MARK + "\n"
            out += mark.encode() if isinstance(out, bytes) else mark
        return rc, out, err

    def last(self):
        return self.calls[-1] if self.calls else None

    def argv_after_adb(self, index=-1):
        """The call's argv with the adb executable path stripped off the front."""
        return self.calls[index][1:]


@pytest.fixture
def fake_adb(monkeypatch, tmp_path):
    """Install a FakeAdb, point find_adb at a dummy file, and patch subprocess.run
    inside turboadb.core / turboadb.tools so the handler uses it."""
    import turboadb.core as core
    import turboadb.tools as tools

    dummy = tmp_path / ("adb.exe" if __import__("os").name == "nt" else "adb")
    dummy.write_text("")
    monkeypatch.setenv("TURBOADB_ADB", str(dummy))
    monkeypatch.setenv("TURBOADB_AUTO_FETCH", "0")  # never touch the network

    from turboadb import adbproc

    fake = FakeAdb()
    monkeypatch.setattr(core.subprocess, "run", fake.run)
    monkeypatch.setattr(tools.subprocess, "run", fake.run)
    # every adb client goes through turboadb.adbproc (6.5.0); its run_compat,
    # run_text and call answer from a replaced subprocess.run / call by themselves
    monkeypatch.setattr(adbproc, "run", fake.adbproc_run)
    return fake


@pytest.fixture(autouse=True)
def _no_open_message_box(monkeypatch):
    """Qt's offscreen platform crashes in QMessageBox (a real desktop does not),
    and a question left open would wait for nobody.  A window left open by one
    test can ask it during another (the launch check of a PC with no adb)."""
    try:
        from PyQt5.QtWidgets import QMessageBox
    except ImportError:
        return
    monkeypatch.setattr(QMessageBox, "open", lambda self: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_k: QMessageBox.No)
    for name in ("information", "warning", "critical"):
        monkeypatch.setattr(QMessageBox, name, lambda *_a, **_k: QMessageBox.Ok)


@pytest.fixture(autouse=True)
def _no_winget(monkeypatch):
    """This PC's winget, and what it installed, stay out of the tests."""
    from turboadb import tools, toolsdl

    monkeypatch.setattr(tools, "_winget_package_roots", lambda: [])
    monkeypatch.setattr(toolsdl, "winget_exe", lambda: None)


@pytest.fixture(autouse=True)
def _fresh_host_lookups():
    """Clear the scrcpy host-lookup memo between tests.

    resolve_host()/is_local_host() memoise their blocking name lookups for 30 s,
    so without this a value resolved by one test would leak into the next one's
    monkeypatched socket and make the outcome depend on test order."""
    from turboadb import scrcpy

    scrcpy.resolve_host.cache_clear()
    scrcpy.is_local_host.cache_clear()
    yield
    scrcpy.resolve_host.cache_clear()
    scrcpy.is_local_host.cache_clear()


@pytest.fixture(autouse=True)
def _fresh_adb_server_state():
    """Forget the adb server launchers and ownership records between tests.

    ensure_adb_server remembers its in-flight launcher and the servers it
    started: a fake launcher left running by one test would make every later
    start wait on it instead of launching, and a recorded server would make a
    later exit test stop a server it never started."""
    from turboadb import tools

    tools._reset_server_state()
    yield
    tools._reset_server_state()


@pytest.fixture(autouse=True)
def _no_real_device_connect(monkeypatch):
    """GUI tests build DeviceTabs for made-up serials such as "123". Their
    automatic connect ran the real ``adb -s 123 wait-for-device``, which waits
    for a device that never appears; when pytest exited, that adb child was
    orphaned, and dozens piled up across runs. The connect thread still starts
    (tab lifecycle stays as in the app) but runs no adb; tests that need a
    connection call ``_on_connected`` with a fake handler."""
    try:
        from turboadb.gui import device_tab
    except Exception:  # PyQt5 is not installed (CI installs only [test])
        yield
        return
    monkeypatch.setattr(device_tab._ConnectThread, "run", lambda self: None)
    yield


@pytest.fixture(autouse=True, scope="session")
def _no_real_adb_server_start():
    """No test starts an adb server from an adb of this PC (winget's, PATH's,
    the SDK's): it would serve the developer's own phones and outlive the run.
    Only an adb the tests made (under the temp folder) may be started; any
    other start fails loudly, naming the adb, instead of quietly running it."""
    import tempfile

    from turboadb import adbproc

    real = adbproc.popen
    allowed = [os.path.normcase(os.path.realpath(tempfile.gettempdir())),
               os.path.normcase(os.path.realpath(_TEST_HOME))]

    import subprocess

    def guarded(cmd, *args, **kwargs):
        if subprocess.Popen is not adbproc._REAL_POPEN:
            return real(cmd, *args, **kwargs)  # a test's stand-in: no process starts
        try:
            argv = [str(part) for part in cmd]
        except TypeError:
            argv = [str(cmd)]
        if any(part in ("start-server", "fork-server") for part in argv):
            exe = os.path.normcase(os.path.realpath(argv[0])) if argv else ""
            if os.path.isabs(argv[0]) and not any(exe.startswith(root) for root in allowed):
                raise OSError(f"a test tried to start this PC's adb server with {argv[0]}")
            if not os.path.isabs(argv[0]):
                raise OSError(f"a test tried to start an adb server with {argv[0]!r} from PATH")
        return real(cmd, *args, **kwargs)

    # Any adb command but "version" starts a server when none answers (adb
    # forks "fork-server" by itself): so no real process of an adb of this PC
    # runs at all, whatever starts it (subprocess.run, Popen, adbproc).
    real_execute = subprocess.Popen._execute_child

    def first_word(args):
        if isinstance(args, (list, tuple)):
            return str(args[0]) if args else "", [str(a) for a in args[1:]]
        text = str(args).strip()
        if text.startswith('"'):
            head, _, rest = text[1:].partition('"')
        else:
            head, _, rest = text.partition(" ")
        return head, rest.split()

    def execute_child(self, args, executable, *rest, **kwargs):
        program, words = first_word(args)
        name = os.path.basename(str(executable or program)).lower()
        if name in ("adb", "adb.exe") and words[:1] != ["version"]:
            exe = os.path.normcase(os.path.realpath(str(executable or program)))
            if not (os.path.isabs(str(executable or program))
                    and any(exe.startswith(root) for root in allowed)):
                raise OSError(f"a test tried to run this PC's adb: {program} {' '.join(words)}")
        return real_execute(self, args, executable, *rest, **kwargs)

    stand_in = pytest.MonkeyPatch()
    stand_in.setattr(adbproc, "popen", guarded)
    stand_in.setattr(subprocess.Popen, "_execute_child", execute_child)
    yield
    stand_in.undo()


@pytest.fixture(autouse=True, scope="session")
def _no_adb_server_of_this_pc():
    """A developer's PC often has an adb server running, with devices
    attached, and no test may reach it: a connection to its port on this PC
    is refused, as on a machine where none runs.  (The adb commands the
    engine starts are faked; this covers the code that asks a server over a
    socket.)  The tests' own stand-in servers listen on ports of their own."""
    import errno
    import socket

    this_pc = {"127.0.0.1", "localhost", "::1"}

    def refused(address):
        try:
            host, port = address[0], address[1]
        except (TypeError, IndexError, KeyError):
            return False
        return port in ADB_PORTS_OF_THIS_PC and str(host).lower() in this_pc

    connect, connect_ex = socket.socket.connect, socket.socket.connect_ex

    def guarded_connect(self, address):
        if refused(address):
            raise ConnectionRefusedError(errno.ECONNREFUSED, "no test reaches an adb server of this PC")
        return connect(self, address)

    def guarded_connect_ex(self, address):
        if refused(address):
            return errno.ECONNREFUSED
        return connect_ex(self, address)

    socket.socket.connect = guarded_connect
    socket.socket.connect_ex = guarded_connect_ex
    try:
        yield
    finally:
        socket.socket.connect = connect
        socket.socket.connect_ex = connect_ex


@pytest.fixture(autouse=True)
def _no_real_apps(monkeypatch, tmp_path):
    """Opening a file from the Files tab starts the app this PC has for it
    (``file_open.start``): no test ever does, and the copies of opened device
    files go to the test's own folder. Tests that check what was opened patch
    ``start`` themselves."""
    try:
        from turboadb.gui import file_open
    except Exception:  # PyQt5 is not installed
        yield
        return
    monkeypatch.setattr(file_open, "start", lambda path, choose=False: None)
    monkeypatch.setattr(file_open, "copies_root", lambda: str(tmp_path / "opened"))
    yield


@pytest.fixture(autouse=True)
def _no_ffmpeg_download(monkeypatch):
    """A webcam panel scans for cameras when it opens, and without ffmpeg that
    started the real ~160 MB download. The worker outlived its test and crashed
    a later one when its signals reached deleted widgets (and slowed the suite
    threefold). The download test re-enables it with a fake network."""
    try:
        from turboadb.gui import ffmpeg_tools
    except Exception:
        yield
        return
    monkeypatch.setattr(ffmpeg_tools, "_auto_download_supported", lambda: False)
    yield


@pytest.fixture(scope="session", autouse=True)
def _no_internet():
    """No test reaches the internet: ``urllib.request.urlopen`` answers any
    host but this PC's own with "no network" (the control API's tests talk to
    127.0.0.1).  A test that fakes ``urlopen`` replaces this for itself.

    For the whole run, as ``_no_release_lookup``: a window a test leaves open
    runs its once-a-day adb / scrcpy update later, on a worker of its own, in
    whichever test is running then.  In a test that had turned automatic
    downloads back on, one downloaded Google's platform-tools into that test's
    profile, and the window started an adb server from it."""
    import socket
    import urllib.error
    import urllib.parse
    import urllib.request

    real = urllib.request.urlopen

    def guarded(url, *args, **kwargs):
        target = getattr(url, "full_url", url)
        host = (urllib.parse.urlparse(str(target)).hostname or "").lower()
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise urllib.error.URLError(socket.gaierror(11001, f"no test reaches {host}"))
        return real(url, *args, **kwargs)

    stand_in = pytest.MonkeyPatch()
    stand_in.setattr(urllib.request, "urlopen", guarded)

    # netfetch's two other ways out: urllib without following a redirect (an
    # opener of its own, not urlopen), and Windows PowerShell with the system
    # proxy.  Neither runs in a test unless the test fakes it.
    from turboadb import netfetch

    real_open = netfetch._open

    def guarded_open(req, timeout, follow):
        if not follow:
            host = (urllib.parse.urlparse(req.full_url).hostname or "").lower()
            if host not in ("127.0.0.1", "localhost", "::1"):
                raise urllib.error.URLError(socket.gaierror(11001, f"no test reaches {host}"))
        return real_open(req, timeout, follow)  # (follow: urlopen, guarded above)

    def no_system_fetch(url, *args, **kwargs):
        raise netfetch.FetchError(f"no test reaches {urllib.parse.urlparse(url).hostname}")

    stand_in.setattr(netfetch, "_open", guarded_open)
    stand_in.setattr(netfetch, "system_fetch_supported", lambda: False)
    stand_in.setattr(netfetch, "system_fetch", no_system_fetch)
    yield
    stand_in.undo()


@pytest.fixture(scope="session", autouse=True)
def _no_release_lookup():
    """The update check asks GitHub whichever TurboADB runs: a main window does
    2.5 s after it opens, "Check for updates" at once.  No test reaches the
    network for it; those of the check give ``latest_release`` an answer of
    their own.

    For the whole run, not per test: a window that a test leaves open asks
    later, between two tests, on a worker of its own.  A stand-in that went
    with each test was gone by then, and the suite reached the network."""
    from turboadb import update

    stand_in = pytest.MonkeyPatch()
    stand_in.setattr(update, "latest_release", lambda *args, **kwargs: None)
    yield
    stand_in.undo()


@pytest.fixture(autouse=True)
def _stand_in_downloads(monkeypatch):
    """A tools download that a test fakes unpacks a file that is only named
    adb, on whichever machine the suite runs. The checks that Google builds
    adb for this machine, and that the downloaded one runs here, would refuse
    it; the tests of those checks put them back."""
    from turboadb import toolsdl

    monkeypatch.setattr(toolsdl, "adb_download_supported", lambda: True)
    monkeypatch.setattr(toolsdl, "_require_runnable", lambda adb: None)
    yield


@pytest.fixture(autouse=True)
def _settle_qt():
    """Let Qt finish with a test's widgets before the next test starts.

    Tests call ``close()`` and ``deleteLater()``, but with no event loop running
    those deletions only queue up: they are carried out by whichever later test
    happens to spin the event loop. By then Python may have dropped the last
    reference and freed the C++ object with it, so the queued delete lands on
    freed memory — a native access violation in the middle of an unrelated test
    (seen in the console tests, and only in a full run). Draining the queue here
    keeps every test's cleanup inside that test."""
    yield
    try:
        from PyQt5.QtCore import QEvent
        from PyQt5.QtWidgets import QApplication
    except Exception:  # PyQt5 is not installed (CI installs only [test])
        return
    app = QApplication.instance()
    if app is None:
        return
    # Collect first: a widget the test dropped is deleted here, and Qt drops
    # its posted events with it. Collected *during* the dispatch below, the
    # same deletion leaves Qt holding a pointer to freed memory.
    gc.collect()
    try:
        app.processEvents()
        app.sendPostedEvents(None, QEvent.DeferredDelete)
        app.processEvents()
    except RuntimeError:
        pass


@pytest.fixture(scope="session")
def qapp():
    """The ONE QApplication for the whole pytest process.

    Qt allows a single QApplication per process and fixes the platform plugin
    when it is created, so every GUI test module must share this fixture rather
    than build its own — competing fixtures made the outcome depend on test
    order.  Also exposed as ``app`` for modules that used that name."""
    pytest.importorskip("PyQt5")
    from PyQt5.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication(["turboadb-test"])
    return app


@pytest.fixture(scope="session")
def app(qapp):
    """Alias of :func:`qapp` (some modules ask for ``app``)."""
    return qapp


def _workflow_escape(text, prop=False):
    text = text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return text.replace(":", "%3A").replace(",", "%2C") if prop else text


def pytest_terminal_summary(terminalreporter):
    """On GitHub Actions each failure is an annotation too: the run's page
    lists it, and the checks API returns it without signing in for the log."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    stats = terminalreporter.stats
    for report in (stats.get("failed", []) + stats.get("error", []))[:10]:  # GitHub keeps ten
        path, line, _name = getattr(report, "location", None) or (report.nodeid, None, "")
        lines = (report.longreprtext or "").strip().splitlines()
        detail = [text for text in lines if text.startswith("E ")][:8] or lines[-6:]
        if lines and lines[-1] not in detail:
            detail.append(lines[-1])  # where it failed
        terminalreporter.write_line(
            f"::error file={_workflow_escape(str(path).replace(os.sep, '/'), True)},"
            f"line={(line or 0) + 1},title={_workflow_escape(report.nodeid, True)}"
            f"::{_workflow_escape(chr(10).join(detail))}")
