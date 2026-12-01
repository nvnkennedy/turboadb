"""A fake scrcpy for the tests of scrcpy starts and audio captures (6.6.0),
built like the fake adb (:mod:`fakeadb`): a Python script behind a
``scrcpy.exe`` launcher on Windows, a ``#!`` script elsewhere.

What it does is in a scenario file (JSON) whose path is in the
``TURBOADB_FAKE_SCRCPY`` environment variable::

    {"version": "5.0.1",                 # what --version says
     "lines": ["[server] INFO: Device: [Acme] Head Unit (Android 14)"],
     "line_delay": 0.05,                 # between the lines
     "exit": 1,                          # after the lines (absent: keeps running)
     "run": 30,                          # at most this long
     "wav": true}                        # writes a growing WAV to --record=FILE

Every start is recorded in ``calls.jsonl`` beside the scenario (its argv).
The WAV is what scrcpy's raw recorder writes: a header with no sizes yet, then
48 kHz 16-bit stereo samples (a 1 kHz tone at half scale), a tenth of a second
at a time.  Ctrl+Break / SIGTERM end it cleanly (the header gets its sizes).
"""

from __future__ import annotations

import io
import json
import os
import stat
import zipfile

from fakeadb import _launcher, python

SCRIPT = r'''
import json, math, os, signal, struct, sys, time

stop = []


def ended(*_args):
    stop.append(True)


for name in ("SIGBREAK", "SIGTERM", "SIGINT"):
    number = getattr(signal, name, None)
    if number is not None:
        try:
            signal.signal(number, ended)
        except (ValueError, OSError):
            pass


def header(data_bytes):
    return (b"RIFF" + struct.pack("<I", 36 + data_bytes) + b"WAVE" + b"fmt "
            + struct.pack("<IHHIIHH", 16, 1, 2, 48000, 48000 * 4, 4, 16)
            + b"data" + struct.pack("<I", data_bytes))


def tone(start, frames):
    out = bytearray()
    for i in range(start, start + frames):
        value = int(16384 * math.sin(2 * math.pi * 1000 * i / 48000))
        out += struct.pack("<hh", value, value)
    return bytes(out)


def main():
    path = os.environ["TURBOADB_FAKE_SCRCPY"]
    folder = os.path.dirname(path)
    with open(path, encoding="utf-8") as fh:
        scenario = json.load(fh)
    args = sys.argv[1:]
    if "--version" in args:
        print(f"scrcpy {scenario.get('version', '5.0.1')} <https://github.com/Genymobile/scrcpy>")
        return 0
    with open(os.path.join(folder, "calls.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"pid": os.getpid(), "args": args,
                             "adb": os.environ.get("ADB")}) + "\n")
    for line in scenario.get("lines", []):
        print(line, flush=True)
        time.sleep(float(scenario.get("line_delay", 0.05)))
    if scenario.get("exit") is not None:
        return int(scenario["exit"])
    record = next((a.split("=", 1)[1] for a in args if a.startswith("--record=")), None)
    if record is None and "--record" in args:
        record = args[args.index("--record") + 1]
    out = None
    if record and scenario.get("pipe_fails") and (
            record.startswith("\\\\.\\pipe\\")
            or os.path.basename(os.path.dirname(record)).startswith("turboadb-audio-")):
        print(f"ERROR: Failed to open output file: {record}", flush=True)
        print("ERROR: Recorder error", flush=True)
        return 1
    if record and scenario.get("wav"):
        out = open(record, "wb")
        out.write(header(0))  # no sizes yet, as while recording
        out.flush()
        print(f"INFO: Recording started to wav file: {record}", flush=True)
    frames, began = 0, time.monotonic()
    while not stop and time.monotonic() - began < float(scenario.get("run", 30)):
        if out is not None:
            out.write(tone(frames, 4800))
            out.flush()
            frames += 4800
        time.sleep(0.1)
    if out is not None:
        import stat as st
        piped = record.startswith("\\\\.\\pipe\\") or (
            os.path.exists(record) and st.S_ISFIFO(os.stat(record).st_mode))
        if not piped:  # ffmpeg writes the sizes only where it can seek
            out.seek(0)
            out.write(header(frames * 4))
        out.close()
        print(f"INFO: Recording complete to wav file: {record}", flush=True)
    return 0


sys.exit(main())
'''


def build(folder) -> str:
    """Write the fake scrcpy into *folder*; returns its path."""
    os.makedirs(folder, exist_ok=True)
    if os.name == "nt":
        launcher = _launcher()
        if not launcher:
            raise RuntimeError("pip's launcher (distlib t64.exe) is not available")
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("__main__.py", SCRIPT)
        path = os.path.join(folder, "scrcpy.exe")
        with open(path, "wb") as fh:
            fh.write(launcher + ('#!"%s"\n' % python()).encode("utf-8") + archive.getvalue())
        return path
    path = os.path.join(folder, "scrcpy")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"#!{python()}\n{SCRIPT}")
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


class _StartedSession:
    """A ScrcpySession of a scrcpy that has started and runs on (for tests of
    the CLI that never start a process)."""

    scrcpy_path, scrcpy_version = "C:/tools/scrcpy.exe", "5.0.1"
    adb_path, adb_version = "C:/tools/adb.exe", "37.0.3"
    running = False

    def __init__(self, pid):
        self.pid = pid
        self.command = [self.scrcpy_path]

    def wait_started(self, timeout=30.0, settle=1.5, *, on_line=None, cancel=None):
        return {"ok": True, "state": "started", "pid": self.pid, "device": "[Fake] phone",
                "exit_code": None, "error": None, "kind": None, "output": ""}

    def new_lines(self):
        return []

    def wait(self, timeout=None):
        return 0

    def outcome(self, code=None):
        return {"exit_code": code, "error": "", "kind": "", "output": ""}

    def stop(self, timeout=5.0):
        pass


def started_session(pid):
    return _StartedSession(pid)


class FakeScrcpy:
    """The fake scrcpy a test drives: :meth:`play` a scenario, read :meth:`calls`."""

    def __init__(self, folder, monkeypatch):
        self.folder = str(folder)
        self.path = build(os.path.join(self.folder, "bin"))
        self.scenario = os.path.join(self.folder, "scenario.json")
        monkeypatch.setenv("TURBOADB_FAKE_SCRCPY", self.scenario)
        self.play({})

    def play(self, scenario) -> "FakeScrcpy":
        with open(self.scenario, "w", encoding="utf-8") as fh:
            json.dump(dict(scenario), fh)
        try:
            os.remove(os.path.join(self.folder, "calls.jsonl"))
        except OSError:
            pass
        return self

    def calls(self) -> list:
        try:
            with open(os.path.join(self.folder, "calls.jsonl"), encoding="utf-8") as fh:
                return [json.loads(line) for line in fh if line.strip()]
        except OSError:
            return []
