"""Why TurboADB can or cannot reach where adb and scrcpy come from: a
read-only look, one line per step, and what it means (``turboadb tools
doctor``).

For GitHub's API, scrcpy's release page, the host GitHub serves release files
from, and Google's platform-tools list: the name lookup, a direct TCP
connection to port 443, the TLS handshake (whose certificate), the answer to
Python's own client (HTTP status, GitHub's API limit, the proxy it went
through) and to the Windows network settings (the system proxy, also from a
configuration script, signed in to as this account).  Then the proxy
settings (environment, Python, WinINET, WinHTTP), winget, and a verdict.

Nothing is installed or changed.  Each step is a function of its own, so
the tests give each an answer of their own and reach no network.
"""

from __future__ import annotations

import json
import os
import re
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

from . import netfetch

SCRCPY_API = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"
SCRCPY_PAGE = "https://github.com/Genymobile/scrcpy/releases/latest"
GOOGLE_LIST = "https://dl.google.com/android/repository/repository2-3.xml"
# Where GitHub serves release files when the redirect can't be read.
ASSET_HOST_FALLBACK = "objects.githubusercontent.com"

_TAG = re.compile(r"/releases/tag/(v?\d+(?:\.\d+)+)")


def _ms(start: float) -> int:
    return int((time.monotonic() - start) * 1000)


def _mask(text):
    """A proxy address without the user name and password in it."""
    return re.sub(r"//[^/@\s]+@", "//***@", text) if isinstance(text, str) else text


# ---- the steps ------------------------------------------------------------------
def probe_dns(host: str) -> dict:
    start = time.monotonic()
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        return {"ok": False, "detail": f"not found ({exc})", "ms": _ms(start)}
    addresses = sorted({info[4][0] for info in infos})
    return {"ok": True, "detail": ", ".join(addresses[:3]), "ms": _ms(start),
            "addresses": addresses}


def probe_tcp(host: str, address: str | None) -> dict:
    start = time.monotonic()
    try:
        with socket.create_connection((address or host, 443), timeout=8):
            pass
    except OSError as exc:
        return {"ok": False, "detail": f"direct connection failed ({exc})", "ms": _ms(start)}
    return {"ok": True, "detail": "direct connection", "ms": _ms(start)}


def _issuer(cert: dict) -> str:
    names = dict(item[0] for item in cert.get("issuer", ()) if item)
    return names.get("organizationName") or names.get("commonName") or "?"


def probe_tls(host: str, address: str | None) -> dict:
    start = time.monotonic()
    context = ssl.create_default_context()
    try:
        with socket.create_connection((address or host, 443), timeout=8) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                cert = tls.getpeercert() or {}
                version = tls.version()
    except ssl.SSLCertVerificationError as exc:
        return {"ok": False, "ms": _ms(start), "intercepted": True,
                "detail": f"certificate not trusted: {exc.verify_message or exc} "
                          "(a proxy that inspects HTTPS replaces it)"}
    except OSError as exc:
        return {"ok": False, "detail": f"handshake failed ({exc})", "ms": _ms(start)}
    return {"ok": True, "detail": f"{version}, certificate from {_issuer(cert)}",
            "ms": _ms(start), "issuer": _issuer(cert)}


def _python_proxy(url: str) -> str:
    proxies = urllib.request.getproxies()
    host = urllib.parse.urlparse(url).hostname or ""
    try:
        if urllib.request.proxy_bypass(host):
            return "direct (bypassed)"
    except Exception:
        pass
    return _mask(proxies.get("https") or proxies.get("all") or "") or "direct"


def _answer(resp) -> dict:
    out = {"status": resp.status,
           "ratelimit_remaining": resp.header("x-ratelimit-remaining"),
           "ratelimit_reset": resp.header("x-ratelimit-reset"),
           "location": resp.header("location")}
    return {key: value for key, value in out.items() if value not in (None, "")}


def _http_detail(status: int, answer: dict) -> str:
    text = f"HTTP {status}"
    left = answer.get("ratelimit_remaining")
    if left is not None:
        text += f", {left} GitHub API requests left this hour"
        reset = answer.get("ratelimit_reset")
        if str(left) == "0" and reset:
            try:
                text += f" (until {time.strftime('%H:%M', time.localtime(float(reset)))})"
            except ValueError:
                pass
    if status == 407:
        text += " (the proxy asks for a sign-in)"
    return text


def _http_ok(status: int) -> bool:
    return 200 <= status < 400


def probe_python(url: str) -> dict:
    start = time.monotonic()
    proxy = _python_proxy(url)
    try:
        resp = netfetch.python_fetch(url, timeout=20, follow=False,
                                     headers={"Accept": "application/vnd.github+json"}
                                     if "api.github.com" in url else None)
    except urllib.error.HTTPError as exc:
        answer = {"status": exc.code,
                  "ratelimit_remaining": (exc.headers or {}).get("X-RateLimit-Remaining"),
                  "ratelimit_reset": (exc.headers or {}).get("X-RateLimit-Reset")}
        answer = {k: v for k, v in answer.items() if v not in (None, "")}
        return dict(answer, ok=False, ms=_ms(start), proxy=proxy,
                    detail=f"{_http_detail(exc.code, answer)} (via {proxy})")
    except Exception as exc:
        return {"ok": False, "ms": _ms(start), "proxy": proxy,
                "detail": f"{netfetch.describe_error(exc, url)} (via {proxy})"}
    answer = _answer(resp)
    return dict(answer, ok=_http_ok(resp.status), ms=_ms(start), proxy=proxy,
                detail=f"{_http_detail(resp.status, answer)} (via {proxy})")


def probe_windows(url: str) -> dict:
    if not netfetch.system_fetch_supported():
        return {"ok": None, "detail": "not on this system", "ms": 0}
    start = time.monotonic()
    try:
        resp = netfetch.system_fetch(url, timeout=20, follow=False,
                                     headers={"Accept": "application/vnd.github+json"}
                                     if "api.github.com" in url else None)
    except netfetch.FetchError as exc:
        return {"ok": False, "detail": str(exc), "ms": _ms(start)}
    answer = _answer(resp)
    proxy = _mask(resp.header("x-turboadb-proxy") or "") or "?"
    return dict(answer, ok=_http_ok(resp.status), ms=_ms(start), proxy=proxy,
                detail=f"{_http_detail(resp.status, answer)} (via {proxy})")


# ---- the settings ---------------------------------------------------------------
def proxy_settings() -> dict:
    """Where this PC is told to send web requests (no password is shown)."""
    out = {
        "env": {name: _mask(os.environ[name]) for name in
                ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY",
                 "NO_PROXY", "no_proxy") if os.environ.get(name)},
        "python": {k: _mask(v) for k, v in urllib.request.getproxies().items()},
    }
    if os.name == "nt":
        out["wininet"] = _wininet()
        out["winhttp"] = _winhttp()
    return out


def _wininet() -> dict:
    try:
        import winreg
    except ImportError:
        return {}
    found = {}
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            for name in ("ProxyEnable", "ProxyServer", "ProxyOverride", "AutoConfigURL"):
                try:
                    found[name] = _mask(winreg.QueryValueEx(key, name)[0])
                except OSError:
                    pass
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path + r"\Connections") as key:
            data = winreg.QueryValueEx(key, "DefaultConnectionSettings")[0]
            if isinstance(data, (bytes, bytearray)) and len(data) > 8:
                found["AutoDetect"] = bool(data[8] & 0x08)
    except OSError:
        pass
    return found


def _winhttp() -> str:
    root = os.environ.get("SystemRoot") or r"C:\Windows"
    netsh = os.path.join(root, "System32", "netsh.exe")
    if not os.path.isfile(netsh):
        return "?"
    try:
        done = subprocess.run([netsh, "winhttp", "show", "proxy"], capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=15, creationflags=0x08000000)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"? ({exc})"
    lines = [line.strip() for line in (done.stdout or b"").decode("utf-8", "replace").splitlines()
             if line.strip() and not line.strip().lower().startswith("current winhttp")]
    return _mask(" | ".join(lines)) or "?"


def winget_info() -> dict:
    from . import toolsdl

    exe = toolsdl.winget_exe()
    if exe is None:
        return {"present": False}
    try:
        done = subprocess.run([exe, "--version"], capture_output=True, stdin=subprocess.DEVNULL,
                              timeout=30, creationflags=0x08000000)
        version = (done.stdout or b"").decode("utf-8", "replace").strip() or None
    except (OSError, subprocess.SubprocessError):
        version = None
    return {"present": True, "path": exe, "version": version}


# ---- putting it together --------------------------------------------------------
def _asset_url(page_location: str | None) -> str | None:
    """scrcpy's SHA256SUMS.txt of the release the page named (a small file:
    its redirect names the host GitHub serves release files from)."""
    match = _TAG.search(page_location or "")
    if not match:
        return None
    return f"https://github.com/Genymobile/scrcpy/releases/download/{match.group(1)}/SHA256SUMS.txt"


def _target(what: str, url: str) -> dict:
    host = urllib.parse.urlparse(url).hostname
    dns = probe_dns(host)
    address = (dns.get("addresses") or [None])[0]
    steps = {"dns": dns}
    steps["tcp"] = probe_tcp(host, address) if dns["ok"] else {
        "ok": False, "detail": "skipped (no address)", "ms": 0}
    steps["tls"] = probe_tls(host, address) if steps["tcp"]["ok"] else {
        "ok": False, "detail": "skipped (no direct connection)", "ms": 0}
    steps["python"] = probe_python(url)
    steps["windows"] = probe_windows(url)
    # (a release file's address carries a signed query: shown without it)
    shown = urllib.parse.urlparse(url)._replace(query="", fragment="").geturl()
    return {"what": what, "host": host, "url": shown, "steps": steps}


def run() -> dict:
    """The whole look: ``{"targets": [...], "proxy", "winget", "verdict": [...],
    "ok", "checks": [one row per step]}``."""
    targets = [_target("GitHub API (scrcpy's newest release)", SCRCPY_API),
               _target("GitHub release page", SCRCPY_PAGE)]
    page = targets[1]["steps"]
    location = page["python"].get("location") or page["windows"].get("location")
    asset = _asset_url(location)
    if asset:
        files = _target("GitHub release file (redirect)", asset)
        targets.append(files)
        where = (files["steps"]["python"].get("location")
                 or files["steps"]["windows"].get("location"))
        if urllib.parse.urlparse(where or "").hostname:
            targets.append(_target("GitHub release file host", where))
    else:
        targets.append(_target("GitHub release file host", f"https://{ASSET_HOST_FALLBACK}/"))
    targets.append(_target("Google platform-tools list", GOOGLE_LIST))
    report = {"targets": targets, "proxy": proxy_settings(), "winget": winget_info()}
    report["verdict"], report["ok"] = verdicts(report)
    report["checks"] = [
        dict({k: v for k, v in step.items() if k != "addresses"}, host=t["host"], url=t["url"],
             what=t["what"], step=name)
        for t in targets for name, step in t["steps"].items()]
    return report


def _reaches(target: dict) -> bool:
    steps = target["steps"]
    return bool(steps["python"].get("ok") or steps["windows"].get("ok"))


def _limit_used_up(target: dict) -> str | None:
    for way in ("python", "windows"):
        step = target["steps"][way]
        if step.get("status") == 403 and str(step.get("ratelimit_remaining")) == "0":
            reset = step.get("ratelimit_reset")
            try:
                return time.strftime("%H:%M", time.localtime(float(reset))) if reset else "?"
            except ValueError:
                return "?"
    return None


def _one(target: dict) -> str:
    """What one target's steps mean, in a line."""
    host, steps = target["host"], target["steps"]
    python, windows, dns, tls = steps["python"], steps["windows"], steps["dns"], steps["tls"]
    if python.get("ok"):
        return f"{host}: reachable ({python['detail']})"
    if windows.get("ok"):
        return (f"{host}: Python's client can't reach it ({python['detail']}) but Windows can "
                f"({windows['detail']}): TurboADB 6.7.0 goes the Windows way")
    if 407 in (python.get("status"), windows.get("status")):
        return (f"{host}: the proxy asks for a sign-in (HTTP 407), also from Windows with this "
                "account: ask IT to let it through, or use a Settings path")
    if tls.get("intercepted"):
        return f"{host}: HTTPS is intercepted here ({tls['detail']})"
    if not dns.get("ok") and not windows.get("ok"):
        return (f"{host}: the name can't be looked up and Windows can't reach it either: "
                "it is blocked here, or there is no network")
    return f"{host}: can't be reached ({python['detail']}; Windows: {windows['detail']})"


def verdicts(report: dict) -> tuple:
    """``([lines], ok)``: what the steps mean, and whether adb and scrcpy can
    both be updated from here (by one way or another)."""
    by_what = {t["what"]: t for t in report["targets"]}
    api = by_what.get("GitHub API (scrcpy's newest release)")
    page = by_what.get("GitHub release page")
    files = [t for t in report["targets"] if t["what"].startswith("GitHub release file")]
    google = by_what.get("Google platform-tools list")
    lines = []
    if api is not None:
        until = _limit_used_up(api)
        if until:
            lines.append(
                f"GitHub's API limit for unsigned requests from this network is used up until "
                f"{until}: everyone behind the same proxy or NAT address shares it. TurboADB "
                "6.7.0 reads scrcpy's newest release from the release page instead.")
    for target in report["targets"]:
        lines.append(_one(target))
    newest_known = bool(api and _reaches(api) and not _limit_used_up(api)) or bool(
        page and _reaches(page))
    files_ok = bool(files) and all(_reaches(t) for t in files)
    winget = (report.get("winget") or {}).get("present")
    if newest_known and files_ok:
        lines.append("scrcpy: updates from GitHub can work here.")
        scrcpy_ok = True
    else:
        scrcpy_ok = False
        lines.append(
            "scrcpy: GitHub can't be used for updates here"
            + (" (winget downloads scrcpy from GitHub too, so it helps only when GitHub's API "
               "alone is the problem)" if winget else "")
            + "; a scrcpy downloaded by hand and named in Settings › Tools still runs.")
    adb_ok = bool(google and _reaches(google))
    lines.append("adb: updates from Google can work here." if adb_ok else
                 "adb: Google's list can't be read here"
                 + ("; winget's adb (downloaded from Google too) is the other way" if winget
                    else "") + ".")
    return lines, scrcpy_ok and adb_ok


def text(report: dict) -> str:
    """The report for a person: one line per step, the settings, the verdict."""
    rows = []
    for target in report["targets"]:
        rows.append(f"{target['what']}: {target['url']}")
        for name, step in target["steps"].items():
            mark = {True: "ok  ", False: "FAIL", None: "-   "}[step.get("ok")]
            rows.append(f"  {target['host'][:34]:34} {name:8} {mark} {step.get('detail', '')}"
                        + (f" ({step['ms']} ms)" if step.get("ms") else ""))
    proxy = report.get("proxy") or {}
    rows.append("")
    rows.append(f"proxy   environment: {json.dumps(proxy.get('env') or {})}")
    rows.append(f"        Python:      {json.dumps(proxy.get('python') or {})}")
    if "wininet" in proxy:
        rows.append(f"        WinINET:     {json.dumps(proxy.get('wininet') or {})}")
        rows.append(f"        WinHTTP:     {proxy.get('winhttp')}")
    winget = report.get("winget") or {}
    rows.append(f"winget  {winget.get('version') or 'present' if winget.get('present') else 'not on this PC'}")
    rows.append("")
    rows.append("verdict:")
    rows += [f"  - {line}" for line in report.get("verdict") or []]
    return "\n".join(rows)
