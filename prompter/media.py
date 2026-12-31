"""Video arithmetic and ffmpeg: trimming, speeding up and exporting takes."""

import math
import re
import subprocess
from array import array
from dataclasses import dataclass, replace

from imageio_ffmpeg import get_ffmpeg_exe

EXPORT_FILTER = "MP4 video (*.mp4);;QuickTime movie (*.mov);;Matroska video (*.mkv)"
MAX_SPEED = 2.0
LIMIT_MARGIN = 0.1  # seconds kept free, since containers round durations up

LEVEL_SECONDS = 0.05  # resolution of the loudness envelope
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_SAMPLE_RATE = 8_000
_OUTPUT_FPS = 30
_ALIGN_AUDIO = "aresample=async=1:first_pts=0"  # fills any gap before the microphone started

_SPEECH_RUN = 10  # levels examined to tell speech from clicks and bumps
_TRIM_PADDING = 0.3  # seconds of breathing room around the speech


@dataclass(frozen=True)
class Edit:
    """The part of a take to keep, and how fast to play it."""

    start: float
    end: float
    speed: float = 1.0

    @property
    def duration(self) -> float:
        return (self.end - self.start) / self.speed

    def fit(self, limit: float) -> "Edit":
        """The gentlest whole-percent speed-up that ends within `limit` seconds."""
        needed = (self.end - self.start) / max(limit - LIMIT_MARGIN, LIMIT_MARGIN)
        return replace(self, speed=min(MAX_SPEED, max(1.0, math.ceil(round(needed * 100, 6)) / 100)))


def loudness(path: str) -> list[float]:
    """Mean amplitude of the audio track for every LEVEL_SECONDS."""
    command = [
        get_ffmpeg_exe(), "-v", "error", "-i", path, "-vn", "-af", _ALIGN_AUDIO,
        "-ac", "1", "-ar", str(_SAMPLE_RATE), "-f", "s16le", "-",
    ]  # fmt: skip
    pcm = subprocess.run(command, capture_output=True, creationflags=_NO_WINDOW).stdout
    samples = array("h", pcm[: len(pcm) // 2 * 2])
    step = int(_SAMPLE_RATE * LEVEL_SECONDS)
    return [sum(map(abs, samples[i : i + step])) / step for i in range(0, len(samples) - step + 1, step)]


def shift_audio(source: str, destination: str, seconds: float) -> None:
    """Copy a take with its audio moved later (or earlier, if negative) against the picture."""
    shift = f"adelay={seconds * 1000:.0f}:all=1" if seconds > 0 else f"atrim=start={-seconds},asetpts=PTS-STARTPTS"
    command = [
        get_ffmpeg_exe(), "-y", "-v", "error", "-i", source,
        "-c:v", "copy", "-af", f"{_ALIGN_AUDIO},{shift}", "-c:a", "pcm_s16le",
        destination,
    ]  # fmt: skip
    subprocess.run(command, check=True, capture_output=True, creationflags=_NO_WINDOW)


def suggest_trim(levels: list[float], duration: float) -> tuple[float, float]:
    """Bounds of the speech in a take, ignoring silence and isolated clicks."""
    if not levels:
        return 0.0, duration
    ranked = sorted(levels)
    floor, peak = ranked[len(ranked) // 10], ranked[len(ranked) * 95 // 100]
    threshold = floor + 0.12 * (peak - floor)
    loud = [level > threshold for level in levels]
    speech = [i for i in range(len(loud)) if loud[i] and _in_speech(loud, i)]
    if not speech or peak < 2 * floor:
        return 0.0, duration
    start = max(0.0, speech[0] * LEVEL_SECONDS - _TRIM_PADDING)
    end = min(duration, (speech[-1] + 1) * LEVEL_SECONDS + _TRIM_PADDING)
    return start, end


def _in_speech(loud: list[bool], i: int) -> bool:
    """Whether at least half of the levels just before or after `i` are loud too."""
    after, before = loud[i : i + _SPEECH_RUN], loud[max(0, i - _SPEECH_RUN + 1) : i + 1]
    return max(sum(after), sum(before)) >= _SPEECH_RUN / 2


def export_arguments(source: str, destination: str, edit: Edit) -> list[str]:
    """ffmpeg arguments that render `edit`, keeping the voice at its natural pitch."""
    return [
        "-y", "-v", "error", "-progress", "pipe:1", "-nostats",
        "-ss", f"{edit.start:.3f}", "-t", f"{edit.end - edit.start:.3f}", "-i", source,
        "-vf", f"setpts=PTS/{edit.speed},fps={_OUTPUT_FPS}:start_time=0",
        "-af", f"{_ALIGN_AUDIO},atempo={edit.speed}",
        "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        destination,
    ]  # fmt: skip


def parse_progress(output: str) -> float | None:
    """Seconds rendered so far, from ffmpeg's -progress output."""
    times = re.findall(r"out_time_us=(\d+)", output)
    return int(times[-1]) / 1_000_000 if times else None


def format_time(seconds: float) -> str:
    """Format as m:ss.t, rounding up so that a take never looks shorter than it is."""
    tenths = math.ceil(round(seconds * 10, 3))
    return f"{tenths // 600}:{tenths // 10 % 60:02}.{tenths % 10}"
