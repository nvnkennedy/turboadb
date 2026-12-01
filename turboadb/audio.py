"""
A device's playback audio through scrcpy, with no window and no video: the
automotive audio of head units, for a program that holds TurboADB and for
``turboadb audio``.

scrcpy runs with exactly the configuration confirmed on the head units::

    --audio-source=playback --audio-dup --require-audio --audio-buffer=50

(:data:`turboadb.config.AUTOMOTIVE_AUDIO_ARGS`), plus ``--no-video
--no-window --no-control``, ``--no-audio-playback`` (unless *play*), and
where to record:

* ``format="wav"`` (the default): ``--audio-codec raw``: uncompressed PCM,
  signed 16-bit little-endian, 48 kHz, stereo (what scrcpy's raw audio always
  is).  scrcpy records into a pipe TurboADB owns (``\\\\.\\pipe\\…`` on
  Windows, a FIFO elsewhere), so nothing piles up on disk however long it
  runs, and TurboADB hands the samples on as they come: to *pcm_out* (stdout
  or a file: raw, no header), to *on_pcm*, as ``level`` events, to every
  client of a 127.0.0.1 TCP port (*pcm_port*), and into *out* (a WAV
  TurboADB writes).  *rate* / *channels* convert them on the way.  A scrcpy
  that cannot open the pipe makes the capture start again recording to a
  file it reads as it grows (a ``warning`` event says so).
* ``format="opus"``: scrcpy's own default codec (Opus), nothing added to the
  four options; scrcpy writes *out* itself; small, and no live samples (they
  would have to be decoded first).

Each step is an event, a dict with ``"event"`` and ``"time"`` (epoch
seconds), given to *on_event*: ``starting``, ``started``, ``receiving``,
``level``, ``log``, ``warning``, ``failed`` and ``ended`` (see
:class:`AudioCapture`).  A scrcpy that fails reports its own words, never
"started": :meth:`AudioCapture.start` raises :class:`AudioCaptureError`.

    from turboadb.audio import AudioCapture

    cap = AudioCapture("R58M12345", out="drive.wav", on_event=print)
    cap.start()          # returns once scrcpy really captures, else raises
    ...
    result = cap.stop()  # the WAV is finished; result is the "ended" event
"""

from __future__ import annotations

import array
import math
import os
import secrets
import socket
import struct
import sys
import tempfile
import threading
import time
from typing import Callable, Optional

from .config import ScrcpyOptions
from .exceptions import ScrcpyError
from .scrcpy import AUDIO_FAILURES, ScrcpySession, launch_scrcpy, scrcpy_failure

FORMATS = ("wav", "opus")
# scrcpy's raw audio: always this (the server's AudioConfig).
RATE = 48000
CHANNELS = 2
SAMPLE_FORMAT = "s16le"
FRAME_BYTES = 2 * CHANNELS
# How long after "started" a capture that has delivered no audio at all is
# worth a warning (playback capture delivers silence while nothing plays).
_NO_DATA_WARNING_S = 5.0
# How often the capture looks at scrcpy, its samples and the stop request.
_POLL_S = 0.05
# The failures a pipe scrcpy could not record into ends with: then a file.
_PIPE_FAILURES = ("record",)


class AudioCaptureError(ScrcpyError):
    """scrcpy could not capture the audio.  *kind* says why (see
    :func:`turboadb.scrcpy.scrcpy_failure`; ``"timeout"`` when scrcpy did not
    reach the device in time), *output* is everything scrcpy printed, and
    *event* the ``failed`` event."""

    def __init__(self, message, *, kind="", output="", exit_code=None, event=None):
        super().__init__(message)
        self.kind = kind
        self.output = output
        self.exit_code = exit_code
        self.event = event or {}

    @property
    def audio_unavailable(self) -> bool:
        """True when it is the audio that failed, not the device or scrcpy."""
        return self.kind in AUDIO_FAILURES


# --------------------------------------------------------------------------- #
# WAV: what scrcpy writes, and what TurboADB writes
# --------------------------------------------------------------------------- #
def _wav_layout(head: bytes) -> Optional[dict]:
    """``{"data_offset", "channels", "rate", "bits"}`` of a WAV file's start,
    or None while the header is not all there yet."""
    if len(head) < 12 or head[:4] not in (b"RIFF", b"RF64") or head[8:12] != b"WAVE":
        return None
    pos, layout = 12, {"channels": CHANNELS, "rate": RATE, "bits": 16}
    while pos + 8 <= len(head):
        chunk, size = head[pos:pos + 4], struct.unpack_from("<I", head, pos + 4)[0]
        if chunk == b"data":
            layout["data_offset"] = pos + 8
            return layout
        if chunk == b"fmt ":
            if pos + 8 + 16 > len(head):
                return None
            _tag, channels, rate, _rate_bytes, _align, bits = struct.unpack_from(
                "<HHIIHH", head, pos + 8)
            layout.update(channels=channels, rate=rate, bits=bits)
        pos += 8 + size + (size & 1)
    return None


def finish_wav(path: str) -> bool:
    """Write the sizes into the header of the WAV at *path* when they do not
    match the file (scrcpy or TurboADB ended before it could, or wrote
    placeholders).  Returns True when it changed the file.  Never raises."""
    try:
        size = os.path.getsize(path)
        with open(path, "r+b") as fh:
            head = fh.read(4096)
            layout = _wav_layout(head)
            if layout is None or head[:4] != b"RIFF":
                return False
            offset = layout["data_offset"]
            data = max(0, size - offset)
            data -= data % max(1, layout["channels"] * layout["bits"] // 8)
            riff_ok = struct.unpack_from("<I", head, 4)[0] == size - 8
            data_ok = struct.unpack_from("<I", head, offset - 4)[0] == data
            if riff_ok and data_ok:
                return False
            fh.seek(4)
            fh.write(struct.pack("<I", min(size - 8, 0xFFFFFFFF)))
            fh.seek(offset - 4)
            fh.write(struct.pack("<I", min(data, 0xFFFFFFFF)))
        return True
    except (OSError, struct.error):
        return False


def _wav_header(rate: int, channels: int, data_bytes: int = 0) -> bytes:
    return (b"RIFF" + struct.pack("<I", min(36 + data_bytes, 0xFFFFFFFF)) + b"WAVE" + b"fmt "
            + struct.pack("<IHHIIHH", 16, 1, channels, rate, rate * channels * 2, channels * 2, 16)
            + b"data" + struct.pack("<I", min(data_bytes, 0xFFFFFFFF)))


class _WavWriter:
    """The WAV TurboADB writes: the header first (sizes filled in at the
    end, or by :func:`finish_wav` after a crash), then the samples."""

    def __init__(self, path: str, rate: int, channels: int):
        self.path, self.rate, self.channels = path, rate, channels
        self.bytes = 0
        self._fh = open(path, "wb")
        self._fh.write(_wav_header(rate, channels))

    def write(self, pcm: bytes) -> None:
        if self._fh is not None and pcm:
            self._fh.write(pcm)
            self.bytes += len(pcm)

    def close(self) -> None:
        fh, self._fh = self._fh, None
        if fh is None:
            return
        try:
            fh.seek(0)
            fh.write(_wav_header(self.rate, self.channels, self.bytes))
        finally:
            fh.close()


class _WavTail:
    """The samples scrcpy has appended to the WAV file it records since the
    last look (the way without a pipe)."""

    def __init__(self, path: str):
        self.path = path
        self.layout = None
        self._pos = None  # where the next sample is read from
        self.total = 0  # sample bytes delivered so far

    def read(self) -> bytes:
        try:
            with open(self.path, "rb") as fh:
                if self.layout is None:
                    self.layout = _wav_layout(fh.read(4096))
                    if self.layout is None:
                        return b""
                    self._pos = self.layout["data_offset"]
                fh.seek(self._pos)
                data = fh.read()
        except OSError:
            return b""
        frame = max(1, self.layout["channels"] * self.layout["bits"] // 8)
        data = data[: len(data) - len(data) % frame]
        self._pos += len(data)
        self.total += len(data)
        return data

    def close(self) -> None:
        pass


# --------------------------------------------------------------------------- #
# The pipe scrcpy records into
# --------------------------------------------------------------------------- #
def pipe_recording_supported() -> bool:
    """Whether scrcpy can record into a pipe TurboADB owns here (Windows' named
    pipes, POSIX FIFOs).  ``TURBOADB_AUDIO_PIPE=0`` turns it off: scrcpy then
    records to a file TurboADB reads as it grows."""
    if (os.environ.get("TURBOADB_AUDIO_PIPE") or "").strip().lower() in ("0", "no", "off", "false"):
        return False
    if os.name == "nt":
        try:
            import _winapi  # noqa: F401
        except ImportError:
            return False
        return True
    return hasattr(os, "mkfifo")


class _RecordPipe:
    """A pipe whose path scrcpy is given as the file to record to (ffmpeg
    opens it as a file and writes the WAV into it); :meth:`read` hands on
    what arrives."""

    def __init__(self):
        self._closed = threading.Event()
        self._fd = None
        self._handle = None
        self._folder = None
        if os.name == "nt":
            import _winapi

            self.path = r"\\.\pipe\turboadb-audio-%d-%s" % (os.getpid(), secrets.token_hex(6))
            self._handle = _winapi.CreateNamedPipe(
                self.path,
                _winapi.PIPE_ACCESS_INBOUND | _winapi.FILE_FLAG_OVERLAPPED
                | _winapi.FILE_FLAG_FIRST_PIPE_INSTANCE,
                0 | _winapi.PIPE_WAIT,  # PIPE_TYPE_BYTE | PIPE_READMODE_BYTE
                1, 1 << 20, 1 << 20, 0, _winapi.NULL,
            )
        else:
            self._folder = tempfile.mkdtemp(prefix="turboadb-audio-")
            self.path = os.path.join(self._folder, "record.wav")
            os.mkfifo(self.path, 0o600)

    def connect(self, stop: threading.Event) -> bool:
        """Wait until scrcpy opens the pipe (or *stop*): whether it did."""
        if os.name == "nt":
            import _winapi

            ov = _winapi.ConnectNamedPipe(self._handle, overlapped=True)
            try:
                while True:
                    if stop.is_set() or self._closed.is_set():
                        ov.cancel()
                        return False
                    if _winapi.WaitForMultipleObjects([ov.event], False, 100) == _winapi.WAIT_OBJECT_0:
                        break
            finally:
                try:
                    _nbytes, err = ov.GetOverlappedResult(True)
                except OSError:
                    err = -1
            return err in (0, _winapi.ERROR_PIPE_CONNECTED)
        # POSIX: opening the read end waits for a writer; stop() opens the
        # write end itself to let it go
        try:
            self._fd = os.open(self.path, os.O_RDONLY)
        except OSError:
            return False
        return not (stop.is_set() or self._closed.is_set())

    def read(self, stop: threading.Event, size: int = 1 << 16) -> bytes:
        """What has arrived (waiting for something), b"" once scrcpy has
        closed it (or *stop*)."""
        if os.name == "nt":
            import _winapi

            try:
                ov, err = _winapi.ReadFile(self._handle, size, overlapped=True)
            except OSError:
                return b""
            try:
                if err == _winapi.ERROR_IO_PENDING:
                    while _winapi.WaitForMultipleObjects([ov.event], False, 100) != _winapi.WAIT_OBJECT_0:
                        if stop.is_set() or self._closed.is_set():
                            ov.cancel()
                            break
            finally:
                try:
                    nbytes, err = ov.GetOverlappedResult(True)
                except OSError:
                    return b""
            if err not in (0, _winapi.ERROR_MORE_DATA) or not nbytes:
                return b""
            return bytes(ov.getbuffer()[:nbytes])
        try:
            return os.read(self._fd, size) if self._fd is not None else b""
        except OSError:
            return b""

    def close(self) -> None:
        if self._closed.is_set():
            return
        self._closed.set()
        if os.name == "nt":
            import _winapi

            try:
                _winapi.CloseHandle(self._handle)
            except OSError:
                pass
            return
        if self._fd is None:
            # a reader still waiting for scrcpy to open it: let it go
            try:
                fd = os.open(self.path, os.O_WRONLY | os.O_NONBLOCK)
                os.close(fd)
            except OSError:
                pass
        else:
            try:
                os.close(self._fd)
            except OSError:
                pass
        try:
            os.remove(self.path)
            os.rmdir(self._folder)
        except OSError:
            pass


class _PipeWav:
    """The samples of the WAV scrcpy writes into a :class:`_RecordPipe`,
    pumped by a thread of their own; :meth:`read` takes what has come."""

    def __init__(self, pipe: _RecordPipe):
        self.pipe = pipe
        self.layout = None
        self.total = 0
        self._head = bytearray()
        self._data = bytearray()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.ended = threading.Event()
        self._thread = threading.Thread(target=self._pump, name="turboadb-audio-pipe",
                                        daemon=True)
        self._thread.start()

    def _pump(self) -> None:
        try:
            if not self.pipe.connect(self._stop):
                return
            while not self._stop.is_set():
                data = self.pipe.read(self._stop)
                if not data:
                    return
                with self._lock:
                    self._data.extend(data)
        finally:
            self.ended.set()

    def read(self) -> bytes:
        with self._lock:
            data = bytes(self._data)
            self._data.clear()
        if self.layout is None:
            self._head.extend(data)
            self.layout = _wav_layout(bytes(self._head[:65536]))
            if self.layout is None:
                return b""
            data = bytes(self._head[self.layout["data_offset"]:])
            self._head.clear()
        if not data:
            return b""
        frame = max(1, self.layout["channels"] * self.layout["bits"] // 8)
        with self._lock:  # a torn frame waits for its other half
            cut = len(data) - len(data) % frame
            if cut < len(data):
                self._data[:0] = data[cut:]
            data = data[:cut]
        self.total += len(data)
        return data

    def wait_end(self, timeout: float) -> None:
        self.ended.wait(timeout)

    def close(self) -> None:
        self._stop.set()
        self.pipe.close()
        self._thread.join(2.0)


# --------------------------------------------------------------------------- #
# Samples: levels, another rate or channel count
# --------------------------------------------------------------------------- #
def levels(pcm: bytes, channels: int = CHANNELS) -> tuple:
    """``(peak, rms)``: per channel, 0.0 to 1.0, of 16-bit PCM *pcm*."""
    samples = array.array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if sys.byteorder == "big":
        samples.byteswap()
    peak, rms = [], []
    for channel in range(channels):
        values = samples[channel::channels]
        if not values:
            peak.append(0.0)
            rms.append(0.0)
            continue
        peak.append(round(max(abs(min(values)), abs(max(values))) / 32768.0, 4))
        rms.append(round(math.sqrt(sum(v * v for v in values) / len(values)) / 32768.0, 4))
    return peak, rms


class _Convert:
    """scrcpy's 48 kHz stereo as *rate* / *channels* (1 or 2): stereo is
    averaged to mono, another rate is interpolated linearly, across the
    chunks as they come.  Nothing is done when they are scrcpy's own."""

    def __init__(self, rate: int, channels: int):
        self.rate, self.channels = int(rate), int(channels)
        self.identity = self.rate == RATE and self.channels == CHANNELS
        self._step = RATE / float(self.rate)
        self._pos = 0.0
        self._last = None  # the last frame of the previous chunk

    def __call__(self, pcm: bytes) -> bytes:
        if self.identity or not pcm:
            return pcm
        samples = array.array("h")
        samples.frombytes(pcm)
        if sys.byteorder == "big":
            samples.byteswap()
        if self.channels == 1:
            frames = [((samples[i] + samples[i + 1]) // 2,) for i in range(0, len(samples) - 1, 2)]
        else:
            frames = [(samples[i], samples[i + 1]) for i in range(0, len(samples) - 1, 2)]
        if self.rate != RATE:
            frames = self._resample(frames)
        out = array.array("h", [value for frame in frames for value in frame])
        if sys.byteorder == "big":
            out.byteswap()
        return out.tobytes()

    def _resample(self, frames: list) -> list:
        if self._last is not None:
            frames = [self._last] + frames
            pos = self._pos
        else:
            pos = 0.0
        out = []
        last_index = len(frames) - 1
        while pos < last_index:
            i = int(pos)
            fraction = pos - i
            a, b = frames[i], frames[i + 1]
            out.append(tuple(int(round(x + (y - x) * fraction)) for x, y in zip(a, b)))
            pos += self._step
        if frames:
            self._last = frames[-1]
            self._pos = pos - last_index
        return out


# --------------------------------------------------------------------------- #
# The live samples on a local TCP port
# --------------------------------------------------------------------------- #
class _PcmServer:
    """Sends every sample to each client connected to 127.0.0.1:*port*
    (raw s16le, no header).  A client that does not keep up for two seconds
    is dropped; the capture never waits for one longer."""

    def __init__(self, port: int = 0):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.bind(("127.0.0.1", int(port)))
        self._sock.listen(8)
        self._sock.settimeout(0.25)
        self.port = self._sock.getsockname()[1]
        self._clients: list = []
        self._lock = threading.Lock()
        self._closed = False
        self._thread = threading.Thread(target=self._accept, name="turboadb-pcm-port", daemon=True)
        self._thread.start()

    def _accept(self) -> None:
        while not self._closed:
            try:
                client, _addr = self._sock.accept()
            except (socket.timeout, TimeoutError):
                continue
            except OSError:
                return
            client.settimeout(2.0)
            with self._lock:
                self._clients.append(client)

    def send(self, data: bytes) -> None:
        with self._lock:
            clients = list(self._clients)
        for client in clients:
            try:
                client.sendall(data)
            except OSError:
                self._drop(client)

    def _drop(self, client) -> None:
        with self._lock:
            if client in self._clients:
                self._clients.remove(client)
        try:
            client.close()
        except OSError:
            pass

    def close(self) -> None:
        self._closed = True
        try:
            self._sock.close()
        except OSError:
            pass
        with self._lock:
            clients, self._clients = self._clients, []
        for client in clients:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                client.close()
            except OSError:
                pass


# --------------------------------------------------------------------------- #
# The capture
# --------------------------------------------------------------------------- #
def default_output(serial: Optional[str], fmt: str = "wav") -> str:
    """``audio-<serial>-<date>-<time>.<fmt>`` in the current folder."""
    name = "".join(c if c.isalnum() or c in "-_." else "_" for c in (serial or "device"))
    return os.path.abspath(f"audio-{name}-{time.strftime('%Y%m%d-%H%M%S')}.{fmt}")


_TEMP_PREFIX = "turboadb-capture-"


class AudioCapture:
    """The playback audio of one device, through scrcpy.

    *serial* picks the device (None: the only one).  *format* is ``"wav"``
    or ``"opus"`` (see the module).  *out* is the file to save (default, when
    nothing else takes the samples: ``audio-<serial>-<time>.<format>`` in the
    current folder; with *pcm_out* and no *out*, no file).  *pcm_out* is a
    binary stream (``sys.stdout.buffer``) or a path the raw samples are
    written to as they arrive.  *rate* / *channels* (1 or 2) are what the
    samples are delivered as (scrcpy's own: 48000 / 2).  *play* also plays the
    audio on this PC.  *duration* stops it by itself after that many seconds.
    *on_event* gets every event (from a thread of the capture), *on_pcm* the
    samples as they arrive (``bytes``), *level_interval* is how often a
    ``level`` event comes (seconds of audio; 0: none) and *pcm_port* serves the
    samples on 127.0.0.1 (0 picks a free port; None: no port).  *scrcpy_path* /
    *adb_path* / *adb_server_host* / *adb_server_port* are as for
    :func:`turboadb.scrcpy.launch_scrcpy`.  Live samples need ``format="wav"``.

    Events (each also has ``"time"``):

    * ``starting``: ``serial``, ``format``, ``out``, ``record_to`` (``"pipe"``
      or ``"file"``), ``command`` (scrcpy's whole command line), ``scrcpy`` /
      ``adb`` (``{"path", "version"}``: what really runs).
    * ``started``: ``pid``, ``device`` (as scrcpy's server names it),
      ``format``, ``out``, ``rate``, ``channels``, ``sample_format``,
      ``pcm_port``, ``audio_source`` (``"playback"``).  Only once scrcpy has
      reached the device and is still capturing.
    * ``receiving``: the first audio arrived (``after``: seconds after start).
    * ``level``: ``t`` (seconds of audio), ``peak`` and ``rms`` per channel,
      0.0 to 1.0.
    * ``log``: ``line``, a line scrcpy printed.
    * ``warning``: ``code`` (``"no-audio-data"``, ``"pipe-unavailable"``),
      ``message``.
    * ``failed``: ``state`` (``"failed"`` or ``"timeout"``), ``kind``,
      ``error`` (scrcpy's own line), ``exit_code``, ``output``.
    * ``ended``: ``ok``, ``reason`` (``"stopped"``, ``"duration"``,
      ``"output-closed"`` or ``"scrcpy-exit"``), ``exit_code``, ``error``,
      ``kind``, ``out``, ``seconds`` (of audio), ``bytes`` (of the samples
      delivered; of the file for Opus).
    """

    def __init__(
        self,
        serial: Optional[str] = None,
        out: Optional[str] = None,
        *,
        format: str = "wav",
        play: bool = False,
        duration: Optional[float] = None,
        on_event: Optional[Callable[[dict], None]] = None,
        on_pcm: Optional[Callable[[bytes], None]] = None,
        pcm_out=None,
        rate: int = RATE,
        channels: int = CHANNELS,
        level_interval: float = 0.1,
        pcm_port: Optional[int] = None,
        scrcpy_path: Optional[str] = None,
        adb_path: Optional[str] = None,
        adb_server_host: Optional[str] = None,
        adb_server_port: int = 5037,
    ):
        fmt = (format or "wav").lower()
        if fmt not in FORMATS:
            raise ValueError(f"format must be one of {', '.join(FORMATS)}, not {format!r}")
        if fmt != "wav" and (on_pcm is not None or pcm_port is not None or pcm_out is not None):
            raise ValueError("live samples (on_pcm, pcm_out, pcm_port) need format='wav'")
        if int(channels) not in (1, 2):
            raise ValueError("channels must be 1 or 2")
        if not 4000 <= int(rate) <= 192000:
            raise ValueError("rate must be from 4000 to 192000 Hz")
        if fmt != "wav" and (int(rate) != RATE or int(channels) != CHANNELS):
            raise ValueError("rate and channels apply to format='wav' only")
        self.serial = serial
        self.format = fmt
        if out:
            self.out = os.path.abspath(out)
        elif pcm_out is not None or on_pcm is not None or pcm_port is not None:
            self.out = None  # the samples go elsewhere: no file unless asked for
        else:
            self.out = default_output(serial, fmt)
        self.play = bool(play)
        self.duration = duration if duration and duration > 0 else None
        self.on_event = on_event
        self.on_pcm = on_pcm
        self.pcm_out = pcm_out
        self.rate, self.channels = int(rate), int(channels)
        self.level_interval = max(0.0, float(level_interval or 0.0)) if fmt == "wav" else 0.0
        self.pcm_port = pcm_port
        self.scrcpy_path = scrcpy_path
        self.adb_path = adb_path
        self.adb_server_host = adb_server_host
        self.adb_server_port = adb_server_port
        self.session: Optional[ScrcpySession] = None
        self.result: Optional[dict] = None  # the "ended" event, once it has ended
        self.started: Optional[dict] = None  # the "started" event
        self.record_to: Optional[str] = None  # "pipe" or "file", once started
        self._record_path: Optional[str] = None  # what scrcpy was given
        self._source = None
        self._writer: Optional[_WavWriter] = None
        self._pcm_file = None  # a pcm_out path, opened here
        self._server: Optional[_PcmServer] = None
        self._monitor: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._reason = None
        self._done = threading.Event()

    # -- what scrcpy is given ------------------------------------------------
    def options(self, record: Optional[str] = None) -> ScrcpyOptions:
        """The scrcpy options of this capture, recording to *record* (default:
        *out*)."""
        opts = ScrcpyOptions(stay_awake=False, no_control=True, no_video=True, no_window=True)
        opts.use_automotive_audio()
        opts.no_audio_playback = not self.play
        if self.format == "wav":
            opts.audio_codec = "raw"
        opts.record = record or self.out
        opts.record_format = self.format
        return opts

    # -- events --------------------------------------------------------------
    def _emit(self, event: str, **fields) -> dict:
        data = {"event": event, "time": round(time.time(), 3), **fields}
        if self.on_event is not None:
            try:
                self.on_event(data)
            except Exception:
                pass
        return data

    def _log_lines(self, lines) -> None:
        for line in lines:
            if line.strip():
                self._emit("log", line=line)

    # -- start / stop --------------------------------------------------------
    @property
    def running(self) -> bool:
        return self.session is not None and self.session.running and not self._done.is_set()

    @property
    def pid(self) -> Optional[int]:
        return self.session.pid if self.session is not None else None

    def start(self, timeout: float = 30.0, settle: float = 2.0) -> dict:
        """Start scrcpy and return the ``started`` event once it captures.
        Raises :class:`AudioCaptureError` (after a ``failed`` event) when it
        does not: scrcpy's own words are in it.  ADBNotFoundError when there
        is no scrcpy / adb."""
        from .tools import find_adb, find_scrcpy

        if self.session is not None:
            raise ScrcpyError("this capture was started already")
        scrcpy = find_scrcpy(self.scrcpy_path)
        adb = find_adb(self.adb_path)
        if self.out:
            folder = os.path.dirname(self.out)
            if folder:
                os.makedirs(folder, exist_ok=True)
            if os.path.exists(self.out):
                os.remove(self.out)  # the file asked for: never the samples of an earlier run
        if self.pcm_port is not None:
            self._server = _PcmServer(self.pcm_port)
        if isinstance(self.pcm_out, (str, bytes, os.PathLike)):
            self._pcm_file = open(self.pcm_out, "wb")
        try:
            pipe = self.format == "wav" and pipe_recording_supported()
            try:
                return self._start_once(scrcpy, adb, timeout, settle, pipe=pipe)
            except AudioCaptureError as exc:
                if not (pipe and exc.kind in _PIPE_FAILURES):
                    raise
                self._emit("warning", code="pipe-unavailable",
                           message=f"scrcpy could not record into a pipe ({exc}); recording to a "
                                   "file it reads as it grows instead")
                self.session = None
                return self._start_once(scrcpy, adb, timeout, settle, pipe=False)
        except BaseException:
            self._release()
            self._done.set()
            raise

    def _start_once(self, scrcpy, adb, timeout, settle, *, pipe: bool) -> dict:
        if pipe:
            record_pipe = _RecordPipe()
            self._record_path = record_pipe.path
            self._source = _PipeWav(record_pipe)
            self.record_to = "pipe"
        else:
            self.record_to = "file"
            if self.format == "wav" and (self.out is None or self._writes_out()):
                fd, self._record_path = tempfile.mkstemp(prefix=_TEMP_PREFIX, suffix=".wav")
                os.close(fd)
            else:
                self._record_path = self.out
            self._source = _WavTail(self._record_path) if self.format == "wav" else None
        try:
            self.session = launch_scrcpy(
                self.serial, self.options(self._record_path), scrcpy_path=scrcpy,
                adb_server_host=self.adb_server_host, adb_server_port=self.adb_server_port,
                adb_path=adb, capture=True, in_job=True,
            )
        except Exception:
            self._close_source()
            raise
        session = self.session
        self._emit(
            "starting", serial=self.serial, format=self.format, out=self.out,
            record_to=self.record_to, command=list(session.command),
            scrcpy={"path": session.scrcpy_path, "version": session.scrcpy_version},
            adb={"path": session.adb_path, "version": session.adb_version},
        )
        outcome = session.wait_started(timeout, settle, on_line=lambda line: self._log_lines([line]))
        if not outcome["ok"]:
            if session.running:
                session.stop(timeout=3.0)
            self._close_source()
            event = self._emit(
                "failed", state=outcome["state"], kind=outcome.get("kind") or "",
                error=outcome.get("error") or "scrcpy did not start",
                exit_code=outcome.get("exit_code"), output=outcome.get("output") or "",
                device=outcome.get("device"),
            )
            self.result = event
            raise AudioCaptureError(
                event["error"], kind=event["kind"], output=event["output"],
                exit_code=event["exit_code"], event=event)
        if self.format == "wav" and self.out:
            self._writer = _WavWriter(self.out, self.rate, self.channels)
        wav = self.format == "wav"
        self.started = self._emit(
            "started", pid=session.pid, device=outcome.get("device"), format=self.format,
            out=self.out, rate=self.rate if wav else None, channels=self.channels,
            sample_format=SAMPLE_FORMAT if wav else "opus",
            pcm_port=self._server.port if self._server else None, audio_source="playback",
            record_to=self.record_to,
        )
        self._monitor = threading.Thread(target=self._run, name="turboadb-audio", daemon=True)
        self._monitor.start()
        return self.started

    def _writes_out(self) -> bool:
        """Whether TurboADB writes *out* itself (WAV: always, so that *rate* /
        *channels* hold for it too)."""
        return self.format == "wav"

    def stop(self, timeout: float = 5.0) -> Optional[dict]:
        """Stop the capture (scrcpy is asked to quit, so it finishes; ended
        after *timeout* s otherwise) and return the ``ended`` event."""
        if self._reason is None:
            self._reason = "stopped"
        self._stop.set()
        if self.session is not None and self.session.running:
            self.session.stop(timeout=timeout)
        return self.wait(timeout + 10.0)

    def wait(self, timeout: Optional[float] = None) -> Optional[dict]:
        """Wait for the capture to end; the ``ended`` event (None if it has
        not ended within *timeout*)."""
        if self._monitor is not None:
            self._monitor.join(timeout)
        return self.result if self._done.is_set() else None

    def __enter__(self) -> "AudioCapture":
        if self.session is None:
            self.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    # -- while it runs -------------------------------------------------------
    def _close_source(self) -> None:
        source, self._source = self._source, None
        if source is not None:
            try:
                source.close()
            except Exception:
                pass
        if self.record_to == "file" and self._record_path and self._record_path != self.out:
            try:
                os.remove(self._record_path)  # a temporary recording
            except OSError:
                pass

    def _release(self) -> None:
        self._close_source()
        if self._writer is not None:
            try:
                self._writer.close()
            except OSError:
                pass
            self._writer = None
        if self._pcm_file is not None:
            try:
                self._pcm_file.close()
            except OSError:
                pass
            self._pcm_file = None
        if self._server is not None:
            self._server.close()

    def _run(self) -> None:
        session = self.session
        source = self._source
        convert = _Convert(self.rate, self.channels)
        began = time.monotonic()
        frame_bytes = 2 * self.channels
        frames_per_level = int(self.rate * self.level_interval) if self.level_interval else 0
        pending = bytearray()
        audio_frames = 0
        receiving = False
        warned = False
        delivered = 0
        sink = self._pcm_file if self._pcm_file is not None else (
            self.pcm_out if self.pcm_out is not None and hasattr(self.pcm_out, "write") else None)

        def deliver(raw: bytes) -> None:
            nonlocal audio_frames, delivered, sink
            pcm = convert(raw)
            if not pcm:
                return
            delivered += len(pcm)
            if sink is not None:
                try:
                    sink.write(pcm)
                    sink.flush()
                except (OSError, ValueError):
                    # the reader went away (it ended, or closed our stdout)
                    sink = None
                    if self._reason is None:
                        self._reason = "output-closed"
                    self._stop.set()
                    threading.Thread(target=session.stop, name="turboadb-audio-stop",
                                     daemon=True).start()
            if self._writer is not None:
                try:
                    self._writer.write(pcm)
                except OSError:
                    pass
            if self.on_pcm is not None:
                try:
                    self.on_pcm(pcm)
                except Exception:
                    pass
            if self._server is not None:
                self._server.send(pcm)
            if frames_per_level:
                pending.extend(pcm)
                size = frames_per_level * frame_bytes
                while len(pending) >= size:
                    chunk = bytes(pending[:size])
                    del pending[:size]
                    audio_frames += frames_per_level
                    peak, rms = levels(chunk, self.channels)
                    self._emit("level", t=round(audio_frames / self.rate, 3), peak=peak, rms=rms)

        code = None
        try:
            while True:
                self._log_lines(session.new_lines())
                if source is not None:
                    raw = source.read()
                    got = source.total > 0
                else:
                    raw = b""
                    got = bool(self.out) and os.path.exists(self.out) and os.path.getsize(self.out) > 0
                if got and not receiving:
                    receiving = True
                    self._emit("receiving", after=round(time.monotonic() - began, 3))
                deliver(raw)
                if not receiving and not warned and time.monotonic() - began > _NO_DATA_WARNING_S:
                    warned = True
                    self._emit("warning", code="no-audio-data",
                               message=f"no audio has arrived {_NO_DATA_WARNING_S:g} s after the "
                                       "start (scrcpy is running)")
                if (self.duration is not None and not self._stop.is_set()
                        and time.monotonic() - began >= self.duration):
                    self._reason = "duration"
                    self._stop.set()
                    threading.Thread(target=session.stop, name="turboadb-audio-stop",
                                     daemon=True).start()
                code = session._proc.poll()
                if code is not None:
                    break
                time.sleep(_POLL_S)
            # what was written up to the end
            self._log_lines(session._follower.rest())
            if isinstance(source, _PipeWav):
                source.wait_end(2.0)
            if source is not None:
                deliver(source.read())
            self._finish(code, began, delivered)
        finally:
            self._release()
            self._done.set()

    def _finish(self, code, began, delivered) -> None:
        if self.format == "wav":
            data = delivered
            seconds = round(data / float(self.rate * 2 * self.channels), 3)
            if self._writer is not None:
                try:
                    self._writer.close()
                except OSError:
                    pass
                self._writer = None
        else:
            try:
                data = os.path.getsize(self.out)
            except (OSError, TypeError):
                data = 0
            seconds = round(time.monotonic() - began, 3)
        reason = self._reason or "scrcpy-exit"
        error, kind = None, None
        if reason == "scrcpy-exit":
            ended = self.session.outcome(code)
            failure = scrcpy_failure(ended["output"])
            kind = failure["kind"] or ("" if code == 0 else "scrcpy")
            error = failure["error"] or (None if code == 0 else f"scrcpy exited with code {code}")
        ok = reason in ("stopped", "duration", "output-closed") or (code == 0 and not kind)
        self.result = self._emit(
            "ended", ok=ok, reason=reason, exit_code=code, error=error, kind=kind,
            out=self.out, format=self.format, seconds=seconds, bytes=data,
        )
