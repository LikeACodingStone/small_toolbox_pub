from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from .models import (
    AudioFile,
    RESAMPLED_FOLDER_SUFFIX,
    RESAMPLED_OPUS_SUFFIX,
    target_bitrate_auto,
    target_sample_rate_with_limit,
)
from .platform_utils import find_executable


# Hard limits so one damaged file can never hang a scan or conversion forever.
PROBE_TIMEOUT_SECONDS = 60
CONVERT_TIMEOUT_SECONDS = 30 * 60
_POLL_SECONDS = 0.2


class ToolError(RuntimeError):
    pass


class TaskCancelled(RuntimeError):
    pass


def _subprocess_options(low_priority: bool) -> dict[str, object]:
    options: dict[str, object] = {"stdin": subprocess.DEVNULL}
    if os.name == "nt":
        # Without CREATE_NO_WINDOW every ffmpeg/ffprobe call pops up a console
        # window on top of the app when it is started with pythonw.
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if low_priority:
            flags |= getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
        options["creationflags"] = flags
    return options


def _lower_priority(pid: int) -> None:
    # Done after spawning rather than with preexec_fn, which can deadlock the
    # child when the parent process has other threads running.
    if os.name != "nt" and hasattr(os, "setpriority"):
        try:
            os.setpriority(os.PRIO_PROCESS, pid, 10)
        except OSError:
            pass


def run_tool(
    command: list[str],
    timeout: float,
    cancel_event: threading.Event | None = None,
    low_priority: bool = False,
) -> subprocess.CompletedProcess:
    """Run an external tool without ever blocking forever.

    stdin is closed (ffmpeg otherwise reads keystrokes from the terminal and can
    stop the whole program), the process is killed after ``timeout`` seconds,
    and it is killed within a fraction of a second when ``cancel_event`` is set.
    """
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        **_subprocess_options(low_priority),
    )
    if low_priority:
        _lower_priority(process.pid)
    deadline = time.monotonic() + timeout
    while True:
        try:
            stdout, stderr = process.communicate(timeout=_POLL_SECONDS)
            return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
        except subprocess.TimeoutExpired:
            cancelled = cancel_event is not None and cancel_event.is_set()
            if cancelled or time.monotonic() >= deadline:
                process.kill()
                process.communicate()
                if cancelled:
                    raise TaskCancelled("Cancelled")
                raise ToolError(f"{Path(command[0]).name} timed out after {int(timeout)} s")


def require_tools() -> tuple[str, str]:
    ffprobe = find_executable("ffprobe")
    ffmpeg = find_executable("ffmpeg")
    missing = []
    if not ffprobe:
        missing.append("ffprobe")
    if not ffmpeg:
        missing.append("ffmpeg")
    if missing:
        raise ToolError("Missing required tool(s): " + ", ".join(missing))
    return ffprobe, ffmpeg


def probe_audio(
    path: Path,
    ffprobe_path: str | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, object]:
    ffprobe = ffprobe_path or find_executable("ffprobe")
    if not ffprobe:
        raise ToolError("ffprobe was not found in PATH.")

    command = [
        ffprobe,
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=sample_rate,bit_rate,codec_name",
        "-of",
        "json",
        str(path),
    ]
    result = run_tool(command, PROBE_TIMEOUT_SECONDS, cancel_event)
    if result.returncode != 0:
        raise ToolError(result.stderr.strip() or f"ffprobe failed for {path}")

    payload = json.loads(result.stdout or "{}")
    streams = payload.get("streams") or []
    if not streams:
        raise ToolError(f"No audio stream found: {path}")

    stream = streams[0]
    sample_rate_raw = stream.get("sample_rate")
    bitrate_raw = stream.get("bit_rate")

    sample_rate = int(sample_rate_raw) if sample_rate_raw else None
    bitrate_kbps = (int(bitrate_raw) / 1000.0) if bitrate_raw else None

    return {
        "format_name": str(stream.get("codec_name") or path.suffix.lower().lstrip(".")),
        "sample_rate": sample_rate,
        "bitrate_kbps": bitrate_kbps,
    }


def opus_resample_output_root(source_root: Path) -> Path:
    if not source_root.name:
        return source_root / f"resampled{RESAMPLED_FOLDER_SUFFIX}"
    return source_root.with_name(f"{source_root.name}{RESAMPLED_FOLDER_SUFFIX}")


def opus_resample_output_path(path: Path, source_root: Path) -> Path:
    output_root = opus_resample_output_root(source_root)
    try:
        relative_path = path.relative_to(source_root)
    except ValueError:
        relative_path = Path(path.name)
    return output_root / relative_path


def build_audio_file(
    path: Path,
    target_sample_rate: int | None,
    ffprobe_path: str | None = None,
    opus_source_root: Path | None = None,
    cancel_event: threading.Event | None = None,
) -> AudioFile:
    details = probe_audio(path, ffprobe_path=ffprobe_path, cancel_event=cancel_event)
    sample_rate = details["sample_rate"]
    bitrate_kbps = details["bitrate_kbps"]
    output_path = path.with_suffix(".opus")

    if output_path == path:
        if opus_source_root is not None:
            output_path = opus_resample_output_path(path, opus_source_root)
        else:
            output_path = path.with_name(f"{path.stem}{RESAMPLED_OPUS_SUFFIX}")

    chosen_sample_rate = target_sample_rate_with_limit(sample_rate, target_sample_rate)
    target_bitrate = target_bitrate_auto(
        bitrate_kbps,
        path.suffix,
        target_sample_rate_hz=chosen_sample_rate,
        source_sample_rate_hz=sample_rate,
    )

    status = "Ready"
    message = ""
    if output_path.exists():
        status = "Exists"
        message = "Output already exists"

    return AudioFile(
        source_path=path,
        output_path=output_path,
        format_name=str(details["format_name"]),
        sample_rate=sample_rate,
        bitrate_kbps=bitrate_kbps,
        target_sample_rate=chosen_sample_rate,
        target_bitrate=target_bitrate,
        status=status,
        message=message,
    )


def format_file_size(size_bytes: int | None) -> str:
    if size_bytes is None:
        return "unknown"
    size = float(size_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} GB"


def temporary_output_path(output_path: Path) -> Path:
    return output_path.with_name(f"{output_path.name}.part")


def _remove_quietly(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def convert_audio(
    audio: AudioFile,
    overwrite: bool,
    ffmpeg_path: str | None = None,
    cancel_event: threading.Event | None = None,
) -> AudioFile:
    ffmpeg = ffmpeg_path or find_executable("ffmpeg")
    if not ffmpeg:
        raise ToolError("ffmpeg was not found in PATH.")

    if cancel_event is not None and cancel_event.is_set():
        raise TaskCancelled("Cancelled")

    if audio.output_path.exists() and not overwrite:
        audio.status = "Skipped"
        audio.message = "Output already exists"
        return audio

    audio.output_path.parent.mkdir(parents=True, exist_ok=True)
    # Encode into a temporary file and only rename it to the real .opus name on
    # success. A failed, timed-out or cancelled conversion therefore never
    # leaves a truncated .opus behind that the delete step would trust.
    temp_path = temporary_output_path(audio.output_path)
    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(audio.source_path),
        "-map",
        "0:a:0",
        "-ar",
        str(audio.target_sample_rate or 48000),
        "-c:a",
        "libopus",
        "-b:a",
        audio.target_bitrate or "128k",
        "-f",
        "opus",
        str(temp_path),
    ]
    try:
        result = run_tool(command, CONVERT_TIMEOUT_SECONDS, cancel_event, low_priority=True)
    except BaseException:
        _remove_quietly(temp_path)
        raise

    if result.returncode != 0:
        _remove_quietly(temp_path)
        audio.status = "Failed"
        audio.message = result.stderr.strip() or "ffmpeg conversion failed"
        return audio

    if audio.output_path.exists() and not overwrite:
        _remove_quietly(temp_path)
        audio.status = "Skipped"
        audio.message = "Output appeared during conversion"
        return audio
    os.replace(temp_path, audio.output_path)

    try:
        source_size = audio.source_path.stat().st_size
    except OSError:
        source_size = None
    try:
        output_size = audio.output_path.stat().st_size
    except OSError:
        output_size = None

    size_summary = f"{format_file_size(source_size)} -> {format_file_size(output_size)}"
    target_summary = f"target {audio.target_bitrate or 'auto'} @ {audio.target_sample_rate or 48000} Hz"
    audio.status = "Converted"
    if source_size is not None and output_size is not None and output_size > source_size:
        audio.message = f"OK, output larger: {size_summary}; {target_summary}"
    else:
        audio.message = f"OK, size {size_summary}; {target_summary}"
    return audio
