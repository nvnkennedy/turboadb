"""6.6.0: the automotive playback audio, exactly as the head units' own batch
files start scrcpy; a scrcpy start is reported only once it has really started
(else scrcpy's own words); and the audio capture a program that holds TurboADB
records with."""

import json
import os
import socket
import sys
import time
import wave

import pytest

from turboadb import AUTOMOTIVE_AUDIO_ARGS, ScrcpyOptions, cli
from turboadb.audio import AudioCapture, AudioCaptureError, finish_wav, levels
from turboadb.scrcpy import launch_scrcpy, scrcpy_failure

DEVICE = "[server] INFO: Device: [Acme] Head Unit (Android 14)"
NO_PLAYBACK = [
    "[server] INFO: Device: [Acme] Head Unit (Android 12)",
    "[server] WARN: Audio disabled: audio playback capture source not supported before Android 13",
    "ERROR: Demuxer 'audio': stream explicitly disabled by the device",
]


@pytest.fixture
def scrcpy(tmp_path, monkeypatch):
    from fakescrcpy import FakeScrcpy

    fake = FakeScrcpy(tmp_path / "scrcpy", monkeypatch)
    adb = tmp_path / "adb" / ("adb.exe" if os.name == "nt" else "adb")
    adb.parent.mkdir()
    adb.write_text("")
    fake.adb = str(adb)
    return fake


# ---- the configuration -----------------------------------------------------------
def test_the_automotive_preset_is_exactly_the_three_options():
    """The head units' batch files: no --audio-buffer (scrcpy's own, 50 ms)."""
    args = ScrcpyOptions().use_automotive_audio().to_args()
    assert args == list(AUTOMOTIVE_AUDIO_ARGS) == [
        "--audio-source=playback", "--audio-dup", "--require-audio"]


def test_the_preset_sets_back_what_was_chosen_before():
    opts = ScrcpyOptions(no_audio=True, audio_source="mic", audio_codec="aac",
                         audio_bit_rate="192K", audio_buffer=80, audio_output_buffer=30)
    assert opts.use_automotive_audio().automotive_audio
    assert opts.audio_codec is opts.audio_bit_rate is opts.audio_output_buffer is None
    assert opts.audio_buffer is None


def test_the_cli_writes_the_same_command_both_ways():
    parser = cli.build_parser()
    written = parser.parse_args(["scrcpy", "--audio-source=playback", "--audio-dup",
                                 "--require-audio"])
    opts = ScrcpyOptions(audio_source=written.audio_source, audio_dup=written.audio_dup,
                         require_audio=written.require_audio, audio_buffer=written.audio_buffer)
    preset = ScrcpyOptions().use_automotive_audio()
    assert opts.to_args() == preset.to_args()
    assert parser.parse_args(["scrcpy", "--automotive-audio"]).automotive_audio


def test_the_old_compatibility_mode_changes_nothing(monkeypatch):
    """compat= is still accepted from older callers; scrcpy's own defaults run
    (it forced H.264 and turned audio off)."""
    from turboadb import ADBConfig, ADBHandler
    from turboadb import scrcpy as scrcpy_mod

    seen = []

    def launch(serial, opts, **kw):
        seen.append(opts.to_args())
        return type("S", (), {"tunnel_host": None})()

    monkeypatch.setattr(scrcpy_mod, "launch_scrcpy", launch)
    dev = ADBHandler(ADBConfig(serial="X", adb_path=sys.executable))
    dev.mirror(ScrcpyOptions().use_automotive_audio(), compat=True)
    dev.mirror(ScrcpyOptions(), compat=True)
    car, plain = seen
    assert car == list(AUTOMOTIVE_AUDIO_ARGS)
    assert plain == []  # scrcpy as it is started by hand


@pytest.mark.parametrize("output, kind, error", [
    ("\n".join(NO_PLAYBACK), "audio-unsupported",
     "Audio disabled: audio playback capture source not supported before Android 13"),
    ("[server] ERROR: Failed to start audio capture\n[server] ERROR: Audio capture error",
     "audio-capture", "Failed to start audio capture"),
    ("ERROR: Device is unauthorized:\nERROR:     -->   (usb)  R58M  unauthorized",
     "unauthorized", "Device is unauthorized:"),
    ("ERROR: Could not find any ADB device", "no-device", "Could not find any ADB device"),
    ("ERROR: Recording to WAV file requires a RAW audio stream (try with --audio-codec=raw)",
     "options", "Recording to WAV file requires a RAW audio stream (try with --audio-codec=raw)"),
    ("INFO: Renderer: direct3d\nERROR: Something new", "", "Something new"),
])
def test_scrcpy_s_own_words_say_why(output, kind, error):
    assert scrcpy_failure(output) == {"kind": kind, "error": error}


def test_a_retry_line_is_not_a_failure():
    found = scrcpy_failure("[server] WARN: Failed to start audio capture, retrying...\n" + DEVICE)
    assert found["kind"] == ""


# ---- started, or not -------------------------------------------------------------
def test_started_means_it_reached_the_device_and_kept_running(scrcpy):
    scrcpy.play({"lines": ["scrcpy 5.0.1 <https://github.com/Genymobile/scrcpy>", DEVICE],
                 "run": 20})
    session = launch_scrcpy("X", ScrcpyOptions(no_window=True), scrcpy_path=scrcpy.path,
                            adb_path=scrcpy.adb, capture=True, in_job=True)
    try:
        seen = []
        outcome = session.wait_started(15, 0.5, on_line=seen.append)
        assert outcome["ok"] and outcome["state"] == "started"
        assert outcome["device"] == "[Acme] Head Unit (Android 14)" and DEVICE in seen
        assert session.scrcpy_path == scrcpy.path and session.scrcpy_version == "5.0.1"
        assert scrcpy.calls()[0]["adb"] == scrcpy.adb  # scrcpy runs TurboADB's adb
    finally:
        session.stop(timeout=2)


def test_a_failed_start_is_never_reported_as_started(scrcpy):
    scrcpy.play({"lines": NO_PLAYBACK, "exit": 1})
    session = launch_scrcpy("X", ScrcpyOptions().use_automotive_audio(),
                            scrcpy_path=scrcpy.path, capture=True)
    outcome = session.wait_started(15, 0.5)
    assert outcome["state"] == "failed" and not outcome["ok"]
    assert outcome["exit_code"] == 1 and outcome["kind"] == "audio-unsupported"
    assert outcome["error"].startswith("Audio disabled:")
    assert "Demuxer 'audio'" in outcome["output"] and "TurboADB launched" not in outcome["output"]


def test_a_start_that_never_reaches_the_device_times_out(scrcpy):
    scrcpy.play({"lines": ["INFO: waiting"], "run": 20})
    session = launch_scrcpy("X", ScrcpyOptions(), scrcpy_path=scrcpy.path, capture=True,
                            in_job=True)
    try:
        outcome = session.wait_started(1.0, 0.2)
        assert outcome["state"] == "timeout" and "did not reach the device" in outcome["error"]
    finally:
        session.stop(timeout=2)


def test_every_start_names_the_scrcpy_and_adb_that_run(scrcpy, caplog):
    import logging

    scrcpy.play({"exit": 0})
    with caplog.at_level(logging.INFO, logger="turboadb.scrcpy"):
        session = launch_scrcpy("X", ScrcpyOptions(), scrcpy_path=scrcpy.path,
                                adb_path=scrcpy.adb, capture=True)
        session.wait(10)
    said = " ".join(r.getMessage() for r in caplog.records)
    assert f"scrcpy 5.0.1 ({scrcpy.path})" in said and scrcpy.adb in said
    assert f"scrcpy 5.0.1 ({scrcpy.path})" in session.read_log()


# ---- the audio capture ------------------------------------------------------------
def test_a_capture_records_a_wav_and_delivers_it_live(scrcpy, tmp_path):
    scrcpy.play({"lines": [DEVICE], "wav": True, "run": 20})
    events, pcm = [], []
    out = tmp_path / "car.wav"
    capture = AudioCapture("X", str(out), scrcpy_path=scrcpy.path, adb_path=scrcpy.adb,
                           on_event=events.append, on_pcm=pcm.append, level_interval=0.1)
    started = capture.start(timeout=15, settle=0.3)
    assert started["event"] == "started" and started["device"] == "[Acme] Head Unit (Android 14)"
    assert (started["rate"], started["channels"], started["sample_format"]) == (48000, 2, "s16le")
    end = time.monotonic() + 10
    while time.monotonic() < end and sum(map(len, pcm)) < 48000 * 4 // 2:
        time.sleep(0.05)
    result = capture.stop()
    assert result["event"] == "ended" and result["ok"] and result["reason"] == "stopped"
    kinds = [e["event"] for e in events]
    assert kinds[:2] == ["starting", "log"] and "receiving" in kinds and "level" in kinds
    starting = events[0]
    for arg in AUTOMOTIVE_AUDIO_ARGS + ("--no-video", "--no-window", "--no-audio-playback"):
        assert arg in starting["command"]
    assert starting["command"][starting["command"].index("--audio-codec") + 1] == "raw"
    assert starting["scrcpy"] == {"path": scrcpy.path, "version": "5.0.1"}
    level = next(e for e in events if e["event"] == "level")
    assert 0.45 < level["peak"][0] < 0.55 and 0.3 < level["rms"][0] < 0.4  # a half-scale tone
    with wave.open(str(out)) as wav:  # finished: its header has the sizes
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (48000, 2, 2)
        assert wav.getnframes() * 4 >= sum(map(len, pcm)) > 0
    assert result["bytes"] == sum(map(len, pcm))


def test_the_samples_are_served_on_a_local_port(scrcpy, tmp_path):
    scrcpy.play({"lines": [DEVICE], "wav": True, "run": 20})
    capture = AudioCapture("X", str(tmp_path / "a.wav"), scrcpy_path=scrcpy.path,
                           adb_path=scrcpy.adb, pcm_port=0)
    started = capture.start(timeout=15, settle=0.3)
    try:
        with socket.create_connection(("127.0.0.1", started["pcm_port"]), timeout=10) as client:
            got = b""
            while len(got) < 19200:
                chunk = client.recv(65536)
                assert chunk, "the port closed"
                got += chunk
    finally:
        capture.stop()
    assert len(got) >= 19200


def test_a_capture_ends_by_itself_after_its_duration(scrcpy, tmp_path):
    scrcpy.play({"lines": [DEVICE], "wav": True, "run": 30})
    capture = AudioCapture("X", str(tmp_path / "d.wav"), scrcpy_path=scrcpy.path,
                           adb_path=scrcpy.adb, duration=1.0, level_interval=0)
    capture.start(timeout=15, settle=0.3)
    result = capture.wait(20)
    assert result and result["ok"] and result["reason"] == "duration"


def test_a_device_without_playback_audio_raises_scrcpy_s_reason(scrcpy, tmp_path):
    scrcpy.play({"lines": NO_PLAYBACK, "exit": 1})
    events = []
    capture = AudioCapture("X", str(tmp_path / "n.wav"), scrcpy_path=scrcpy.path,
                           adb_path=scrcpy.adb, on_event=events.append)
    with pytest.raises(AudioCaptureError) as caught:
        capture.start(timeout=15, settle=0.3)
    assert caught.value.audio_unavailable and caught.value.exit_code == 1
    assert "before Android 13" in str(caught.value)
    assert events[-1]["event"] == "failed" and events[-1]["kind"] == "audio-unsupported"
    assert "started" not in [e["event"] for e in events]


def test_opus_is_scrcpy_s_own_codec_and_has_no_live_samples(scrcpy, tmp_path):
    capture = AudioCapture("X", str(tmp_path / "o.opus"), format="opus")
    args = capture.options().to_args()
    assert "--audio-codec" not in args and "--record-format" in args
    assert args[args.index("--record-format") + 1] == "opus"
    with pytest.raises(ValueError):
        AudioCapture("X", format="opus", pcm_port=0)


def test_a_wav_ended_abruptly_gets_its_sizes(tmp_path):
    import struct

    path = tmp_path / "cut.wav"
    header = (b"RIFF" + struct.pack("<I", 36) + b"WAVE" + b"fmt "
              + struct.pack("<IHHIIHH", 16, 1, 2, 48000, 192000, 4, 16)
              + b"data" + struct.pack("<I", 0))
    path.write_bytes(header + b"\x01\x00\x02\x00" * 480 + b"\x01")  # a torn last frame
    assert finish_wav(str(path))
    with wave.open(str(path)) as wav:
        assert wav.getnframes() == 480
    assert not finish_wav(str(path))  # already right


def test_levels_are_per_channel():
    import struct

    pcm = struct.pack("<4h", 16384, -32768, -16384, 0)
    peak, rms = levels(pcm)
    assert peak == [0.5, 1.0] and rms[0] == 0.5


# ---- the commands -----------------------------------------------------------------
def test_turboadb_audio_json_is_one_event_a_line(scrcpy, tmp_path, capsys):
    scrcpy.play({"lines": [DEVICE], "wav": True, "run": 30})
    out = tmp_path / "cli.wav"
    code = cli.main(["audio", "-s", "X", "--adb-path", scrcpy.adb, "--scrcpy-path", scrcpy.path,
                     "--out", str(out), "--duration", "1", "--json"])
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert code == 0, events
    kinds = [e["event"] for e in events]
    assert kinds[0] == "starting" and "started" in kinds and kinds[-1] == "ended"
    assert "level" in kinds and events[-1]["ok"] and events[-1]["reason"] == "duration"
    assert os.path.getsize(out) > 44


def test_turboadb_audio_says_why_and_exits_4_without_audio(scrcpy, tmp_path, capsys):
    scrcpy.play({"lines": NO_PLAYBACK, "exit": 1})
    code = cli.main(["audio", "-s", "X", "--adb-path", scrcpy.adb, "--scrcpy-path", scrcpy.path,
                     "--out", str(tmp_path / "x.wav"), "--json"])
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.strip()]
    assert code == 4
    assert events[-1]["event"] == "failed" and "before Android 13" in events[-1]["error"]


def test_turboadb_scrcpy_reports_scrcpy_s_error_not_started(scrcpy, capsys):
    scrcpy.play({"lines": NO_PLAYBACK, "exit": 1})
    code = cli.main(["scrcpy", "-s", "X", "--adb-path", scrcpy.adb, "--scrcpy-path", scrcpy.path,
                     "--automotive-audio"])
    said = capsys.readouterr()
    assert code == 4 and "started" not in said.out
    assert "scrcpy did not start (exit code 1): Audio disabled" in said.err
    assert "--audio-source=playback --audio-dup --require-audio" in said.err
    assert "--audio-buffer" not in said.err


def test_turboadb_scrcpy_json_once_started(scrcpy, capsys):
    scrcpy.play({"lines": [DEVICE], "run": 20})
    code = cli.main(["scrcpy", "-s", "X", "--adb-path", scrcpy.adb, "--scrcpy-path", scrcpy.path,
                     "--json", "--start-timeout", "15"])
    doc = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    try:
        assert code == 0 and doc["ok"] and doc["event"] == "started"
        assert doc["result"]["pid"] == doc["pid"] and doc["scrcpy"]["version"] == "5.0.1"
    finally:
        from turboadb.scrcpy import stop_all

        stop_all(timeout=2)


@pytest.mark.parametrize("argv", [
    ["scrcpy", "--automotive-audio", "--no-audio"],
    ["scrcpy", "--automotive-audio", "--audio-source=mic"],
    ["audio", "--format", "opus", "--pcm-port", "0"],
    ["audio", "--duration", "0"],
])
def test_options_that_cannot_work_together_are_refused(argv, capsys):
    assert cli.main(argv) == 2
    assert "ERROR:" in capsys.readouterr().err


# ---- 6.6.0: the pipe, raw samples on stdout, another rate ---------------------------
def test_scrcpy_records_into_a_pipe_not_a_growing_file(scrcpy, tmp_path):
    scrcpy.play({"lines": [DEVICE], "wav": True, "run": 20})
    events = []
    capture = AudioCapture("X", str(tmp_path / "p.wav"), scrcpy_path=scrcpy.path,
                           adb_path=scrcpy.adb, on_event=events.append, level_interval=0)
    started = capture.start(timeout=15, settle=0.3)
    time.sleep(0.6)
    result = capture.stop()
    assert started["record_to"] == "pipe" and events[0]["record_to"] == "pipe"
    record = events[0]["command"][events[0]["command"].index("--record") + 1]
    assert record != str(tmp_path / "p.wav") and not os.path.isfile(record)
    assert result["ok"] and result["bytes"] > 0
    with wave.open(str(tmp_path / "p.wav")) as wav:
        assert wav.getnframes() * 4 == result["bytes"]


def test_a_scrcpy_that_cannot_open_the_pipe_records_to_a_file_instead(scrcpy, tmp_path):
    scrcpy.play({"lines": [DEVICE], "wav": True, "run": 20, "pipe_fails": True})
    events = []
    capture = AudioCapture("X", str(tmp_path / "f.wav"), scrcpy_path=scrcpy.path,
                           adb_path=scrcpy.adb, on_event=events.append, level_interval=0)
    started = capture.start(timeout=15, settle=0.3)
    time.sleep(0.6)
    result = capture.stop()
    assert started["record_to"] == "file" and result["ok"] and result["bytes"] > 0
    warning = next(e for e in events if e["event"] == "warning")
    assert warning["code"] == "pipe-unavailable" and "Failed to open output file" in warning["message"]
    recorded = [e for e in events if e["event"] == "starting"][-1]["command"]
    temporary = recorded[recorded.index("--record") + 1]
    assert not os.path.exists(temporary)  # the growing file goes with the capture
    with wave.open(str(tmp_path / "f.wav")) as wav:
        assert wav.getnframes() > 0


def test_the_pipe_can_be_turned_off(scrcpy, tmp_path, monkeypatch):
    monkeypatch.setenv("TURBOADB_AUDIO_PIPE", "0")
    scrcpy.play({"lines": [DEVICE], "wav": True, "run": 20})
    capture = AudioCapture("X", str(tmp_path / "o.wav"), scrcpy_path=scrcpy.path,
                           adb_path=scrcpy.adb, level_interval=0)
    assert capture.start(timeout=15, settle=0.3)["record_to"] == "file"
    capture.stop()


def test_raw_samples_go_to_a_stream_and_no_file_is_made(scrcpy, tmp_path, monkeypatch):
    import io

    monkeypatch.chdir(tmp_path)
    scrcpy.play({"lines": [DEVICE], "wav": True, "run": 20})
    sink = io.BytesIO()
    capture = AudioCapture("X", scrcpy_path=scrcpy.path, adb_path=scrcpy.adb, pcm_out=sink,
                           level_interval=0)
    capture.start(timeout=15, settle=0.3)
    time.sleep(0.6)
    result = capture.stop()
    assert capture.out is None and result["out"] is None
    assert not [name for name in os.listdir(tmp_path) if name.endswith(".wav")]
    assert len(sink.getvalue()) == result["bytes"] > 0 and result["bytes"] % 4 == 0


def test_samples_are_converted_to_the_rate_and_channels_asked_for():
    import struct

    from turboadb.audio import _Convert

    convert = _Convert(16000, 1)
    stereo = b"".join(struct.pack("<hh", 1000, 3000) for _ in range(4800))  # 0.1 s
    mono = convert(stereo) + convert(stereo)
    assert len(mono) // 2 == pytest.approx(3200, abs=2)  # 0.2 s at 16 kHz, mono
    assert set(struct.unpack(f"<{len(mono) // 2}h", mono)) == {2000}
    assert _Convert(48000, 2)(stereo) is stereo


def test_a_program_reads_raw_pcm_from_stdout_and_ends_it_by_closing_stdin(scrcpy, tmp_path):
    """The way a program that holds TurboADB runs it: a process of its own,
    samples on stdout,
    one JSON event a line on stderr, stopped by closing its stdin; nothing
    of scrcpy is left running."""
    import subprocess

    from fakeadb import alive

    scrcpy.play({"lines": [DEVICE], "wav": True, "run": 60})
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ, PYTHONPATH=root, TURBOADB_AUTO_FETCH="0",
               HOME=str(tmp_path), USERPROFILE=str(tmp_path))
    import threading

    proc = subprocess.Popen(
        [sys.executable, "-m", "turboadb", "audio", "-s", "X", "--adb-path", scrcpy.adb,
         "--scrcpy-path", scrcpy.path, "--pcm-out", "-", "--json"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
        cwd=str(tmp_path))
    said = []
    reader = threading.Thread(target=lambda: said.append(proc.stderr.read()), daemon=True)
    try:
        got = b""
        # 3 s of samples before stderr is read at all: a reader that is slow
        # with the events (their pipe fills up) must not stall the samples
        want = 48000 * 4 * 3
        deadline = time.monotonic() + 30
        while len(got) < want and time.monotonic() < deadline:
            chunk = proc.stdout.read1(65536)
            if not chunk:
                break
            got += chunk
        reader.start()
        assert len(got) >= want
        proc.stdin.close()  # the program is done
        rest = proc.stdout.read()
        code = proc.wait(20)
        reader.join(10)
        events = [json.loads(line) for line in said[0].decode().splitlines()
                  if line.startswith("{")]
    finally:
        if proc.poll() is None:
            proc.kill()
    assert code == 0, events
    kinds = [e["event"] for e in events]
    assert kinds[0] == "starting" and "started" in kinds and events[-1]["event"] == "ended"
    started = next(e for e in events if e["event"] == "started")
    assert (started["rate"], started["channels"], started["sample_format"]) == (48000, 2, "s16le")
    assert started["audio_source"] == "playback" and started["out"] is None
    assert events[-1]["ok"] and events[-1]["reason"] == "stopped"
    assert (len(got) + len(rest)) == events[-1]["bytes"]
    assert os.listdir(tmp_path) == [] or all(not n.endswith(".wav") for n in os.listdir(tmp_path))
    fake_pid = scrcpy.calls()[-1]["pid"]
    assert not alive(fake_pid)
