"""6.6.0: TurboADB runs the newest copy of adb / scrcpy it has, keeps it at the
publisher's newest release by itself (once a day), and never silently falls
back to a copy it does not keep up to date."""

import json
import logging
import os
import subprocess
import sys
import time

import pytest

from turboadb import tools, toolsdl

_ADB_PACKAGE = "Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe"
_SCRCPY_PACKAGE = "Genymobile.scrcpy_Microsoft.Winget.Source_8wekyb3d8bbwe"


@pytest.fixture
def pc(monkeypatch, tmp_path):
    """A PC with an empty profile and no tools anywhere but where a test puts them."""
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
    monkeypatch.setattr(tools, "_gui_setting", lambda _name: None)
    monkeypatch.setattr(toolsdl, "adb_download_supported", lambda: True)
    monkeypatch.setattr(toolsdl, "scrcpy_download_supported", lambda: True)
    tools.clear_tools_cache()
    yield packages
    tools.clear_tools_cache()


def _file(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return str(path)


def _winget_adb(packages):
    return _file(packages / _ADB_PACKAGE / "platform-tools" / tools._exe("adb"), "winget")


def _cache_adb():
    return _file(__import__("pathlib").Path(toolsdl.adb_dir()) / tools._exe("adb"), "cache")


def _releases(monkeypatch, by_text):
    """tool_version answers from the file's text: {"winget": "37.0.2", …}."""
    asked = []

    def version(name, path, timeout=15.0):
        asked.append(path)
        try:
            with open(path, encoding="utf-8") as fh:
                return by_text.get(fh.read())
        except OSError:
            return None

    monkeypatch.setattr(tools, "tool_version", version)
    monkeypatch.setattr(toolsdl, "tool_version", version)
    return asked


# ---- which copy runs -----------------------------------------------------------
def test_the_newer_of_winget_s_and_turboadb_s_copy_runs(pc, monkeypatch):
    winget, cache = _winget_adb(pc), _cache_adb()
    _releases(monkeypatch, {"winget": "37.0.2", "cache": "37.0.3"})
    assert tools.find_adb() == cache
    assert toolsdl.managed_adb() == cache
    assert tools.locate("adb")["source"] == "turboadb"
    _releases(monkeypatch, {"winget": "37.0.4", "cache": "37.0.3"})
    tools.clear_tools_cache()
    assert tools.find_adb() == winget
    assert tools.locate("adb")["source"] == "winget"


def test_the_same_release_keeps_winget_s_copy(pc, monkeypatch):
    winget, _cache = _winget_adb(pc), _cache_adb()
    _releases(monkeypatch, {"winget": "37.0.3", "cache": "37.0.3"})
    assert tools.find_adb() == winget


def test_one_copy_is_used_without_running_it(pc, monkeypatch):
    winget = _winget_adb(pc)
    asked = _releases(monkeypatch, {"winget": "37.0.2"})
    assert tools.find_adb() == winget
    assert asked == []  # nothing to compare: no adb was started for it


def test_a_copy_turboadb_does_not_keep_up_is_never_used_silently(pc, monkeypatch, tmp_path, caplog):
    system = _file(tmp_path / "system" / tools._exe("scrcpy"))
    monkeypatch.setattr(tools, "_on_path", lambda name: system if name == "scrcpy" else None)
    monkeypatch.setattr(tools, "_FALLBACK_LOGGED", set())
    with caplog.at_level(logging.WARNING, logger="turboadb.tools"):
        assert tools.find_scrcpy() == system
        tools.clear_tools_cache()
        tools.find_scrcpy()
    said = [r.getMessage() for r in caplog.records if "no scrcpy of its own" in r.getMessage()]
    assert len(said) == 1 and system in said[0] and "PATH" in said[0]
    assert tools.locate("scrcpy")["source"] == "path"


def test_every_copy_is_listed_for_the_report(pc, monkeypatch, tmp_path):
    winget = _winget_adb(pc)
    cache = _cache_adb()
    system = _file(tmp_path / "system" / tools._exe("adb"))
    monkeypatch.setattr(tools, "_on_path", lambda name: system)
    copies = tools.all_copies("adb")
    assert copies[:2] == [(winget, "winget"), (cache, "turboadb")]
    assert (system, "path") in copies


def test_a_release_is_read_from_the_executable_once(tmp_path, monkeypatch):
    from fakescrcpy import FakeScrcpy

    fake = FakeScrcpy(tmp_path, monkeypatch).play({"version": "5.1.2"})
    assert tools.tool_version("scrcpy", fake.path) == "5.1.2"
    monkeypatch.setattr(tools.subprocess, "run", lambda *a, **k: pytest.fail("asked again"))
    assert tools.tool_version("scrcpy", fake.path) == "5.1.2"


# ---- one update ----------------------------------------------------------------
@pytest.fixture
def downloads(pc, monkeypatch):
    """The publisher's downloads, recorded instead of made."""
    made = []

    def adb(existing, on_progress, stop_if_in_use):
        made.append(("adb", existing, stop_if_in_use))
        return _cache_adb()

    def scrcpy(existing, on_progress, stop_if_in_use):
        made.append(("scrcpy", existing, stop_if_in_use))
        return _file(__import__("pathlib").Path(toolsdl.scrcpy_dir()) / tools._exe("scrcpy"), "new")

    monkeypatch.setattr(toolsdl, "_download_adb_live", adb)
    monkeypatch.setattr(toolsdl, "_download_scrcpy_live", scrcpy)
    monkeypatch.setattr(toolsdl, "_kill_adb_server", lambda *a, **k: pytest.fail("server stopped"))
    return made


def test_an_update_installs_the_newer_release_without_stopping_the_server(pc, monkeypatch, downloads):
    _winget_adb(pc)
    _releases(monkeypatch, {"winget": "37.0.2", "cache": "37.0.3"})
    result = toolsdl.update_tool("adb", latest="37.0.3")
    assert result["state"] == "updated" and result["updated"]
    assert (result["before"], result["after"]) == ("37.0.2", "37.0.3")
    assert result["path"] == result["installed"] == os.path.join(toolsdl.adb_dir(), tools._exe("adb"))
    assert downloads == [("adb", os.path.join(str(pc), _ADB_PACKAGE, "platform-tools",
                                              tools._exe("adb")), False)]


def test_the_newest_release_is_left_alone(pc, monkeypatch, downloads):
    _winget_adb(pc)
    _releases(monkeypatch, {"winget": "37.0.3"})
    assert toolsdl.update_tool("adb", latest="37.0.3")["state"] == "up-to-date"
    assert toolsdl.update_tool("adb", latest="37.0.1")["state"] == "up-to-date"  # never back
    assert downloads == []


def test_a_release_that_cannot_be_read_changes_nothing(pc, monkeypatch, downloads):
    _winget_adb(pc)
    _releases(monkeypatch, {"winget": "37.0.2"})
    monkeypatch.setattr(toolsdl, "latest_adb_version", lambda: None)
    result = toolsdl.update_tool("adb")
    assert result["state"] == "unknown" and "nothing was changed" in result["error"]
    assert downloads == []


def test_a_missing_tool_is_installed_even_unread(pc, monkeypatch, downloads):
    monkeypatch.setattr(toolsdl, "latest_scrcpy_version", lambda: None)
    _releases(monkeypatch, {"new": "5.0.1"})
    assert toolsdl.update_tool("scrcpy")["state"] == "updated"
    assert downloads and downloads[0][0] == "scrcpy"


def test_the_automatic_update_leaves_a_path_set_on_purpose(pc, monkeypatch, downloads, tmp_path):
    chosen = _file(tmp_path / "mine" / tools._exe("scrcpy"))
    monkeypatch.setenv("TURBOADB_SCRCPY", chosen)
    result = toolsdl.update_tool("scrcpy", latest="9.9", automatic=True)
    assert result["state"] == "pinned" and result["pinned"] == chosen
    assert downloads == []


def test_another_process_updating_is_not_waited_for_automatically(pc, monkeypatch, downloads):
    _releases(monkeypatch, {})
    with toolsdl._update_lock(0):
        result = toolsdl.update_tool("adb", latest="37.0.3", automatic=True)
    assert result["state"] == "busy" and downloads == []


def test_a_failed_download_keeps_the_working_copy_and_says_why(pc, monkeypatch):
    winget = _winget_adb(pc)
    _releases(monkeypatch, {"winget": "37.0.2"})

    def offline(*_a, **_k):
        raise toolsdl.ServerDidNotAnswer("dl.google.com did not answer")

    monkeypatch.setattr(toolsdl, "_download_adb_live", offline)
    result = toolsdl.update_tool("adb", latest="37.0.3")
    assert result["state"] == "failed" and "did not answer" in result["error"]
    assert tools.find_adb() == winget


@pytest.mark.skipif(os.name != "nt", reason="Windows' rule for running programs")
def test_a_folder_is_swapped_while_a_program_in_it_runs(tmp_path, monkeypatch):
    """What lets an update leave the adb server (and a scrcpy) running: the
    folder of a running program is moved aside, and the new one moved in."""
    from fakescrcpy import FakeScrcpy

    fake = FakeScrcpy(tmp_path / "old", monkeypatch).play({"run": 20})
    running = subprocess.Popen([fake.path, "--no-window"], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, creationflags=0x08000000)
    try:
        dest = os.path.dirname(fake.path)
        new = tmp_path / "new"
        new.mkdir()
        (new / "scrcpy.exe").write_text("new")
        time.sleep(0.5)
        toolsdl._swap_dir(str(new), dest)
        with open(os.path.join(dest, "scrcpy.exe"), encoding="utf-8") as fh:
            assert fh.read() == "new"
        assert running.poll() is None  # still running, from the old copy
    finally:
        from turboadb.proctree import stop_process

        stop_process(running, grace=0, tree=True)


# ---- the automatic update ------------------------------------------------------
@pytest.fixture
def updates(pc, monkeypatch):
    calls = []

    def update(tool, **kw):
        calls.append((tool, kw.get("automatic")))
        return {"tool": tool, "state": "up-to-date", "updated": False, "before": "1",
                "after": None, "latest": "1", "path": "p", "error": None}

    monkeypatch.setattr(toolsdl, "update_tool", update)
    return calls


def test_the_automatic_update_runs_once_a_day(updates):
    first = toolsdl.auto_update()
    assert first["ran"] and updates == [("adb", True), ("scrcpy", True)]
    assert toolsdl.read_update_state()["checked_at"] > time.time() - 60
    again = toolsdl.auto_update()
    assert again == dict(again, ran=False, reason="not-due") and len(updates) == 2
    assert again["next_check"] == pytest.approx(time.time() + toolsdl.AUTO_UPDATE_INTERVAL_S, abs=60)


def test_a_failed_check_is_tried_again_an_hour_later(updates, monkeypatch):
    monkeypatch.setattr(toolsdl, "update_tool", lambda tool, **kw: {
        "tool": tool, "state": "unknown", "updated": False, "error": "offline"})
    toolsdl.auto_update()
    assert toolsdl.next_update_check() == pytest.approx(time.time() + 3600, abs=60)


def test_the_automatic_update_can_be_turned_off(updates, monkeypatch):
    monkeypatch.setenv("TURBOADB_AUTO_FETCH", "0")
    assert toolsdl.auto_update() == dict(toolsdl.auto_update(), ran=False, reason="off")
    monkeypatch.delenv("TURBOADB_AUTO_FETCH")
    from turboadb.gui import settings as settings_mod

    monkeypatch.setattr(settings_mod, "get", lambda key, default=None: (
        False if key == "auto_update_tools" else default))
    res = toolsdl.auto_update()
    assert not res["ran"] and res["why"] == "Settings > Tools" and updates == []


def test_a_check_alone_never_counts_as_the_daily_update(pc):
    toolsdl.record_update_results({"adb": {"tool": "adb", "state": "update-available",
                                           "latest": "37.0.3"}}, full=False)
    state = toolsdl.read_update_state()
    assert "checked_at" not in state and state["results"]["adb"]["latest"] == "37.0.3"
    assert toolsdl.update_due()


def test_an_update_status_report_never_starts_a_server(pc, monkeypatch):
    _winget_adb(pc)
    _releases(monkeypatch, {"winget": "37.0.2"})
    os.makedirs(toolsdl.tools_dir(), exist_ok=True)
    with open(os.path.join(toolsdl.tools_dir(), ".update-check.json"), "w") as fh:
        json.dump({"checked_at": time.time(), "results": {"adb": {"latest": "37.0.3"}}}, fh)
    monkeypatch.setattr(toolsdl.subprocess, "Popen", lambda *a, **k: pytest.fail("started"))
    report = toolsdl.tools_report()
    assert report["adb"]["state"] == "update-available"
    assert report["adb"]["version"] == "37.0.2" and report["adb"]["latest"] == "37.0.3"
    assert report["scrcpy"]["state"] == "not-found"
    assert report["adb_server"]["running"] is False
    assert report["tools"] == [report["adb"], report["scrcpy"]]
    assert report["adb"]["name"] == "adb" and report["adb"]["copies"][0]["in_use"]
    assert report["turboadb"]["version"] == __import__("turboadb").__version__


def test_the_cli_waits_for_no_update_when_it_is_off(monkeypatch, capsys):
    """conftest turns automatic downloads off for every test: the commands
    that start scrcpy then do not reach the network."""
    from turboadb import cli

    monkeypatch.setattr(toolsdl, "update_tool", lambda *a, **k: pytest.fail("updated"))
    cli._auto_update_tools()
    assert capsys.readouterr().err == ""


def test_python_never_imports_the_gui_for_the_tools_report():
    code = ("import sys, turboadb.toolsdl as t; t.auto_update_enabled(); "
            "print('PyQt5' in sys.modules)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env=dict(os.environ, PYTHONPATH=os.path.dirname(os.path.dirname(
                              os.path.abspath(__file__)))))
    assert done.stdout.strip() == "False", done.stderr
