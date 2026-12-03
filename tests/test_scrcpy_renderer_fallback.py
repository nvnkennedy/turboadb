"""The renderer is scrcpy's own, and nothing changes it by itself.

The screen used to ask scrcpy for OpenGL, switch to scrcpy's default renderer
when OpenGL failed, and to software rendering when that failed too: an
embedded OpenGL picture could stop updating while touches still worked, which
a scrcpy started by hand never did.  Now no renderer is asked for, a failed
start is tried once more with the very same command, and software rendering
is used only when Options → Software rendering is ticked. Headless; scrcpy is
never run.
"""

import time

import pytest

pytest.importorskip("PyQt5")

_HEADER = (
    "TurboADB launched scrcpy as:\n"
    "  scrcpy.exe --serial ivi --window-title turboadb-embed-1\n"
    + "-" * 60
    + "\n"
)


class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


class _Launch:
    """_MirrorLaunchThread stand-in: records the options, runs nothing."""

    made = []

    def __init__(self, handler, opts, log_path):
        self.opts = opts
        self.done, self.fail = _Signal(), _Signal()
        _Launch.made.append(self)

    def start(self):
        pass

    def cancel(self):
        pass

    def isRunning(self):
        return False

    def isFinished(self):
        return True


class _Stop:
    def __init__(self, session, window_title=None, window_handle=None):
        self.done = _Signal()

    def start(self):
        self.done.emit(True)

    def isRunning(self):
        return False

    def isFinished(self):
        return True


class _Session:
    """A scrcpy that runs and never shows a window; its log is *log*."""

    log_path = None
    running = True

    def __init__(self, log):
        self.log = log

    def read_log(self):
        return self.log

    def stop(self, timeout=None):
        self.running = False


class _Handler:
    serial = "ivi"
    config = None


class _NullDispatcher:
    def submit(self, fn, *, on_done=None, on_fail=None, priority=10):
        return True

    def stop(self):
        pass


@pytest.fixture
def panel(qapp, monkeypatch):
    import turboadb.gui.mirror_panel as mp

    _Launch.made = []
    monkeypatch.setattr(mp, "_MirrorLaunchThread", _Launch)
    monkeypatch.setattr(mp, "_MirrorStopThread", _Stop)
    monkeypatch.setattr(mp, "park_thread", lambda thread: None)
    panel = mp.MirrorPanel(_Handler(), {"name": "car"}, dispatcher=_NullDispatcher())
    panel._opt["soft"] = False  # a PC with a GPU (not a Remote Desktop session)
    panel._displays = [{"id": 0, "size": "1080x2400"}]
    retries = []
    monkeypatch.setattr(panel, "_schedule_retry", lambda _ms, callback: retries.append(callback))
    monkeypatch.setattr(panel, "_scrcpy_window_up", lambda: False)
    monkeypatch.setattr(panel, "_open_scrcpy_log", lambda _text: None)
    panel.retries = retries
    yield panel
    panel._scrcpy = None
    panel._launch_pending = False
    panel.close_panel()
    panel.close()


def _command(opts):
    """The scrcpy options, but the window title (new at every start, so that
    a restart never finds the old window)."""
    args = opts.to_args()
    at = args.index("--window-title")
    return args[:at] + args[at + 2:]


def _run_retry(panel):
    panel.retries.pop(0)()
    return _Launch.made[-1].opts


def test_no_renderer_is_asked_for(panel):
    panel.start()
    opts = _Launch.made[0].opts
    assert opts.render_driver is None
    assert not any(a.startswith("--render-driver") for a in opts.to_args())


def test_a_renderer_that_cannot_be_created_is_tried_once_more_unchanged(panel):
    logs = []
    panel.log.connect(logs.append)
    panel.start()
    first = _command(_Launch.made[0].opts)
    _Launch.made[0].fail.emit(
        _HEADER + "ERROR: Could not create renderer: Couldn't find matching render driver\n"
    )
    assert panel._opt["soft"] is False  # never switched to software by itself
    assert not any("software rendering instead" in line for line in logs)
    assert _command(_run_retry(panel)) == first  # the very same command
    _Launch.made[-1].fail.emit(
        _HEADER + "ERROR: Could not create renderer: Couldn't find matching render driver\n"
    )
    assert panel.retries == []  # no third start: scrcpy's error is shown
    assert any("could not start after 2 attempts" in line for line in logs)


def test_a_start_the_watchdog_ended_is_retried_with_the_same_command(panel):
    panel.start()
    first = _command(_Launch.made[0].opts)
    _Launch.made[0].done.emit(_Session(_HEADER + "INFO: Device: [Acme] Car (Android 14)\n"))
    panel._start_t = time.time() - panel._STARTUP_TIMEOUT - 5
    panel._check_alive()  # no window in time: killed, and retried
    assert panel.retries
    assert _command(_run_retry(panel)) == first


def test_software_rendering_only_when_ticked(panel):
    panel._opt["soft"] = True  # Options → Software rendering, ticked
    panel.start()
    opts = _Launch.made[0].opts
    assert "--render-driver=software" in opts.to_args()
    # and nothing else comes with it: no bit rate, frame rate or size cap
    assert (opts.bit_rate, opts.max_fps, opts.max_size) == (None, None, None)
