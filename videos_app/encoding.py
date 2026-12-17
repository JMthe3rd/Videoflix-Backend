"""Build and execute bounded FFmpeg commands without invoking a shell."""

import subprocess
from pathlib import Path

from django.conf import settings

FFMPEG_PREFIX = [
    "ffmpeg",
    "-hide_banner",
    "-loglevel",
    "error",
    "-nostdin",
    "-y",
]
HLS_OPTIONS = [
    "-map",
    "0:v:0",
    "-map",
    "0:a:0?",
    "-c:v",
    "libx264",
    "-crf",
    "23",
    "-pix_fmt",
    "yuv420p",
    "-force_key_frames",
    "expr:gte(t,n_forced*6)",
    "-c:a",
    "aac",
    "-b:a",
    "128k",
    "-ac",
    "2",
    "-f",
    "hls",
    "-hls_time",
    "6",
    "-hls_playlist_type",
    "vod",
    "-hls_flags",
    "independent_segments",
]


def run_ffmpeg(arguments):
    """Raise on conversion failures and enforce a per-command deadline."""
    subprocess.run(
        [*FFMPEG_PREFIX, *arguments],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        timeout=settings.FFMPEG_TIMEOUT,
    )


def hls_arguments(source, destination, height):
    """Create seekable VOD streams with aligned six-second keyframes."""
    input_options = ["-i", str(source), "-vf", f"scale=-2:{height}"]
    preset = ["-preset", settings.FFMPEG_PRESET]
    output = ["-hls_segment_filename", str(destination / "%03d.ts")]
    return [
        *input_options,
        *HLS_OPTIONS,
        *preset,
        *output,
        str(destination / "index.m3u8"),
    ]


def create_rendition(source, root, resolution, height):
    """Convert one resolution into a private playlist and its TS segments."""
    destination = root / resolution
    destination.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(hls_arguments(source, destination, height))


def create_thumbnail(source, destination):
    """Take the first frame so even very short videos produce a thumbnail."""
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    input_options = ["-i", str(source)]
    output = ["-frames:v", "1", "-vf", "scale=640:-2", str(destination)]
    run_ffmpeg([*input_options, *output])
