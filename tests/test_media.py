import re
import subprocess

import pytest
from imageio_ffmpeg import get_ffmpeg_exe

from prompter.media import (
    LEVEL_SECONDS,
    Edit,
    export_arguments,
    format_time,
    loudness,
    parse_progress,
    shift_audio,
    suggest_trim,
)


def ffmpeg(*arguments):
    return subprocess.run([get_ffmpeg_exe(), *map(str, arguments)], capture_output=True, text=True)


def duration(path):
    hours, minutes, seconds = re.search(r"Duration: (\d+):(\d+):([\d.]+)", ffmpeg("-i", path).stderr).groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


@pytest.fixture(scope="module")
def take(tmp_path_factory):
    """Six seconds of video with a tone, standing in for speech, from 1.5 s to 4.5 s."""
    path = tmp_path_factory.mktemp("media") / "take.mp4"
    tone = "aevalsrc='if(between(t,1.5,4.5),0.4*sin(880*t),0.001*sin(300*t))':d=6"
    result = ffmpeg("-f", "lavfi", "-i", "testsrc=d=6:s=320x180:r=30", "-f", "lavfi", "-i", tone, "-shortest", path)
    assert result.returncode == 0, result.stderr
    return str(path)


@pytest.mark.parametrize("length, limit, speed", [(64, 60, 1.07), (50, 60, 1.0), (300, 60, 2.0), (59.95, 60, 1.01)])
def test_fit_picks_the_gentlest_speed_within_the_limit(length, limit, speed):
    assert Edit(0, length).fit(limit).speed == pytest.approx(speed)


def test_trim_suggestion_finds_speech(take):
    start, end = suggest_trim(loudness(take), 6.0)
    assert start == pytest.approx(1.2, abs=0.11)
    assert end == pytest.approx(4.8, abs=0.11)


def test_trim_suggestion_ignores_clicks():
    levels = [10.0] * 200
    levels[60:140] = [1000.0] * 80
    levels[5] = levels[195] = 5000.0
    start, end = suggest_trim(levels, 200 * LEVEL_SECONDS)
    assert (start, end) == pytest.approx((2.7, 7.3))


@pytest.mark.parametrize("levels", [[], [0.0] * 100, [50.0] * 100])
def test_trim_suggestion_keeps_everything_without_clear_speech(levels):
    assert suggest_trim(levels, 5.0) == (0.0, 5.0)


@pytest.mark.parametrize("shift", [0.2, -0.2])
def test_shifting_audio_moves_the_sound_but_not_the_picture(take, tmp_path, shift):
    shifted = str(tmp_path / "shifted.mkv")
    shift_audio(take, shifted, shift)
    before, after = suggest_trim(loudness(take), 6.0), suggest_trim(loudness(shifted), 6.0)
    assert after == pytest.approx((before[0] + shift, before[1] + shift), abs=0.06)
    assert duration(shifted) == pytest.approx(6.0 + max(shift, 0), abs=0.07)  # nothing is cut off


@pytest.mark.parametrize("extension", ["mp4", "mov", "mkv"])
def test_export_trims_and_speeds_up(take, tmp_path, extension):
    output, edit = tmp_path / f"out.{extension}", Edit(1.0, 5.0, 1.08)
    result = ffmpeg(*export_arguments(take, str(output), edit))
    assert result.returncode == 0, result.stderr
    assert duration(output) == pytest.approx(edit.duration, abs=0.07)
    assert parse_progress(result.stdout) == pytest.approx(edit.duration, abs=0.1)


def test_export_fitted_to_a_limit_is_within_it(take, tmp_path):
    output = tmp_path / "out.mp4"
    ffmpeg(*export_arguments(take, str(output), Edit(0, 6).fit(5)))
    assert duration(output) <= 5


@pytest.mark.parametrize("seconds, text", [(0, "0:00.0"), (59.95, "1:00.0"), (61.21, "1:01.3"), (605, "10:05.0")])
def test_format_time(seconds, text):
    assert format_time(seconds) == text
