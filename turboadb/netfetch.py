"""Reading the publishers' sites (Google's platform-tools, scrcpy's GitHub
releases) on networks that make it hard.

Two ways, one after the other:

1. Python's own client (``urllib``): the proxy in ``HTTPS_PROXY`` or, on
   Windows, the one set in the Internet Options (``ProxyServer``).
2. On Windows, the way Windows itself goes out: through Windows PowerShell's
   .NET client with the system proxy, also one from an automatic
   configuration script (PAC) or automatic detection (WPAD), signed in to it
   as this Windows account (NTLM / Kerberos, no password is handled here).
   Corporate networks often allow only that.

Every failure is said plainly (:func:`describe_error`): an HTTP status,
GitHub's API limit with the time it resets, a proxy that wants a sign-in, a
name that could not be looked up, a certificate a proxy replaced, a timeout.
``TURBOADB_SYSTEM_FETCH=0`` turns the second way off.
"""

from __future__ import annotations

import json
import os
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "turboadb"


class FetchError(Exception):
    """Neither way reached the server; ``str()`` says why, in words.
    *status* is the HTTP status when a server answered, *reset_at* when
    GitHub's API limit allows asking again (epoch), else None."""

    def __init__(self, text: str, *, status: int | None = None, reset_at: float | None = None):
        super().__init__(text)
        self.status = status
        self.reset_at = reset_at


class Response:
    """What came back: *status*, *url* (after redirects), *headers* (names
    in lower case), *body* (bytes; empty when written to a file) and *via*
    (``"python"`` or ``"windows"``)."""

    def __init__(self, status, url, headers, body=b"", via="python"):
        self.status = int(status)
        self.url = url
        self.headers = {str(k).lower(): v for k, v in (headers or {}).items()}
        self.body = body
        self.via = via

    def header(self, name: str):
        return self.headers.get(name.lower())


def _host(url: str) -> str:
    return urllib.parse.urlparse(url).hostname or url


def _clock(epoch: float) -> str:
    return time.strftime("%H:%M", time.localtime(epoch))


def describe_error(exc: Exception, url: str) -> str:
    """One line that says why *url* could not be read."""
    host = _host(url)
    if isinstance(exc, FetchError):
        return str(exc)
    if isinstance(exc, urllib.error.HTTPError):
        headers = exc.headers or {}
        if exc.code == 403 and str(headers.get("X-RateLimit-Remaining", "")) == "0":
            reset = _rate_limit_reset(headers)
            return (f"{host}: GitHub's limit for unsigned requests from this network is used up"
                    + (f" until {_clock(reset)}" if reset else ""))
        if exc.code == 407:
            return f"{host}: the proxy asks for a sign-in (HTTP 407)"
        return f"{host}: HTTP {exc.code} {exc.reason or ''}".rstrip()
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, socket.gaierror):
        return f"{host} could not be looked up (no network, or the name is blocked)"
    if isinstance(reason, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(reason):
        return (f"{host}: its certificate is not trusted here (a proxy that inspects "
                "HTTPS replaces it)")
    if isinstance(reason, (socket.timeout, TimeoutError)) or "timed out" in str(reason).lower():
        return f"{host} did not answer in time"
    if isinstance(reason, ConnectionRefusedError):
        return f"{host}: the connection was refused (a firewall or proxy?)"
    if isinstance(reason, ConnectionResetError):
        return f"{host}: the connection was cut (a firewall or proxy?)"
    if isinstance(reason, OSError) and "Tunnel connection failed" in str(reason):
        return f"{host}: the proxy refused the connection ({reason})"
    return f"{host}: {reason}"


def _rate_limit_reset(headers) -> float | None:
    try:
        value = headers.get("X-RateLimit-Reset") if headers else None
        return float(value) if value else None
    except (TypeError, ValueError):
        return None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D401 - urllib's hook
        return None  # the 3xx comes back as an HTTPError, with its Location


def _open(req, timeout: float, follow: bool):
    """urllib's answer to *req*; with *follow* False a redirect is not taken
    (it raises, with its Location)."""
    if follow:
        return urllib.request.urlopen(req, timeout=timeout)
    return urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout)


def python_fetch(url: str, dest: str | None = None, *, headers: dict | None = None,
                 timeout: float = 30.0, follow: bool = True, on_progress=None) -> Response:
    """*url* through urllib.  A 3xx with *follow* False, and a 304, come back
    as a Response; any other error status raises ``urllib.error.HTTPError``."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        resp = _open(req, timeout, follow)
    except urllib.error.HTTPError as exc:
        if exc.code == 304 or (not follow and 300 <= exc.code < 400):
            return Response(exc.code, url, dict(exc.headers or {}))
        raise
    with resp:
        status = getattr(resp, "status", 200)
        final = getattr(resp, "geturl", lambda: url)()
        got = dict(resp.headers or {})
        if dest is None:
            return Response(status, final, got, resp.read())
        total = int(resp.headers.get("Content-Length", 0) or 0)
        done = 0
        with open(dest, "wb") as fh:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if on_progress and total:
                    try:
                        on_progress(int(done * 100 / total))
                    except Exception:
                        pass
        return Response(status, final, got)


# Windows PowerShell's .NET client, with the system proxy (PAC / WPAD too) and
# this account's sign-in for it.  Everything comes in through environment
# variables: nothing is put into the script text.
_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try {
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072 -bor 12288
} catch {
  [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor 3072
}
$req = [Net.HttpWebRequest]::Create($env:TURBOADB_FETCH_URL)
$req.Method = $env:TURBOADB_FETCH_METHOD
$req.UserAgent = 'turboadb'
$req.AllowAutoRedirect = ($env:TURBOADB_FETCH_FOLLOW -eq '1')
$req.Timeout = [int]$env:TURBOADB_FETCH_TIMEOUT_MS
$req.ReadWriteTimeout = [int]$env:TURBOADB_FETCH_TIMEOUT_MS
$proxy = [Net.WebRequest]::GetSystemWebProxy()
$proxy.Credentials = [Net.CredentialCache]::DefaultCredentials
$req.Proxy = $proxy
if ($env:TURBOADB_FETCH_ACCEPT) { $req.Accept = $env:TURBOADB_FETCH_ACCEPT }
if ($env:TURBOADB_FETCH_ETAG) { $req.Headers.Add('If-None-Match', $env:TURBOADB_FETCH_ETAG) }
$resp = $null
try {
  $resp = $req.GetResponse()
} catch {
  $e = $_.Exception
  while ($e -ne $null -and -not ($e -is [Net.WebException])) { $e = $e.InnerException }
  if ($e -ne $null -and $e.Response -ne $null) {
    $resp = $e.Response
  } else {
    $m = $_.Exception
    if ($m.InnerException -ne $null) { $m = $m.InnerException }
    [Console]::Error.WriteLine($m.Message)
    exit 3
  }
}
$code = [int]$resp.StatusCode
$names = @('Location', 'ETag', 'X-RateLimit-Remaining', 'X-RateLimit-Reset', 'Content-Length')
$headers = @{}
foreach ($n in $names) { if ($resp.Headers[$n]) { $headers[$n] = $resp.Headers[$n] } }
try {
  if ($proxy.IsBypassed($req.RequestUri)) { $headers['X-TurboADB-Proxy'] = 'direct' }
  else { $headers['X-TurboADB-Proxy'] = $proxy.GetProxy($req.RequestUri).AbsoluteUri }
} catch { }
if ($env:TURBOADB_FETCH_OUT -and $code -ge 200 -and $code -lt 300) {
  $in = $resp.GetResponseStream()
  $out = [IO.File]::Create($env:TURBOADB_FETCH_OUT)
  try { $in.CopyTo($out) } finally { $out.Close(); $in.Close() }
}
$resp.Close()
$info = @{ status = $code; url = $resp.ResponseUri.AbsoluteUri; headers = $headers }
[Console]::Out.WriteLine((ConvertTo-Json $info -Compress))
"""


def _powershell() -> str | None:
    if os.name != "nt":
        return None
    root = os.environ.get("SystemRoot") or os.environ.get("windir") or r"C:\Windows"
    path = os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    return path if os.path.isfile(path) else None


def system_fetch_supported() -> bool:
    """True on Windows (with Windows PowerShell) unless ``TURBOADB_SYSTEM_FETCH=0``."""
    if (os.environ.get("TURBOADB_SYSTEM_FETCH") or "").strip() == "0":
        return False
    return _powershell() is not None


def system_fetch(url: str, dest: str | None = None, *, headers: dict | None = None,
                 timeout: float = 30.0, follow: bool = True,
                 total_timeout: float | None = None) -> Response:
    """*url* the way Windows goes out (see the module).  The body is written
    to *dest* when given, else returned.  An HTTP status of 400 or more comes
    back as a Response too; a request that got no answer raises
    :class:`FetchError`.  *timeout* is for each wait on the server,
    *total_timeout* (default *timeout* + 30 s) for the whole of it."""
    exe = _powershell()
    if exe is None or not system_fetch_supported():
        raise FetchError("the Windows network settings cannot be used here")
    tmp = None
    out = dest
    if out is None:
        import tempfile

        fd, tmp = tempfile.mkstemp(prefix="turboadb-fetch-", suffix=".tmp")
        os.close(fd)
        out = tmp
    headers = dict(headers or {})
    env = dict(os.environ)
    env.update({
        "TURBOADB_FETCH_URL": url,
        "TURBOADB_FETCH_METHOD": "GET",
        "TURBOADB_FETCH_FOLLOW": "1" if follow else "0",
        "TURBOADB_FETCH_TIMEOUT_MS": str(int(max(1.0, timeout) * 1000)),
        "TURBOADB_FETCH_OUT": out,
        "TURBOADB_FETCH_ACCEPT": headers.get("Accept", ""),
        "TURBOADB_FETCH_ETAG": headers.get("If-None-Match", ""),
    })
    import base64

    encoded = base64.b64encode(_PS_SCRIPT.encode("utf-16-le")).decode("ascii")
    try:
        done = subprocess.run(
            [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-EncodedCommand", encoded],
            env=env, stdin=subprocess.DEVNULL, capture_output=True,
            timeout=total_timeout or (timeout + 30),
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )
    except subprocess.TimeoutExpired as exc:
        raise FetchError(f"{_host(url)} did not answer in time (Windows network settings)") from exc
    except OSError as exc:
        raise FetchError(f"Windows PowerShell did not run: {exc}") from exc
    try:
        said = (done.stdout or b"").decode("utf-8", "replace").strip().splitlines()
        if done.returncode != 0 or not said:
            why = (done.stderr or b"").decode("utf-8", "replace").strip().splitlines()
            raise FetchError(f"{_host(url)}: {why[-1] if why else 'no answer'} "
                             "(Windows network settings)")
        info = json.loads(said[-1])
        body = b""
        if dest is None and os.path.isfile(out):
            with open(out, "rb") as fh:
                body = fh.read()
        return Response(info.get("status", 0), info.get("url") or url,
                        info.get("headers") or {}, body, via="windows")
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass


def _server_answered(exc: Exception) -> bool:
    """True when the server itself answered with an error status (asking again
    another way would get the same answer); a proxy's 407 or block page, and
    no answer at all, are worth the other way."""
    if not isinstance(exc, urllib.error.HTTPError):
        return False
    if exc.code == 407:
        return False
    if exc.code == 403 and not (exc.headers or {}).get("X-RateLimit-Limit"):
        return False  # a 403 that is not GitHub's: a proxy's block page
    return True


def fetch(url: str, dest: str | None = None, *, headers: dict | None = None,
          timeout: float = 30.0, follow: bool = True, on_progress=None) -> Response:
    """*url* through Python's client, then (on Windows, when that got no
    answer from the server) the Windows network settings.  A 2xx, 304 or (with
    *follow* False) 3xx comes back; anything else raises :class:`FetchError`
    with the reason, both ways' when both were tried."""
    try:
        return python_fetch(url, dest, headers=headers, timeout=timeout, follow=follow,
                            on_progress=on_progress)
    except Exception as exc:
        first = describe_error(exc, url)
        status = getattr(exc, "code", None) if isinstance(exc, urllib.error.HTTPError) else None
        reset = _rate_limit_reset(getattr(exc, "headers", None)) if status == 403 else None
        if _server_answered(exc) or not system_fetch_supported():
            raise FetchError(first, status=status, reset_at=reset) from exc
    try:
        resp = system_fetch(url, dest, headers=headers, timeout=timeout, follow=follow)
    except FetchError as exc:
        raise FetchError(f"{first}; through the Windows network settings: {exc}",
                         status=status) from exc
    if resp.status == 304 or 200 <= resp.status < 300 or (not follow and 300 <= resp.status < 400):
        if on_progress:
            try:
                on_progress(100)
            except Exception:
                pass
        return resp
    second = f"HTTP {resp.status}"
    if resp.status == 407:
        second = "the proxy asks for a sign-in (HTTP 407)"
    elif resp.status == 403 and str(resp.header("X-RateLimit-Remaining")) == "0":
        reset = _rate_limit_reset({"X-RateLimit-Reset": resp.header("X-RateLimit-Reset")})
        second = ("GitHub's limit for unsigned requests from this network is used up"
                  + (f" until {_clock(reset)}" if reset else ""))
    raise FetchError(f"{first}; through the Windows network settings: {second}",
                     status=resp.status, reset_at=reset)
