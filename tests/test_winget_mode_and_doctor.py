"""6.7.0: adb and scrcpy are also updated through winget (when the copy that
runs is winget's, or Google / GitHub can't be reached), and ``turboadb tools
doctor`` says why Google or GitHub can or cannot be reached.  No test runs
winget or reaches the network: winget, its answers and every probe are fakes."""

import json
import time

import pytest

from turboadb import cli, netdoctor, tools, toolsdl


@pytest.fixture
def pc(monkeypatch, tmp_path):
    home = tmp_path / "home"
    (home / ".turboadb").mkdir(parents=True)
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))
    for name in ("TURBOADB_ADB", "TURBOADB_SCRCPY", "TURBOADB_AUTO_FETCH"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(tools, "_gui_setting", lambda name: None)
    monkeypatch.setattr(tools, "_on_path", lambda _name: None)
    monkeypatch.setattr(tools, "_sdk_candidates", lambda _name: [])
    monkeypatch.setattr(tools, "_bundled_candidates", lambda _name: [])
    monkeypatch.setattr(toolsdl, "scrcpy_download_supported", lambda: True)
    monkeypatch.setattr(toolsdl, "adb_download_supported", lambda: True)
    toolsdl._LATEST_ERRORS.clear()
    tools.clear_tools_cache()
    yield tmp_path
    tools.clear_tools_cache()
    toolsdl._LATEST_ERRORS.clear()


class Winget:
    """A winget that is never run: its copy of scrcpy is a file of ours."""

    def __init__(self, monkeypatch, tmp_path, *, installed="4.1", newest="5.0.1", install_ok=True):
        self.copy = tmp_path / "winget" / "scrcpy-win64" / tools._exe("scrcpy")
        self.copy.parent.mkdir(parents=True)
        self.copy.write_text(installed)
        self.newest, self.install_ok, self.ran = newest, install_ok, []
        monkeypatch.setattr(toolsdl, "winget_exe", lambda: "C:/fake/winget.exe")
        monkeypatch.setattr(toolsdl, "winget_copy", lambda tool: str(self.copy) if tool == "scrcpy" else None)
        monkeypatch.setattr(tools, "winget_copy", lambda tool: str(self.copy) if tool == "scrcpy" else None)
        monkeypatch.setattr(toolsdl, "winget_show",
                            lambda tool, accept_source=True: (self.newest, None) if self.newest
                            else (None, "winget show: no version (0x8A150014)"))
        monkeypatch.setattr(toolsdl, "_install_with_winget", self.install)
        monkeypatch.setattr(toolsdl, "_run_winget", self.run)
        monkeypatch.setattr(toolsdl, "_server_runs_from", lambda folder: False)

    def install(self, tool, existing, *, force=False, on_progress=None):
        self.ran.append(("asked", tool))
        if not self.install_ok:
            raise toolsdl.ADBError("winget could not update scrcpy: the installer failed")
        self.copy.write_text(self.newest)
        return str(self.copy)

    def run(self, cmd, on_progress=None, timeout=0):
        self.ran.append(("automatic", list(cmd)))
        if not self.install_ok:
            return 0x8A15010D, ["The package agreements were not accepted"]
        self.copy.write_text(self.newest)
        return 0, ["Successfully installed"]


def _releases(monkeypatch):
    def version(name, path, timeout=15.0):
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read() or None
        except OSError:
            return None

    monkeypatch.setattr(tools, "tool_version", version)
    monkeypatch.setattr(toolsdl, "tool_version", version)


def _github_says(monkeypatch, version=None, why="api.github.com: HTTP 403 rate limit"):
    def latest():
        if version is None:
            toolsdl._LATEST_ERRORS["scrcpy"] = why
        return version

    monkeypatch.setattr(toolsdl, "latest_scrcpy_version", latest)


def _no_github_download(monkeypatch):
    monkeypatch.setattr(toolsdl, "_download_scrcpy_live",
                        lambda *a, **k: pytest.fail("downloaded from GitHub"))


# ---- winget mode -----------------------------------------------------------------
def test_github_unreachable_updates_through_winget(pc, monkeypatch):
    winget = Winget(monkeypatch, pc)
    _releases(monkeypatch)
    _github_says(monkeypatch, None)
    _no_github_download(monkeypatch)
    result = toolsdl.update_tool("scrcpy")
    assert result["state"] == "updated" and result["via"] == "winget"
    assert result["before"] == "4.1" and result["after"] == "5.0.1"
    assert result["latest_by_source"] == {"github": None, "winget": "5.0.1"}
    assert result["source_errors"]["github"] == "api.github.com: HTTP 403 rate limit"
    assert result["note"] == "GitHub: api.github.com: HTTP 403 rate limit - updated through winget"
    assert winget.ran == [("asked", "scrcpy")]  # the asked-for update: winget's own install


def test_the_automatic_update_accepts_no_agreement(pc, monkeypatch):
    winget = Winget(monkeypatch, pc)
    _releases(monkeypatch)
    _github_says(monkeypatch, None)
    shown = []
    monkeypatch.setattr(toolsdl, "winget_show",
                        lambda tool, accept_source=True: shown.append(accept_source) or ("5.0.1", None))
    result = toolsdl.update_tool("scrcpy", automatic=True)
    assert result["state"] == "updated" and result["via"] == "winget"
    kind, cmd = winget.ran[0]
    assert kind == "automatic" and "install" in cmd and "--silent" in cmd
    assert not any("accept" in part for part in cmd)
    assert shown == [False]


def test_the_automatic_update_never_stops_the_adb_server_for_winget(pc, monkeypatch):
    winget = Winget(monkeypatch, pc)
    _releases(monkeypatch)
    _github_says(monkeypatch, None)
    monkeypatch.setattr(toolsdl, "_server_runs_from", lambda folder: True)
    result = toolsdl.update_tool("scrcpy", automatic=True)
    assert result["state"] == "failed" and winget.ran == []
    assert "the adb server runs from winget's copy" in result["error"]


def test_a_winget_copy_in_use_is_updated_by_winget(pc, monkeypatch):
    """The copy that runs came from winget and winget has the newest too."""
    winget = Winget(monkeypatch, pc)
    _releases(monkeypatch)
    _github_says(monkeypatch, "5.0.1")
    _no_github_download(monkeypatch)
    assert tools.locate("scrcpy")["source"] == "winget"
    result = toolsdl.update_tool("scrcpy")
    assert result["via"] == "winget" and result["note"] is None
    assert winget.ran == [("asked", "scrcpy")]


def test_winget_behind_github_downloads_from_github(pc, monkeypatch):
    Winget(monkeypatch, pc, newest="5.0.0")
    _releases(monkeypatch)
    _github_says(monkeypatch, "5.0.1")
    got = []

    def download(existing, on_progress, stop_if_in_use):
        got.append(existing)
        target = pc / "home" / ".turboadb" / "tools" / "scrcpy" / tools._exe("scrcpy")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("5.0.1")
        return str(target)

    monkeypatch.setattr(toolsdl, "_download_scrcpy_live", download)
    result = toolsdl.update_tool("scrcpy")
    assert result["via"] == "github" and result["after"] == "5.0.1" and got


def test_a_failed_winget_falls_back_to_github(pc, monkeypatch):
    winget = Winget(monkeypatch, pc, install_ok=False)
    _releases(monkeypatch)
    _github_says(monkeypatch, "5.0.1")
    target = pc / "home" / ".turboadb" / "tools" / "scrcpy" / tools._exe("scrcpy")

    def download(existing, on_progress, stop_if_in_use):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("5.0.1")
        return str(target)

    monkeypatch.setattr(toolsdl, "_download_scrcpy_live", download)
    result = toolsdl.update_tool("scrcpy")
    assert result["via"] == "github" and result["state"] == "updated"
    assert result["note"].startswith("winget: winget could not update scrcpy")
    assert winget.ran == [("asked", "scrcpy")]


def test_neither_source_says_both_reasons(pc, monkeypatch):
    Winget(monkeypatch, pc, newest=None)
    _releases(monkeypatch)
    _github_says(monkeypatch, None)
    result = toolsdl.update_tool("scrcpy")
    assert result["state"] == "unknown"
    assert "api.github.com: HTTP 403 rate limit" in result["error"]
    assert "winget: winget show: no version" in result["error"]


def test_check_and_status_name_the_newest_per_source(pc, monkeypatch):
    Winget(monkeypatch, pc)
    _releases(monkeypatch)
    _github_says(monkeypatch, None)
    checked = toolsdl.check_tool("scrcpy")
    assert checked["state"] == "update-available" and checked["via"] == "winget"
    assert checked["latest_by_source"] == {"github": None, "winget": "5.0.1"}
    report = toolsdl.tools_report(check=True)
    scrcpy = report["scrcpy"]
    assert scrcpy["latest"] == "5.0.1" and scrcpy["via"] == "winget" and scrcpy["winget"] is True
    assert scrcpy["source_errors"]["github"] == "api.github.com: HTTP 403 rate limit"
    text = cli._tools_status_text(report)
    assert "GitHub: ? (api.github.com: HTTP 403 rate limit)" in text and "winget: 5.0.1" in text


def test_the_update_command_says_where_it_came_from(pc, monkeypatch, capsys):
    Winget(monkeypatch, pc)
    _releases(monkeypatch)
    _github_says(monkeypatch, None)
    monkeypatch.setattr(toolsdl, "record_update_results", lambda *a, **k: None)
    assert cli.main(["update", "scrcpy", "--json"]) == 0
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    result = next(e for e in events if e["event"] == "result")
    assert result["via"] == "winget" and result["state"] == "updated"
    assert result["note"].endswith("- updated through winget")
    assert result["latest_by_source"] == {"github": None, "winget": "5.0.1"}


# ---- tools doctor ----------------------------------------------------------------
def _step(ok, detail="", **extra):
    return dict(extra, ok=ok, detail=detail, ms=1)


def _target(what, host, python, windows, dns=True, tls=None):
    return {"what": what, "host": host, "url": f"https://{host}/x",
            "steps": {"dns": _step(dns, "1.2.3.4" if dns else "not found"),
                      "tcp": _step(dns, "direct connection"),
                      "tls": tls or _step(dns, "TLSv1.3"),
                      "python": python, "windows": windows}}


def _report(api_python, api_windows=None, page_ok=True, files_ok=True, google_ok=True,
            winget=True):
    ok200 = _step(True, "HTTP 200", status=200)
    gone = _step(False, "github.com could not be looked up")
    return {"targets": [
        _target("GitHub API (scrcpy's newest release)", "api.github.com", api_python,
                api_windows or _step(False, "no answer")),
        _target("GitHub release page", "github.com", ok200 if page_ok else gone,
                ok200 if page_ok else gone),
        _target("GitHub release file host", "release-assets.githubusercontent.com",
                ok200 if files_ok else gone, ok200 if files_ok else gone),
        _target("Google platform-tools list", "dl.google.com", ok200 if google_ok else gone,
                ok200 if google_ok else gone),
    ], "winget": {"present": winget}}


def test_the_doctor_names_github_s_used_up_limit_with_its_reset():
    reset = time.time() + 1800
    limited = _step(False, "HTTP 403", status=403, ratelimit_remaining="0",
                    ratelimit_reset=str(int(reset)))
    lines, ok = netdoctor.verdicts(_report(limited, limited))
    assert lines[0].startswith("GitHub's API limit for unsigned requests from this network is "
                               f"used up until {time.strftime('%H:%M', time.localtime(int(reset)))}")
    assert "release page instead" in lines[0]
    assert "scrcpy: updates from GitHub can work here." in lines  # the page and files answer
    assert ok is True


def test_the_doctor_says_when_only_windows_gets_through():
    lines, ok = netdoctor.verdicts(_report(
        _step(False, "api.github.com could not be looked up"),
        _step(True, "HTTP 200 (via http://proxy:8080/)", status=200)))
    assert any("Python's client can't reach it" in line and "Windows can" in line
               for line in lines)
    assert ok is True


def test_the_doctor_names_a_proxy_that_wants_a_sign_in():
    wants = _step(False, "HTTP 407", status=407)
    report = _report(wants, wants, page_ok=False, files_ok=False)
    report["targets"][0]["steps"]["dns"] = _step(True)
    lines, ok = netdoctor.verdicts(report)
    assert any("asks for a sign-in (HTTP 407)" in line for line in lines)
    assert any(line.startswith("scrcpy: GitHub can't be used for updates here") for line in lines)
    assert ok is False


def test_the_doctor_says_a_blocked_name():
    gone = _step(False, "api.github.com could not be looked up")
    report = _report(gone, gone, page_ok=False, files_ok=False)
    report["targets"][0]["steps"]["dns"] = _step(False, "not found")
    lines, _ok = netdoctor.verdicts(report)
    assert any("the name can't be looked up" in line for line in lines)


def test_the_doctor_command_prints_every_step_and_exits_by_its_verdict(monkeypatch, capsys):
    ok200 = {"ok": True, "detail": "HTTP 200", "ms": 3, "status": 200}
    monkeypatch.setattr(netdoctor, "probe_dns", lambda host: {"ok": True, "detail": "1.2.3.4",
                                                             "ms": 1, "addresses": ["1.2.3.4"]})
    monkeypatch.setattr(netdoctor, "probe_tcp", lambda host, a: {"ok": True, "detail": "direct",
                                                                "ms": 1})
    monkeypatch.setattr(netdoctor, "probe_tls", lambda host, a: {"ok": True, "detail": "TLSv1.3",
                                                                "ms": 1})

    def python(url):
        if url == netdoctor.SCRCPY_PAGE:
            return dict(ok200, status=302, location="https://github.com/Genymobile/scrcpy/"
                                                     "releases/tag/v5.0.1")
        if url.endswith("SHA256SUMS.txt"):
            return dict(ok200, status=302, location="https://release-assets.example/f?sig=1")
        return dict(ok200)

    monkeypatch.setattr(netdoctor, "probe_python", python)
    monkeypatch.setattr(netdoctor, "probe_windows", lambda url: {"ok": None, "detail": "-",
                                                                "ms": 0})
    monkeypatch.setattr(netdoctor, "proxy_settings", lambda: {"env": {}, "python": {}})
    monkeypatch.setattr(netdoctor, "winget_info", lambda: {"present": False})
    assert cli.main(["tools", "doctor", "--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    hosts = [t["host"] for t in report["targets"]]
    assert hosts == ["api.github.com", "github.com", "github.com", "release-assets.example",
                     "dl.google.com"]
    assert report["targets"][3]["url"] == "https://release-assets.example/f"  # no signed query
    assert {"host", "step", "ok", "detail", "ms"} <= set(report["checks"][0])
    assert report["ok"] is True and report["verdict"][-1].startswith("adb:")
    assert cli.main(["tools", "doctor"]) == 0
    out = capsys.readouterr().out
    assert "api.github.com" in out and "verdict:" in out and "dns" in out


def test_a_proxy_password_is_never_shown(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://me:secret@proxy.example:8080")
    settings = netdoctor.proxy_settings()
    assert "secret" not in json.dumps(settings)
    assert settings["env"]["HTTPS_PROXY"] == "http://***@proxy.example:8080"
