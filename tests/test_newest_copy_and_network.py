"""6.7.0: the newest copy of adb / scrcpy runs, also over a path set in
Settings; every screen start asks which scrcpy runs; scrcpy's newest release
is found also where GitHub's API is blocked or used up, and why it could not
be found is said; an embedded screen that stays black is started again once."""

import os
import socket
import time
import urllib.error

import pytest

from turboadb import netfetch, tools, toolsdl


@pytest.fixture
def pc(monkeypatch, tmp_path):
    """No tools anywhere but where a test puts them, and no Settings path."""
    home = tmp_path / "home"
    (home / ".turboadb").mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    for name in ("TURBOADB_ADB", "TURBOADB_SCRCPY", "TURBOADB_AUTO_FETCH"):
        monkeypatch.delenv(name, raising=False)
    packages = tmp_path / "Packages"
    packages.mkdir()
    monkeypatch.setattr(tools, "_winget_package_roots", lambda: [str(packages)])
    monkeypatch.setattr(tools, "_on_path", lambda _name: None)
    monkeypatch.setattr(tools, "_sdk_candidates", lambda _name: [])
    monkeypatch.setattr(tools, "_bundled_candidates", lambda _name: [])
    settings = {}
    monkeypatch.setattr(tools, "_gui_setting", lambda name: settings.get(f"{name}_path"))
    monkeypatch.setattr(tools, "_gui_pinned", lambda name: bool(settings.get(f"{name}_pinned")))
    monkeypatch.setattr(toolsdl, "scrcpy_download_supported", lambda: True)
    monkeypatch.setattr(toolsdl, "adb_download_supported", lambda: True)
    monkeypatch.setattr(tools, "_NOTES_LOGGED", set())
    toolsdl._LATEST_ERRORS.clear()
    tools.clear_tools_cache()
    yield settings
    tools.clear_tools_cache()
    toolsdl._LATEST_ERRORS.clear()


def _file(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return str(path)


def _releases(monkeypatch, by_text):
    """tool_version answers from the file's text."""
    def version(name, path, timeout=15.0):
        try:
            with open(path, encoding="utf-8") as fh:
                return by_text.get(fh.read())
        except OSError:
            return None

    monkeypatch.setattr(tools, "tool_version", version)
    monkeypatch.setattr(toolsdl, "tool_version", version)


def _own_scrcpy(text="own"):
    import pathlib

    return _file(pathlib.Path(toolsdl.scrcpy_dir()) / tools._exe("scrcpy"), text)


# ---- the newest copy runs, also over a Settings path ---------------------------
def test_an_update_takes_over_from_an_older_settings_copy(pc, monkeypatch, tmp_path, caplog):
    """The bench: Settings named scrcpy 4.1; TurboADB's own copy is 5.0.1."""
    import logging

    old = _file(tmp_path / "scrcpy-win64-v4.1" / tools._exe("scrcpy"), "4.1")
    own = _own_scrcpy("5.0.1")
    _releases(monkeypatch, {"4.1": "4.1", "5.0.1": "5.0.1"})
    pc["scrcpy_path"] = old
    with caplog.at_level(logging.WARNING, logger="turboadb.tools"):
        assert tools.find_scrcpy() == own
    where = tools.locate("scrcpy")
    assert where["source"] == "turboadb" and where["pinned"] is False
    assert "older than" in where["note"] and "Use exactly this copy" in where["note"]
    assert where["note"] in caplog.text
    # the GUI hands the Settings path on as an explicit one: still a choice
    assert tools.find_scrcpy(old) == own


def test_a_newer_settings_copy_runs_and_wins_a_tie(pc, monkeypatch, tmp_path):
    mine = _file(tmp_path / "mine" / tools._exe("scrcpy"), "mine")
    _own_scrcpy("own")
    pc["scrcpy_path"] = mine
    _releases(monkeypatch, {"mine": "5.0.1", "own": "4.1"})
    assert tools.find_scrcpy() == mine and tools.locate("scrcpy")["source"] == "setting"
    _releases(monkeypatch, {"mine": "5.0.1", "own": "5.0.1"})
    tools.clear_tools_cache()
    assert tools.find_scrcpy() == mine


def test_use_exactly_this_copy_runs_the_settings_one(pc, monkeypatch, tmp_path):
    old = _file(tmp_path / "old" / tools._exe("adb"), "old")
    import pathlib

    _file(pathlib.Path(toolsdl.adb_dir()) / tools._exe("adb"), "own")
    _releases(monkeypatch, {"old": "35.0.0", "own": "37.0.3"})
    pc["adb_path"], pc["adb_pinned"] = old, True
    assert tools.find_adb() == old
    where = tools.locate("adb")
    assert where["source"] == "setting" and where["pinned"] is True and not where["note"]
    assert toolsdl._pinned("adb") == old  # the automatic update leaves it alone


def test_a_plain_settings_path_does_not_stop_the_automatic_update(pc, monkeypatch, tmp_path):
    mine = _file(tmp_path / "mine" / tools._exe("scrcpy"), "mine")
    _releases(monkeypatch, {"mine": "5.0.1"})
    pc["scrcpy_path"] = mine
    assert toolsdl._pinned("scrcpy") is None


def test_an_environment_path_still_runs_as_it_is(pc, monkeypatch, tmp_path):
    env = _file(tmp_path / "env" / tools._exe("scrcpy"), "env")
    _own_scrcpy("own")
    _releases(monkeypatch, {"env": "3.0", "own": "5.0.1"})
    monkeypatch.setenv("TURBOADB_SCRCPY", env)
    assert tools.find_scrcpy() == env
    assert tools.locate("scrcpy")["pinned"] is True


def test_a_copy_installed_meanwhile_is_used_without_a_restart(pc, monkeypatch, tmp_path):
    mine = _file(tmp_path / "mine" / tools._exe("scrcpy"), "mine")
    _releases(monkeypatch, {"mine": "4.1", "own": "5.0.1"})
    pc["scrcpy_path"] = mine
    assert tools.find_scrcpy() == mine
    own = _own_scrcpy("own")  # another process updated TurboADB's copy
    monkeypatch.setattr(tools, "_CHOICE_TTL_S", 0.0)
    assert tools.find_scrcpy() == own


def test_gui_adb_path_follows_the_same_rule(pc, monkeypatch, tmp_path):
    from turboadb.gui import adb_path as adb_path_mod

    old = _file(tmp_path / "old" / tools._exe("adb"), "old")
    import pathlib

    own = _file(pathlib.Path(toolsdl.adb_dir()) / tools._exe("adb"), "own")
    _releases(monkeypatch, {"old": "35.0.0", "own": "37.0.3"})
    pc["adb_path"] = old
    monkeypatch.setattr(adb_path_mod.settings_mod, "get",
                        lambda key, default=None: old if key == "adb_path" else default)
    assert adb_path_mod.gui_adb_path() == own


# ---- every screen start asks which scrcpy runs -----------------------------------
def test_a_device_tab_keeps_no_scrcpy_path_of_its_own(qapp):
    from turboadb.gui import settings as settings_mod
    from turboadb.gui.device_tab import config_from_session

    settings_mod.update({"scrcpy_path": "C:/somewhere/scrcpy.exe"})
    try:
        cfg = config_from_session({"type": "usb", "serial": "abc", "name": "x"})
        assert cfg.scrcpy_path is None  # find_scrcpy reads Settings at each start
    finally:
        settings_mod.update({"scrcpy_path": ""})


def test_settings_saves_use_exactly_this_copy_off_by_default(qapp, tmp_path, monkeypatch):
    from turboadb.gui import settings
    from turboadb.gui.settings_dialog import SettingsDialog

    monkeypatch.setattr(settings, "_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "_FILE", str(tmp_path / "settings.json"))
    monkeypatch.setattr(settings, "_cache", None)
    # a path saved by an older TurboADB has no pin: it is not pinned
    assert settings.DEFAULTS["scrcpy_path_pinned"] is False
    assert settings.DEFAULTS["adb_path_pinned"] is False
    dlg = SettingsDialog()
    try:
        assert not dlg.scrcpy_path_pinned.isChecked() and not dlg.adb_path_pinned.isChecked()
        assert dlg.changed_settings() == {}
        dlg.scrcpy_path.setText("C:/tools/scrcpy.exe")
        dlg.scrcpy_path_pinned.setChecked(True)
        assert dlg.changed_settings() == {"scrcpy_path": "C:/tools/scrcpy.exe",
                                          "scrcpy_path_pinned": True}
        dlg.accept()
    finally:
        dlg.deleteLater()
    assert settings.get("scrcpy_path_pinned") is True
    assert tools._gui_pinned("scrcpy") is True and tools._gui_pinned("adb") is False


def test_after_a_tool_path_change_the_copy_that_runs_is_logged(qapp, pc, monkeypatch, tmp_path):
    import turboadb.gui.main_window as mw

    old = _file(tmp_path / "old" / tools._exe("scrcpy"), "old")
    own = _own_scrcpy("own")
    _releases(monkeypatch, {"old": "4.1", "own": "5.0.1"})
    pc["scrcpy_path"] = old

    class Window:
        _log_tool_choice = mw.MainWindow._log_tool_choice

        def __init__(self):
            self.logged = []

        def _log(self, text):
            self.logged.append(text)

    window = Window()
    window._log_tool_choice("scrcpy", "from the next screen start")
    assert window.logged[0] == (f"[INFO] scrcpy 5.0.1 ({own}, TurboADB's tools folder) runs "
                                "from the next screen start")
    assert "older than" in window.logged[1]
    pc["scrcpy_pinned"] = True
    window.logged.clear()
    window._log_tool_choice("scrcpy", "from the next screen start")
    assert window.logged == [f"[INFO] scrcpy 4.1 ({old}, Settings > Tools path, used exactly) "
                             "runs from the next screen start"]


def test_why_google_s_list_could_not_be_read_reaches_the_adb_update(pc, monkeypatch, tmp_path):
    import pathlib

    _file(pathlib.Path(toolsdl.adb_dir()) / tools._exe("adb"), "own")
    _releases(monkeypatch, {"own": "37.0.2"})

    def offline(_request, timeout=None):
        raise urllib.error.URLError(socket.gaierror(11001, "no name"))

    monkeypatch.setattr(toolsdl.urllib.request, "urlopen", offline)
    result = toolsdl.update_tool("adb")
    assert result["state"] == "unknown"
    assert "dl.google.com could not be looked up" in result["error"]
    assert toolsdl.latest_error("adb") and "dl.google.com" in toolsdl.latest_error("adb")


def test_a_changed_tool_path_is_named_in_the_log(qapp):
    from turboadb.gui.main_window import _describe_settings

    assert _describe_settings({"scrcpy_path": "C:/x/scrcpy.exe"}) == "scrcpy path"
    assert _describe_settings({"scrcpy_path_pinned": True}) == "scrcpy: use exactly this copy"
    assert _describe_settings({"scrcpy_max_size": 1920}) == "screen options"


# ---- the network: why, and the other ways ----------------------------------------
def _http_error(url, code, headers=None):
    return urllib.error.HTTPError(url, code, "x", headers or {}, None)


def test_github_s_limit_is_said_with_when_it_resets():
    reset = time.time() + 600
    exc = _http_error(toolsdl.SCRCPY_RELEASES_API, 403,
                      {"X-RateLimit-Remaining": "0", "X-RateLimit-Limit": "60",
                       "X-RateLimit-Reset": str(int(reset))})
    text = netfetch.describe_error(exc, toolsdl.SCRCPY_RELEASES_API)
    assert text.startswith("api.github.com: GitHub's limit for unsigned requests")
    assert time.strftime("%H:%M", time.localtime(int(reset))) in text
    assert "sign-in (HTTP 407)" in netfetch.describe_error(_http_error("https://x/", 407), "https://x/")
    dns = urllib.error.URLError(socket.gaierror(11001, "x"))
    assert "could not be looked up" in netfetch.describe_error(dns, "https://api.github.com/")


class _Resp:
    def __init__(self, body=b"", headers=None, status=200, url=""):
        self._body, self.headers, self.status, self._url = body, headers or {}, status, url

    def read(self, *_size):
        body, self._body = self._body, b""
        return body

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def _web(monkeypatch, answers):
    """netfetch._open answers by URL: an exception to raise, or a _Resp."""
    asked = []

    def opened(req, timeout, follow):
        asked.append((req.full_url, follow))
        answer = answers.get(req.full_url)
        if answer is None:
            raise urllib.error.URLError(socket.gaierror(11001, "not in this test"))
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(netfetch, "_open", opened)
    return asked


def test_the_release_page_answers_when_github_s_api_is_used_up(pc, monkeypatch):
    api = toolsdl.SCRCPY_RELEASES_API
    used_up = _http_error(api, 403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Limit": "60",
                                     "X-RateLimit-Reset": str(int(time.time() + 900))})
    moved = _http_error(toolsdl.SCRCPY_LATEST_PAGE, 302, {
        "Location": "https://github.com/Genymobile/scrcpy/releases/tag/v5.0.1"})
    asked = _web(monkeypatch, {api: used_up, toolsdl.SCRCPY_LATEST_PAGE: moved})
    assert toolsdl.latest_scrcpy_version() == "5.0.1"
    url, name, sums = toolsdl._scrcpy_assets()
    assert url == ("https://github.com/Genymobile/scrcpy/releases/download/v5.0.1/"
                   "scrcpy-win64-v5.0.1.zip") and name == "scrcpy-win64-v5.0.1.zip"
    assert sums.endswith("/download/v5.0.1/SHA256SUMS.txt")
    # GitHub said when its limit resets: the API is not asked again before that
    before = sum(1 for u, _f in asked if u == api)
    toolsdl.latest_scrcpy_version()
    assert sum(1 for u, _f in asked if u == api) == before


def test_why_neither_way_answered_reaches_the_update_result(pc, monkeypatch):
    own = _own_scrcpy("own")
    _releases(monkeypatch, {"own": "4.1"})
    _web(monkeypatch, {
        toolsdl.SCRCPY_RELEASES_API: _http_error(toolsdl.SCRCPY_RELEASES_API, 407),
        toolsdl.SCRCPY_LATEST_PAGE: _http_error(toolsdl.SCRCPY_LATEST_PAGE, 407),
    })
    result = toolsdl.update_tool("scrcpy")
    assert result["state"] == "unknown" and result["path"] == own
    assert "could not reach scrcpy's GitHub releases" in result["error"]
    assert "the proxy asks for a sign-in (HTTP 407)" in result["error"]
    assert result["error"].endswith("nothing was changed")
    report = toolsdl.tools_report(check=True)
    assert "HTTP 407" in report["scrcpy"]["latest_error"]
    assert "HTTP 407" in report["scrcpy"]["error"]  # (the field a program reads)


def test_the_windows_network_settings_are_tried_when_python_gets_no_answer(monkeypatch):
    _web(monkeypatch, {})  # Python's client: no name lookup
    tried = []

    def system(url, dest=None, **kwargs):
        tried.append(url)
        return netfetch.Response(200, url, {}, b"through windows", via="windows")

    monkeypatch.setattr(netfetch, "system_fetch_supported", lambda: True)
    monkeypatch.setattr(netfetch, "system_fetch", system)
    resp = netfetch.fetch("https://github.com/x")
    assert resp.body == b"through windows" and resp.via == "windows"
    assert tried == ["https://github.com/x"]


def test_a_server_s_own_answer_is_not_asked_again_through_windows(monkeypatch):
    _web(monkeypatch, {"https://github.com/missing": _http_error("https://github.com/missing", 404,
                                                                 {"X-RateLimit-Limit": "60"})})
    monkeypatch.setattr(netfetch, "system_fetch_supported", lambda: True)
    monkeypatch.setattr(netfetch, "system_fetch",
                        lambda *a, **k: pytest.fail("asked again through Windows"))
    with pytest.raises(netfetch.FetchError) as caught:
        netfetch.fetch("https://github.com/missing")
    assert caught.value.status == 404


def test_both_reasons_are_said_when_neither_way_answers(monkeypatch):
    _web(monkeypatch, {})

    def system(url, dest=None, **kwargs):
        raise netfetch.FetchError("github.com: the remote name could not be resolved")

    monkeypatch.setattr(netfetch, "system_fetch_supported", lambda: True)
    monkeypatch.setattr(netfetch, "system_fetch", system)
    with pytest.raises(netfetch.FetchError) as caught:
        netfetch.fetch("https://github.com/x")
    text = str(caught.value)
    assert "github.com could not be looked up" in text
    assert "through the Windows network settings: github.com: the remote name" in text


def test_a_download_python_cannot_reach_goes_through_windows(monkeypatch, tmp_path):
    def offline(_request, timeout=None):
        raise urllib.error.URLError(socket.gaierror(11001, "no name"))

    monkeypatch.setattr(toolsdl.urllib.request, "urlopen", offline)
    monkeypatch.setattr(netfetch, "system_fetch_supported", lambda: True)

    def system(url, dest=None, **kwargs):
        with open(dest, "wb") as fh:
            fh.write(b"zip")
        return netfetch.Response(200, url, {}, via="windows")

    monkeypatch.setattr(netfetch, "system_fetch", system)
    dest = tmp_path / "f.zip"
    toolsdl._download("https://github.com/x/f.zip", str(dest))
    assert dest.read_bytes() == b"zip"


def test_the_powershell_script_takes_its_url_from_the_environment():
    """Nothing is put into the script text (no quoting to get wrong)."""
    assert "$env:TURBOADB_FETCH_URL" in netfetch._PS_SCRIPT
    assert "GetSystemWebProxy" in netfetch._PS_SCRIPT
    assert "DefaultCredentials" in netfetch._PS_SCRIPT


# ---- an embedded screen that stays black -----------------------------------------
class _Session:
    def __init__(self, log_path):
        self.log_path = log_path
        self.running = True

    def read_log(self):
        with open(self.log_path, encoding="utf-8") as fh:
            return fh.read()


def test_a_black_embedded_screen_is_started_again_once(qapp, monkeypatch, tmp_path):

    from turboadb.gui.mirror_panel import MirrorPanel

    class Handler:
        serial = "abc"
        adb_path = "adb"

    class Dispatcher:
        def submit(self, fn, *, on_done=None, on_fail=None, priority=10):
            return True

        def stop(self):
            pass

    home = tmp_path / "home"
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    log = tmp_path / "scrcpy.log"
    log.write_text("[server] INFO: Device: [x] y (Android 16)\nINFO: Renderer: direct3d\n",
                   encoding="utf-8")
    panel = MirrorPanel(Handler(), {"name": "hu"}, automotive=True, dispatcher=Dispatcher())
    try:
        lines, retried, stopped = [], [], []
        panel.log.connect(lines.append)
        monkeypatch.setattr(panel, "_schedule_retry", lambda delay, fn: retried.append(delay))
        monkeypatch.setattr(panel, "_stop_scrcpy_async", lambda *a: stopped.append(a))
        monkeypatch.setattr(panel, "_release_viewer", lambda: None)

        def started(seconds_ago):
            panel._scrcpy = _Session(str(log))
            panel._embed_on, panel._child_hwnd = True, 1234
            panel._video_reported, panel._no_picture_asked = False, False
            panel._start_t = time.time() - seconds_ago

        started(3)
        assert not panel._picture_overdue()  # too early to tell
        started(12)
        assert panel._picture_overdue()
        panel._no_picture_after_embed()
        assert retried == [300] and len(stopped) == 1 and panel._scrcpy is None
        kept = list((home / ".turboadb" / "logs").glob("scrcpy-no-picture-*.log"))
        assert len(kept) == 1 and "Device:" in kept[0].read_text(encoding="utf-8")
        assert any("starting it again once" in line and str(kept[0]) in line for line in lines)

        started(12)  # the restart: still black
        assert panel._picture_overdue()
        panel._no_picture_after_embed()
        assert retried == [300]  # once only
        assert any("still no picture" in line for line in lines)
        assert not panel._picture_overdue()  # said once

        log.write_text(log.read_text(encoding="utf-8") + "INFO: Texture: 7680x1260\n",
                       encoding="utf-8")
        started(12)
        assert not panel._picture_overdue()  # a picture: nothing to do
        assert panel._no_picture_retried is False

        # a screen that ends by itself (the device went away): its log is kept
        lines.clear()
        panel._became_ready, panel._embed_on, panel._child_hwnd = True, False, None
        panel._scrcpy.running = False
        panel._start_t = time.time() - 60
        panel._check_alive()
        kept = sorted((home / ".turboadb" / "logs").glob("scrcpy-ended-*.log"))
        assert len(kept) == 1 and "Texture" in kept[0].read_text(encoding="utf-8")
        assert any(line.startswith("[OK] mirror ended (scrcpy's log: ") for line in lines)
    finally:
        panel._scrcpy = None
        panel.close_panel()
        panel.close()


def test_no_test_runs_an_adb_of_this_pc():
    """The suite's guard (conftest): an adb outside the test's own folders never
    runs, for anything but "version" (any other command starts a server)."""
    import subprocess

    outside = r"C:\Windows\adb.exe" if os.name == "nt" else "/usr/bin/adb"
    with pytest.raises(OSError, match="a test tried to run this PC's adb"):
        subprocess.run([outside, "devices"], capture_output=True)
    with pytest.raises(OSError, match="a test tried to run this PC's adb"):
        subprocess.run(["adb", "start-server"], capture_output=True)


def test_only_the_newest_scrcpy_logs_are_kept(monkeypatch, tmp_path):
    pytest.importorskip("PyQt5")  # (CI's first job installs no GUI)
    from turboadb.gui import mirror_panel as mp

    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    log = tmp_path / "s.log"
    log.write_text("x", encoding="utf-8")
    folder = tmp_path / ".turboadb" / "logs"
    folder.mkdir(parents=True)
    for index in range(mp.KEPT_SCRCPY_LOGS + 3):
        old = folder / f"scrcpy-old-{index}.log"
        old.write_text("old", encoding="utf-8")
        stamp = time.time() - 1000 + index
        os.utime(old, (stamp, stamp))
    (folder / "other.txt").write_text("not ours", encoding="utf-8")
    kept = mp.keep_scrcpy_log(_Session(str(log)), "ended")
    names = sorted(p.name for p in folder.iterdir())
    assert len([n for n in names if n.startswith("scrcpy-")]) == mp.KEPT_SCRCPY_LOGS
    assert "other.txt" in names and kept and kept.endswith(".log")
    assert "scrcpy-old-0.log" not in names  # the oldest went
