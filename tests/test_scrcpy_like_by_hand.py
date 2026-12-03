"""The screen starts scrcpy the way it runs when it is started by hand.

An embedded screen froze (touches still reached the device) where a scrcpy
started by hand on the same head unit ran smoothly: TurboADB had added a
renderer (OpenGL), a 16M bit rate, a "compatibility" profile and a ladder of
retries that changed the video.  Now scrcpy gets only what it cannot know by
itself: the device, the display the user picked (not the default one), the
window flags embedding needs to find and place its window, and the audio:

* a head unit, audio on: ``--audio-source=playback --audio-dup --require-audio``;
* any other device, audio on: nothing (scrcpy's own default);
* audio off: ``--no-audio``.

A recording is scrcpy's own ``--record``; a change of the audio choice starts
a running screen again, in place.  Headless; no device, adb or scrcpy is run.
"""

import types

import pytest

from turboadb import AUTOMOTIVE_AUDIO_ARGS, ADBConfig, ADBHandler, ScrcpyOptions

CAR_AUDIO = ["--audio-source=playback", "--audio-dup", "--require-audio"]
EMBED = ["--window-borderless", "--window-x", "-32000", "--window-y", "-32000"]


def test_the_car_audio_is_the_head_units_batch_file():
    assert list(AUTOMOTIVE_AUDIO_ARGS) == CAR_AUDIO


# --------------------------------------------------------------------------- #
# the whole command line, as launch_scrcpy runs it
# --------------------------------------------------------------------------- #
@pytest.fixture
def scrcpy(tmp_path, monkeypatch):
    from fakescrcpy import FakeScrcpy

    return FakeScrcpy(tmp_path / "scrcpy", monkeypatch)


@pytest.mark.parametrize("opts, added", [
    (ScrcpyOptions(), []),  # a phone, audio on: scrcpy's own defaults
    (ScrcpyOptions().use_automotive_audio(), CAR_AUDIO),  # a head unit, audio on
    (ScrcpyOptions(no_audio=True), ["--no-audio"]),  # audio off
    (ScrcpyOptions(display_id=2), ["--display-id", "2"]),  # a display picked
    (ScrcpyOptions(record="drive.mp4"), ["--record", "drive.mp4"]),  # recording
])
def test_the_command_is_scrcpy_and_the_serial_and_only_what_was_asked(scrcpy, opts, added):
    from turboadb.scrcpy import launch_scrcpy

    scrcpy.play({"exit": 0})
    session = launch_scrcpy("SERIAL", opts, scrcpy_path=scrcpy.path, capture=True)
    session.wait(10)
    assert session.command == [scrcpy.path, "--serial", "SERIAL"] + added


def test_one_log_line_a_start_names_scrcpy_adb_and_the_audio(monkeypatch, fake_adb):
    # fake_adb: a dummy adb (TURBOADB_ADB) - the handler never looks for an adb of this PC (CI has none)
    from turboadb import scrcpy as scrcpy_mod

    def launch(serial, opts, **kw):
        return types.SimpleNamespace(
            tunnel_host=None, scrcpy_path="C:/tools/scrcpy.exe", scrcpy_version="3.3.4",
            adb_path="C:/tools/adb.exe", adb_version="36.0.0", command=[])

    monkeypatch.setattr(scrcpy_mod, "launch_scrcpy", launch)
    lines = []
    dev = ADBHandler(ADBConfig(serial="X"), quiet=True, log_callback=lines.append)
    dev.mirror(ScrcpyOptions().use_automotive_audio())
    dev.mirror(ScrcpyOptions())
    dev.mirror(ScrcpyOptions(no_audio=True))
    assert lines == [
        "[INFO] scrcpy 3.3.4 (C:/tools/scrcpy.exe) with adb 36.0.0 (C:/tools/adb.exe), "
        "audio: --audio-source=playback --audio-dup --require-audio",
        "[INFO] scrcpy 3.3.4 (C:/tools/scrcpy.exe) with adb 36.0.0 (C:/tools/adb.exe), "
        "audio: scrcpy's default",
        "[INFO] scrcpy 3.3.4 (C:/tools/scrcpy.exe) with adb 36.0.0 (C:/tools/adb.exe), "
        "audio: --no-audio",
    ]


# --------------------------------------------------------------------------- #
# the screen in the window (Device Control); these need PyQt5 (the qapp fixture)
# --------------------------------------------------------------------------- #
class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


class _Thread:
    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def isRunning(self):
        return False

    def isFinished(self):
        return True


class _Session:
    log_path = None

    def __init__(self):
        self.running = True

    def read_log(self):
        return ""

    def stop(self, **_kwargs):
        self.running = False


class _Handler:
    serial = "SERIAL"
    config = None


class _NullDispatcher:
    def submit(self, fn, *, on_done=None, on_fail=None, priority=10):
        return True

    def stop(self):
        pass


@pytest.fixture
def screens(qapp, monkeypatch, tmp_path):
    """MirrorPanels whose scrcpy workers are stand-ins: ``launches`` (each
    launch's options), ``stops`` (a screen closing) and ``record_closes``."""
    import turboadb.gui.mirror_panel as mp
    from turboadb.gui import settings as settings_mod

    ns = types.SimpleNamespace(launches=[], stops=[], record_closes=[], panels=[],
                               path=str(tmp_path / "drive.mp4"))

    class Launch(_Thread):
        def __init__(self, handler, opts, log_path):
            self.opts, self.done, self.fail = opts, _Signal(), _Signal()
            ns.launches.append(self)

    def closer(kind):
        class Close(_Thread):
            def __init__(self, session, window_title=None, window_handle=None):
                self.session, self.done = session, _Signal()
                getattr(ns, kind).append(self)

        return Close

    monkeypatch.setattr(mp, "_IS_WIN", True)  # embedding is Windows-only
    monkeypatch.setattr(mp, "_MirrorLaunchThread", Launch)
    monkeypatch.setattr(mp, "_MirrorStopThread", closer("stops"))
    monkeypatch.setattr(mp, "_RecWaitThread", closer("record_closes"))
    monkeypatch.setattr(mp, "park_thread", lambda _thread: None)
    monkeypatch.setattr(mp.QFileDialog, "getSaveFileName",
                        lambda *_a, **_k: (ns.path, "MP4 video (*.mp4)"))
    monkeypatch.setattr(mp, "saved_dialog", lambda *_a, **_k: None)
    monkeypatch.setattr(mp.QMessageBox, "warning", lambda *_a, **_k: None)
    settings_mod.update({"scrcpy_audio": True, "scrcpy_stay_awake": False,
                         "scrcpy_turn_screen_off": False})

    def make(automotive=False):
        panel = mp.MirrorPanel(_Handler(), {"name": "dev"}, automotive=automotive,
                               dispatcher=_NullDispatcher())
        panel.logged = []
        panel.log.connect(panel.logged.append)
        ns.panels.append(panel)
        return panel

    ns.make = make
    yield ns
    for panel in ns.panels:
        panel._scrcpy = None
        panel._recording = False
        panel._launch_pending = False
        panel.close_panel()
        panel.close()


def _spin(qapp):
    for _ in range(3):  # a queued start runs from the event loop
        qapp.processEvents()


def _command(opts):
    """The screen's scrcpy options, with its window title (a fresh one at
    every start) as ``<title>``."""
    args = opts.to_args()
    at = args.index("--window-title")
    return args[:at + 1] + ["<title>"] + args[at + 2:]


def _started(screens, panel, **spec):
    panel.start(**spec)
    return _command(screens.launches[-1].opts)


def test_a_phone_with_audio_gets_scrcpys_own_defaults(screens):
    panel = screens.make()
    assert _started(screens, panel) == EMBED + ["--window-title", "<title>", "--raw-key-events"]


def test_a_head_unit_with_audio_gets_its_car_playback(screens):
    panel = screens.make(automotive=True)
    assert _started(screens, panel) == (
        EMBED + CAR_AUDIO + ["--window-title", "<title>", "--raw-key-events"])


@pytest.mark.parametrize("automotive", [False, True])
def test_audio_off_is_no_audio(screens, automotive):
    panel = screens.make(automotive=automotive)
    panel._opt["audio"] = False
    assert _started(screens, panel) == (
        EMBED + ["--no-audio", "--window-title", "<title>", "--raw-key-events"])


def test_a_picked_display_is_named_and_the_default_one_is_not(screens):
    panel = screens.make()
    panel._got_displays([{"id": 0, "size": "1920x720"}, {"id": 2, "size": "1280x720"}])
    assert _started(screens, panel, display_id=2)[:2] == ["--display-id", "2"]
    panel._launch_pending = False
    assert "--display-id" not in _started(screens, panel, display_id=0)


def test_a_separate_window_carries_only_its_title(screens):
    panel = screens.make(automotive=True)
    assert _started(screens, panel, embed=False) == CAR_AUDIO + ["--window-title", "<title>"]
    assert screens.launches[-1].opts.window_title.startswith("TurboADB — dev — SERIAL")


def test_old_tuning_in_settings_is_ignored_and_ticked_options_are_added(screens):
    """A bit rate, size, codec or audio source an older settings file holds
    no longer reaches scrcpy; a box the user ticks still does."""
    from turboadb.gui import settings as settings_mod

    settings_mod.update({"scrcpy_bit_rate": "32M", "scrcpy_max_size": 1024,
                         "scrcpy_video_codec": "h265", "scrcpy_audio_source": "mic",
                         "scrcpy_audio_codec": "aac", "scrcpy_audio_buffer": 80})
    panel = screens.make()
    assert _started(screens, panel) == EMBED + ["--window-title", "<title>", "--raw-key-events"]
    panel._launch_pending = False
    settings_mod.update({"scrcpy_stay_awake": True})
    panel._opt["soft"] = True  # Options → Software rendering
    args = _started(screens, panel)
    assert "--stay-awake" in args and "--render-driver=software" in args
    assert not any(a.startswith(("--video-bit-rate", "--max-size", "--max-fps",
                                 "--video-codec")) for a in args)


def test_recording_is_the_screens_own_record(screens, qapp):
    panel = screens.make(automotive=True)
    shown = _started(screens, panel)
    screens.launches[-1].done.emit(_Session())
    panel._begin_record()
    screens.stops[-1].done.emit(True)  # the screen closes, and starts again recording
    _spin(qapp)
    assert len(screens.launches) == 2
    recording = _command(screens.launches[-1].opts)
    assert recording == ["--record", screens.path] + shown


# ---- a change of audio starts the running screen again, in place -------------
def _running(screens, panel, **spec):
    panel.start(**spec)
    session = _Session()
    screens.launches[-1].done.emit(session)
    return session


def test_turning_audio_off_restarts_the_running_screen_without_it(screens, qapp):
    panel = screens.make(automotive=True)
    panel._got_displays([{"id": 0, "size": "1920x720"}, {"id": 2, "size": "1280x720"}])
    live = _running(screens, panel, display_id=2)
    assert all(a in screens.launches[-1].opts.to_args() for a in CAR_AUDIO)
    panel.btn_audio.click()  # the speaker button: audio off
    (closing,) = screens.stops
    assert closing.session is live  # the screen closes…
    closing.done.emit(True)
    _spin(qapp)
    assert len(screens.launches) == 2  # …and comes back by itself
    args = screens.launches[-1].opts.to_args()
    assert "--no-audio" in args and args[:2] == ["--display-id", "2"]
    assert not any(a in args for a in CAR_AUDIO)
    assert screens.launches[-1].opts.window_borderless  # still inside the tab
    assert not any("restart the display to apply" in line for line in panel.logged)
    assert any("audio changed: starting the screen again" in line for line in panel.logged)

    screens.launches[-1].done.emit(_Session())
    panel.btn_audio.click()  # and on again
    screens.stops[-1].done.emit(True)
    _spin(qapp)
    assert len(screens.launches) == 3
    assert [a for a in screens.launches[-1].opts.to_args() if a in CAR_AUDIO] == CAR_AUDIO


def test_an_audio_change_while_scrcpy_launches_replaces_that_launch(screens):
    panel = screens.make()
    panel.start()  # still launching
    panel.act_audio.setChecked(False)  # Options → Forward audio, unticked
    assert panel._cancel_launch and panel._queued_start is not None
    screens.launches[0].done.emit(_Session())  # the launch reports: closed again
    assert screens.stops


def test_an_audio_change_with_no_screen_starts_nothing(screens):
    panel = screens.make()
    panel.btn_audio.click()
    assert screens.launches == [] and screens.stops == []
    assert panel._opt["audio"] is False
    assert "--no-audio" in _started(screens, panel)  # the next start takes it


def test_an_audio_change_while_recording_waits_for_stop_recording(screens, qapp):
    panel = screens.make()
    _running(screens, panel)
    panel._begin_record()
    screens.stops[-1].done.emit(True)
    _spin(qapp)
    recorder = _Session()
    screens.launches[-1].done.emit(recorder)
    panel.btn_audio.click()  # a restart now would end the recording
    assert len(screens.launches) == 2 and len(screens.stops) == 1
    assert any("the change applies when the recording stops" in line for line in panel.logged)
    panel._toggle_record()  # Stop recording: the screen comes back with the new audio
    with open(screens.path, "wb") as fh:
        fh.write(b"\x00\x00\x00\x20ftypisom")
    screens.record_closes[-1].done.emit(True)
    _spin(qapp)
    assert len(screens.launches) == 3
    assert screens.launches[-1].opts.record is None
    assert "--no-audio" in screens.launches[-1].opts.to_args()


def test_the_audio_setting_reaches_every_open_screen(screens, qapp):
    """Settings › scrcpy › Audio, saved: each screen takes it as from its own
    speaker button; a running one starts again with it."""
    from PyQt5.QtWidgets import QWidget

    from turboadb.gui.mirror_panel import MirrorPanel

    root = QWidget()
    try:
        running, idle = screens.make(automotive=True), screens.make()
        for panel in (running, idle):
            panel.setParent(root)
        _running(screens, running)
        MirrorPanel.apply_audio_setting(root, False)
        assert idle._opt["audio"] is False and not idle.btn_audio.isChecked()
        screens.stops[-1].done.emit(True)
        _spin(qapp)
        assert len(screens.launches) == 2
        assert "--no-audio" in screens.launches[-1].opts.to_args()
        assert screens.launches[-1].opts.window_borderless  # in place: inside its tab
    finally:
        for panel in screens.panels:
            panel.setParent(None)
        root.deleteLater()


def test_a_head_unit_found_after_the_start_gets_its_car_audio(screens, qapp):
    """Start pressed before the device's profile was read: the screen ran with
    a phone's audio; once it is known to be a head unit it starts again."""
    panel = screens.make(automotive=False)
    live = _running(screens, panel)
    panel.set_automotive_default(True)
    assert screens.stops[-1].session is live
    screens.stops[-1].done.emit(True)
    _spin(qapp)
    assert [a for a in screens.launches[-1].opts.to_args() if a in CAR_AUDIO] == CAR_AUDIO
    # told again what it already is: nothing restarts
    screens.launches[-1].done.emit(_Session())
    panel.set_automotive_default(True)
    assert len(screens.stops) == 1


def test_the_options_offer_no_compatibility_mode_and_no_audio_source(screens):
    panel = screens.make(automotive=True)
    panel._ensure_options_menu()
    assert "act_compat" not in panel.__dict__ and "cmb_audio_source" not in panel.__dict__
    assert "IVI compatibility" not in panel.btn_opts.toolTip()
    assert panel.act_soft.isChecked() is False  # software rendering: only when ticked


def test_logging_is_quiet_about_workarounds(screens):
    panel = screens.make(automotive=True)
    panel.start()
    said = " ".join(panel.logged)
    for gone in ("Remote Desktop", "software rendering", "compat", "OpenGL", "IVI-compatible"):
        assert gone not in said, gone
