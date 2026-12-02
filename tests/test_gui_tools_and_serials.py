"""6.6.0 in the window: the sidebar shows each device's and saved target's
serial under its name; the screen's "Car playback (automotive)" audio is the
head units' configuration (also in Compatibility mode), and a device that
refuses audio still gets its screen; Settings > Tools shows what runs; the
automatic adb / scrcpy update runs from the window (also embedded)."""

import pytest

pytest.importorskip("PyQt5")

from PyQt5.QtCore import QThread, Qt, pyqtSignal  # noqa: E402

import turboadb.gui.main_window as mw  # noqa: E402
from turboadb import AUTOMOTIVE_AUDIO_ARGS  # noqa: E402
from turboadb.devices import Device  # noqa: E402
from turboadb.gui.qtutil import SECOND_LINE  # noqa: E402


class _Tracker(QThread):
    result = pyqtSignal(list)

    def __init__(self, adb_path=None, parent=None):
        super().__init__(parent)

    def stop(self):
        pass

    def run(self):
        pass


class _Poll(QThread):
    result = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, adb_path=None, *, socket_only=False, parent=None):
        super().__init__(parent)

    def run(self):
        pass


class _Init(QThread):
    ready = pyqtSignal(bool, str)
    note = pyqtSignal(str)

    def __init__(self, adb_path=None, parent=None):
        super().__init__(parent)

    def run(self):
        pass


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setattr(mw, "_DeviceTracker", _Tracker)
    monkeypatch.setattr(mw, "_DevicesPoll", _Poll)
    monkeypatch.setattr(mw, "_AdbInitThread", _Init)
    for name in ("_check_tools", "_ensure_shortcuts", "_quiet_update_check",
                 "_auto_update_tools"):
        monkeypatch.setattr(mw.MainWindow, name, lambda self, *a, **k: None)
    logged = []
    monkeypatch.setattr(mw.MainWindow, "_log", lambda self, text: logged.append(text))
    win = mw.MainWindow()
    win.logged = logged
    yield win
    win.close()
    win.deleteLater()


# ---- the sidebar --------------------------------------------------------------
def test_a_connected_device_shows_its_serial_under_its_name(window):
    window._on_devices([Device(serial="R58M12345", state="device", model="i4_Head_Unit")])
    item = window.live_list.item(0)
    assert item.data(SECOND_LINE) == "R58M12345  ·  device"
    assert "R58M12345" not in item.text()  # the name alone on the first line
    assert item.data(Qt.UserRole) == "R58M12345"


def test_a_two_line_row_is_taller_and_a_one_line_row_is_not(window):
    window._on_devices([Device(serial="R58M12345", state="device", model="Pixel_7")])
    two = window.live_list.sizeHintForRow(0)
    window.live_list.item(0).setData(SECOND_LINE, None)  # as "No devices connected" is
    one = window.live_list.sizeHintForRow(0)
    assert two > one > 0


def test_a_saved_target_shows_where_it_points(window):
    window.store.save({"name": "Bench HU", "type": "usb", "serial": "7d2f91c0"})
    window.store.save({"name": "Lab tablet", "type": "network", "host": "192.168.1.50",
                      "port": 5555})
    window.refresh_sessions()
    rows = {window.session_list.item(i).text(): window.session_list.item(i).data(SECOND_LINE)
            for i in range(window.session_list.count())}
    assert rows == {"Bench HU": "7d2f91c0 (USB)", "Lab tablet": "192.168.1.50:5555"}


def test_the_quick_filter_finds_a_target_by_its_serial(window):
    window.store.save({"name": "Bench HU", "type": "usb", "serial": "7d2f91c0"})
    window.store.save({"name": "Phone", "type": "usb", "serial": "AAAA"})
    window.refresh_sessions()
    window._filter_sessions("7d2f")
    shown = [window.session_list.item(i).text() for i in range(window.session_list.count())
             if not window.session_list.item(i).isHidden()]
    assert shown == ["Bench HU"]


# ---- the automatic update from the window ------------------------------------------
def test_the_window_logs_what_the_automatic_update_did(window):
    window._on_auto_update_tools({"results": {
        "adb": {"tool": "adb", "state": "updated", "updated": True, "before": "37.0.2",
                "after": "37.0.3", "path": "C:/t/adb.exe"},
        "scrcpy": {"tool": "scrcpy", "state": "up-to-date", "updated": False}}})
    assert window.logged[0] == "[OK] adb 37.0.2 -> 37.0.3 (C:/t/adb.exe)"
    assert "adb server keeps running" in window.logged[1] and len(window.logged) == 2


def test_the_window_looks_for_updates_every_hour(window):
    assert window._tools_timer.isActive()
    assert window._tools_timer.interval() == 3600 * 1000


# ---- the screen's audio ---------------------------------------------------------
class _Handler:
    serial = "hu"
    config = None


class _NullDispatcher:
    def submit(self, fn, *, on_done=None, on_fail=None, priority=10):
        return True

    def stop(self):
        pass


@pytest.fixture
def panel(qapp):
    from turboadb.gui import settings as settings_mod
    from turboadb.gui.mirror_panel import MirrorPanel

    settings_mod.update({"scrcpy_audio": True, "scrcpy_audio_source": "automotive"})
    panel = MirrorPanel(_Handler(), {"name": "hu"}, automotive=True, dispatcher=_NullDispatcher())
    yield panel
    settings_mod.update({"scrcpy_audio_source": "output"})
    panel._scrcpy = None
    panel.close_panel()
    panel.close()


def _audio(opts):
    return [a for a in opts.to_args() if a.startswith("--audio") or a in ("--require-audio",
                                                                         "--no-audio")]


def test_car_playback_is_the_head_units_configuration_in_compat_mode(panel):
    from turboadb import ScrcpyOptions

    opts = panel._apply_audio_options(ScrcpyOptions(), compat=True)
    assert _audio(opts) == list(AUTOMOTIVE_AUDIO_ARGS)


def _pick_source(panel, source):
    panel._opt["audio_source"] = source
    if "cmb_audio_source" in panel.__dict__:
        panel.cmb_audio_source.setCurrentIndex(panel.cmb_audio_source.findData(source))


@pytest.mark.parametrize("source", ["output", "playback"])
def test_the_devices_sound_is_car_playback_on_a_head_unit(panel, source):
    """The bench: audio on, the default "output" source, Compatibility mode,
    and no sound at all: that start asked scrcpy for none.  The device's
    sound on a head unit is captured the one way that works there."""
    from turboadb import ScrcpyOptions

    _pick_source(panel, source)
    opts = panel._apply_audio_options(ScrcpyOptions(), compat=True)
    assert _audio(opts) == list(AUTOMOTIVE_AUDIO_ARGS)
    panel._opt["compat"] = False  # an automotive device without compat: the same
    assert _audio(panel._apply_audio_options(ScrcpyOptions(), compat=False)) == list(
        AUTOMOTIVE_AUDIO_ARGS)
    assert panel._audio_line(opts) == (
        "[INFO] audio: car playback (" + " ".join(AUTOMOTIVE_AUDIO_ARGS) + ")")


def test_another_source_is_used_as_chosen_in_compat_mode(panel):
    from turboadb import ScrcpyOptions

    _pick_source(panel, "mic")
    opts = panel._apply_audio_options(ScrcpyOptions(), compat=True)
    assert "--audio-source=mic" in _audio(opts) and "--no-audio" not in _audio(opts)


def test_a_start_says_why_it_has_no_audio(panel):
    from turboadb import ScrcpyOptions

    panel._opt["audio"] = False
    opts = panel._apply_audio_options(ScrcpyOptions(), compat=True)
    assert _audio(opts) == ["--no-audio"]
    assert panel._audio_line(opts).startswith("[INFO] audio: off (audio is off")
    panel._opt["audio"] = True
    opts = panel._apply_audio_options(ScrcpyOptions(), allow_audio=False, compat=True)
    assert panel._audio_line(opts) == "[INFO] audio: off (this view has no audio of its own)"


def test_a_phone_keeps_its_source(qapp):
    """Only a head unit (automotive, or in Compatibility mode, which is for
    head units) has its sound captured as car playback."""
    from turboadb import ScrcpyOptions
    from turboadb.gui import settings as settings_mod
    from turboadb.gui.mirror_panel import MirrorPanel

    settings_mod.update({"scrcpy_audio": True, "scrcpy_audio_source": "output"})
    phone = MirrorPanel(_Handler(), {"name": "phone"}, automotive=False,
                        dispatcher=_NullDispatcher())
    try:
        opts = phone._apply_audio_options(ScrcpyOptions(), compat=False)
        assert "--audio-source=output" in _audio(opts)
        assert "--require-audio" not in _audio(opts)
    finally:
        phone._scrcpy = None
        phone.close_panel()
        phone.close()


def test_a_device_that_refuses_audio_gets_its_screen_without(panel, monkeypatch):
    from turboadb import ScrcpyOptions

    retried = []
    monkeypatch.setattr(panel, "_schedule_retry", lambda delay, fn: retried.append(delay))
    panel._launch_opts = panel._apply_audio_options(ScrcpyOptions(), compat=True)
    panel._retry_or_show_scrcpy_failure(
        "[server] WARN: Audio disabled: audio playback capture source not supported before "
        "Android 13\nERROR: Demuxer 'audio': stream explicitly disabled by the device")
    assert retried and getattr(panel, "_retry_count", 0) == 0  # not one of the retries
    assert _audio(panel._apply_audio_options(ScrcpyOptions(), compat=True)) == ["--no-audio"]
    panel._save_audio_options()  # other audio options: audio is tried again
    assert _audio(panel._apply_audio_options(ScrcpyOptions(), compat=True)) == list(
        AUTOMOTIVE_AUDIO_ARGS)


# ---- the adb & scrcpy window --------------------------------------------------------
def _report(**adb):
    tool = {"name": "adb", "path": "C:/w/platform-tools/adb.exe", "version": "37.0.2",
            "source": "winget", "source_text": "winget", "latest": "37.0.3",
            "state": "update-available", "error": None, "note": None, "downloadable": True,
            "others": [{"path": "C:/sdk/adb.exe", "source": "sdk", "version": "37.0.0",
                        "source_text": "Android SDK / install location", "relation": "older"}]}
    tool.update(adb)
    scrcpy = {"name": "scrcpy", "path": "C:/w/scrcpy.exe", "version": "5.0.1", "source": "winget",
              "source_text": "winget", "latest": "5.0.1", "state": "up-to-date", "error": None,
              "note": None, "downloadable": True, "others": []}
    return {"adb": tool, "scrcpy": scrcpy, "tools": [tool, scrcpy],
            "adb_server": {"running": True, "port": 5037, "version": "37.0.2",
                           "executable": "C:/w/platform-tools/adb.exe", "same_as_adb": True},
            "auto_update": {"enabled": True, "last_check": None}}


@pytest.fixture
def tools_win(qapp, monkeypatch):
    from turboadb.gui import tools_window

    monkeypatch.setattr(tools_window.ToolsWindow, "refresh", lambda self, *a, **k: None)
    win = tools_window.ToolsWindow(log=lambda line: logged.append(line))
    logged = []
    win.logged = logged
    yield win
    win.close()
    win.deleteLater()


def test_the_window_shows_each_tool_its_copies_and_state(tools_win):
    tools_win.show_report(_report())
    adb, scrcpy = tools_win.cards["adb"], tools_win.cards["scrcpy"]
    assert adb.title.text() == "adb  37.0.2" and adb.pill.text() == "37.0.3 is out"
    assert adb.pill.property("state") == "warn" and adb.button.text() == "Update"
    shown = adb.lines.text()
    assert "winget" in shown and "port 5037 runs adb 37.0.2 (this adb)" in shown
    assert "37.0.0" in shown and "older, not used" in shown and "adb.exe" in shown
    assert scrcpy.pill.text() == "up to date" and scrcpy.button.text() == "Reinstall"
    assert tools_win.last.text() == "Last check: not yet"
    assert tools_win._outdated() == ["adb"]


def test_an_older_copy_set_on_purpose_is_said(tools_win):
    tools_win.show_report(_report(state="older-in-use", source="setting",
                                  source_text="Settings > Tools path"))
    adb = tools_win.cards["adb"]
    assert adb.pill.text() == "an older copy runs"
    assert "Use exactly this copy" in adb.lines.text()
    assert "untick or clear it to run the newest" in adb.lines.text()


def test_why_the_newest_is_not_known_is_shown(tools_win):
    report = _report(state="unknown")
    report["scrcpy"]["latest"] = None
    report["scrcpy"]["latest_error"] = "api.github.com: HTTP 403 Forbidden"
    tools_win.show_report(report)
    assert "not known: api.github.com: HTTP 403 Forbidden" in tools_win.cards["scrcpy"].lines.text()


def test_nothing_is_offered_where_no_tool_can_be_downloaded(tools_win):
    tools_win.show_report(_report(downloadable=False, state="not-downloadable"))
    assert not tools_win.cards["adb"].button.isEnabled()


def _settle(qapp, win, timeout=10.0):
    import time

    end = time.monotonic() + timeout
    while (win.busy or win.updating) and time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.02)
    qapp.processEvents()


def test_an_update_shows_its_progress_and_the_real_error(qapp, tools_win, monkeypatch):
    from turboadb import toolsdl

    def update(tool, force=False, on_progress=None, **_kw):
        on_progress(40)
        if tool == "scrcpy":
            return {"tool": tool, "state": "failed", "updated": False,
                    "error": "github.com did not answer (HTTP 504), after 4 tries"}
        return {"tool": tool, "state": "updated", "updated": True, "before": "37.0.2",
                "after": "37.0.3", "path": "C:/t/adb.exe"}

    monkeypatch.setattr(toolsdl, "update_tool", update)
    monkeypatch.setattr(toolsdl, "record_update_results", lambda *a, **k: None)
    monkeypatch.setattr(toolsdl, "tools_report", lambda **k: _report(version="37.0.3",
                                                                    state="up-to-date"))
    tools_win.show_report(_report())
    tools_win.update_tools(["adb", "scrcpy"])
    _settle(qapp, tools_win)
    assert tools_win.logged[0] == "[OK] adb 37.0.2 -> 37.0.3 (C:/t/adb.exe)"
    assert "adb server keeps running" in tools_win.logged[1]
    assert tools_win.logged[2].startswith("[WARNING] scrcpy: not updated: github.com")
    error = tools_win.cards["scrcpy"].error
    assert not error.isHidden() and "HTTP 504" in error.text() and "still works" in error.text()
    assert tools_win.cards["adb"].error.isHidden() and tools_win.cards["adb"].bar.isHidden()
    assert tools_win.cards["adb"].pill.text() == "up to date" and not tools_win.busy


def test_the_automatic_update_is_turned_on_and_off_here(tools_win):
    from turboadb.gui import settings as settings_mod

    tools_win.auto.setChecked(False)
    assert settings_mod.get("auto_update_tools") is False
    tools_win.auto.setChecked(True)
    assert settings_mod.get("auto_update_tools") is True


def test_settings_tools_opens_the_window(qapp, monkeypatch):
    from turboadb.gui.settings_dialog import SettingsDialog

    dialog = SettingsDialog()
    try:
        assert dialog.btn_tools_window.text() == "adb & scrcpy (versions, updates)…"
        assert "kept up to date" in dialog.scrcpy_path.placeholderText()
        assert "auto_update_tools" not in dialog.changed_settings()
    finally:
        dialog.deleteLater()
