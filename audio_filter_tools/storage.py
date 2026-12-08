import logging
import os
import posixpath
import shlex
import shutil
import subprocess
import tempfile
import time
from pathlib import Path, PurePosixPath
from typing import Iterable, List, Optional, Tuple

from .config import SUPPORTED_EXTENSIONS

LOGGER = logging.getLogger(__name__)
ADB_COMMAND_TIMEOUT_SECONDS = 120
ADB_STATE_TIMEOUT_SECONDS = 15
# Windows tools (adb.exe included) fail on paths of 260+ characters (MAX_PATH).
WINDOWS_SAFE_PATH_LENGTH = 240
IS_WINDOWS = os.name == "nt"
_LONG_PREFIX = "\\\\?\\"
_LONG_UNC_PREFIX = "\\\\?\\UNC\\"


class StorageError(RuntimeError):
    pass


def _is_long(path) -> bool:
    return IS_WINDOWS and len(os.path.abspath(str(path))) >= WINDOWS_SAFE_PATH_LENGTH


def _long_form(path) -> str:
    """Windows extended-length form (\\\\?\\ or \\\\?\\UNC\\) of a path."""
    path = os.path.abspath(str(path))
    if path.startswith(_LONG_PREFIX):
        return path
    if path.startswith("\\\\"):
        return _LONG_UNC_PREFIX + path[2:]
    return _LONG_PREFIX + path


def fs_call(func, *paths, **kwargs):
    """Run a file-system call with plain paths, as Windows Explorer would.

    Plain paths are always tried first: writes to the Samba share through the
    \\\\?\\UNC\\ form were refused with "Access is denied". Only when the call
    fails and a path is longer than MAX_PATH is it retried in the extended-length
    form (plain long paths work only when Windows long paths are enabled).
    """
    try:
        return func(*paths, **kwargs)
    except OSError:
        if not any(_is_long(p) for p in paths):
            raise
    LOGGER.debug("Retrying %s with extended-length paths: %s", getattr(func, "__name__", func), paths)
    return func(*(_long_form(p) if _is_long(p) else p for p in paths), **kwargs)


def needs_staging(path: str) -> bool:
    """True when an external tool such as adb.exe cannot open this path directly."""
    return _is_long(path)


def copy_local_file(source: str, target: str) -> None:
    """Copy through a .part file so a failed copy never leaves a truncated song behind."""
    fs_call(os.makedirs, os.path.dirname(os.path.abspath(target)), exist_ok=True)
    partial = target + ".part"
    try:
        fs_call(shutil.copyfile, source, partial)
        fs_call(os.replace, partial, target)
    except BaseException:
        try:
            fs_call(os.remove, partial)
        except OSError:
            pass
        raise


class BaseStorage:
    kind = "base"

    def __init__(self, uri: str):
        self.uri = uri.strip()

    def list_audio_files(self) -> List[str]:
        raise NotImplementedError

    def remove_file(self, path: str) -> None:
        raise NotImplementedError

    def rename_file(self, path: str, new_relative_path: str) -> str:
        raise NotImplementedError

    def copy_file_to(self, source_path: str, target_storage: "BaseStorage", relative_path: str) -> None:
        raise NotImplementedError

    def make_parent(self, relative_path: str) -> None:
        raise NotImplementedError

    def check_writable(self) -> None:
        """Raise StorageError when files cannot be written here."""

    def absolute_for_relative(self, relative_path: str) -> str:
        raise NotImplementedError

    def relative_for_path(self, path: str) -> str:
        raise NotImplementedError


class LocalStorage(BaseStorage):
    kind = "local"

    def __init__(self, uri: str):
        super().__init__(uri)
        self.root = Path(uri).expanduser().resolve()

    def list_audio_files(self) -> List[str]:
        if not self.root.exists():
            raise StorageError(f"Folder does not exist: {self.root}")
        started = time.monotonic()
        LOGGER.info("Scanning local folder: %s", self.root)
        files = []
        visited = 0

        def on_walk_error(exc: OSError) -> None:
            LOGGER.warning("Cannot read folder, skipped: %s", exc)

        for dirpath, _, filenames in os.walk(self.root, onerror=on_walk_error):
            visited += len(filenames)
            for file_name in filenames:
                if Path(file_name).suffix.casefold() in SUPPORTED_EXTENSIONS:
                    files.append(os.path.join(dirpath, file_name))
                    if len(files) % 1000 == 0:
                        LOGGER.info("Local scan progress: %s audio files found under %s", len(files), self.root)
            if visited and visited % 10000 == 0:
                LOGGER.debug("Local scan progress: %s filesystem entries visited under %s", visited, self.root)
        LOGGER.info(
            "Local scan complete: %s audio files found under %s in %.2fs",
            len(files),
            self.root,
            time.monotonic() - started,
        )
        return files

    def remove_file(self, path: str) -> None:
        LOGGER.info("Deleting local file: %s", path)
        fs_call(os.remove, path)

    def rename_file(self, path: str, new_relative_path: str) -> str:
        target_path = self.absolute_for_relative(new_relative_path)
        if os.path.exists(target_path) or (_is_long(target_path) and os.path.exists(_long_form(target_path))):
            raise StorageError(f"Rename target already exists: {target_path}")
        self.make_parent(new_relative_path)
        LOGGER.info("Renaming local file %s -> %s", path, target_path)
        fs_call(os.rename, path, target_path)
        return target_path

    def copy_file_to(self, source_path: str, target_storage: BaseStorage, relative_path: str) -> None:
        if isinstance(target_storage, LocalStorage):
            target_path = target_storage.absolute_for_relative(relative_path)
            LOGGER.info("Copying local file %s -> %s", source_path, target_path)
            copy_local_file(source_path, target_path)
            return
        if isinstance(target_storage, AdbStorage):
            target_storage.make_parent(relative_path)
            LOGGER.info("Pushing local file %s -> %s", source_path, target_storage.absolute_for_relative(relative_path))
            if not needs_staging(source_path):
                target_storage.push_file(source_path, relative_path)
                return
            # adb.exe cannot read paths longer than MAX_PATH: push a short temp copy instead.
            with tempfile.TemporaryDirectory(prefix="aft_") as temp_dir:
                temp_file = os.path.join(temp_dir, "transfer" + Path(source_path).suffix)
                fs_call(shutil.copyfile, source_path, temp_file)
                target_storage.push_file(temp_file, relative_path)
            return
        raise StorageError(f"Unsupported target storage: {target_storage.kind}")

    def make_parent(self, relative_path: str) -> None:
        parent = os.path.dirname(self.absolute_for_relative(relative_path))
        fs_call(os.makedirs, parent, exist_ok=True)

    def check_writable(self) -> None:
        probe = self.root / f".aft_write_test_{os.getpid()}.tmp"
        try:
            with open(probe, "wb") as handle:
                handle.write(b"ok")
            os.remove(probe)
        except OSError as exc:
            LOGGER.error("Write test failed in %s: %s", self.root, exc)
            raise StorageError(
                f"Cannot write to {self.root}: {exc}\n\n"
                "Nothing was copied. The folder or network share is read-only for this "
                "Windows user. Check that you can create a file there in Explorer; for a "
                "Samba share, reconnect the drive with an account that has write access."
            ) from exc

    def absolute_for_relative(self, relative_path: str) -> str:
        return str(self.root / Path(relative_path))

    def relative_for_path(self, path: str) -> str:
        return os.path.relpath(path, self.root).replace(os.sep, "/")


class AdbStorage(BaseStorage):
    kind = "adb"

    def __init__(self, uri: str):
        super().__init__(uri)
        body = uri[4:]
        self.serial: Optional[str] = None
        if body.count(":") >= 1 and not body.startswith("/"):
            serial, remote = body.split(":", 1)
            self.serial = serial or None
            self.root = remote
        else:
            self.root = body
        self.root = self.root.rstrip("/") or "/"
        LOGGER.debug("Initialized ADB storage: serial=%s root=%s", self.serial, self.root)

    def _adb_cmd(self, *args: str) -> List[str]:
        cmd = ["adb"]
        if self.serial:
            cmd.extend(["-s", self.serial])
        cmd.extend(args)
        return cmd

    def _run(self, *args: str, timeout: int = ADB_COMMAND_TIMEOUT_SECONDS) -> str:
        cmd = self._adb_cmd(*args)
        LOGGER.debug("Running ADB command: %s", cmd)
        started = time.monotonic()
        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            raise StorageError("ADB was not found. Install adb and add it to PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            LOGGER.error("ADB command timed out after %ss: %s", timeout, cmd)
            raise StorageError(
                f"ADB command timed out after {timeout}s. Check USB debugging, phone authorization, and the folder path."
            ) from exc
        LOGGER.debug("ADB command finished in %.2fs: %s", time.monotonic() - started, cmd)
        if completed.returncode != 0:
            LOGGER.error("ADB command failed with code %s: %s", completed.returncode, cmd)
            LOGGER.error("ADB stderr: %s", completed.stderr.strip())
            raise StorageError(completed.stderr.strip() or f"ADB command failed: {' '.join(cmd)}")
        return completed.stdout

    def list_audio_files(self) -> List[str]:
        LOGGER.info("Scanning ADB folder: %s", self.root)
        state = self._run("get-state", timeout=ADB_STATE_TIMEOUT_SECONDS).strip()
        LOGGER.info("ADB device state: %s", state)
        name_parts = []
        for ext in sorted(SUPPORTED_EXTENSIONS):
            name_parts.extend(["-iname", f"*{ext}", "-o"])
        name_expr = " ".join(shlex.quote(part) for part in name_parts[:-1])
        command = f"find {shlex.quote(self.root)} -type f \\( {name_expr} \\)"
        started = time.monotonic()
        output = self._run("shell", command, timeout=ADB_COMMAND_TIMEOUT_SECONDS)
        files = [line.strip() for line in output.splitlines() if line.strip()]
        LOGGER.info(
            "ADB scan complete: %s audio files found under %s in %.2fs",
            len(files),
            self.root,
            time.monotonic() - started,
        )
        return files

    def remove_file(self, path: str) -> None:
        LOGGER.info("Deleting ADB file: %s", path)
        # adb joins shell arguments with spaces, so every path must be quoted.
        # Without -f, rm reports a missing file instead of failing silently.
        self._run("shell", f"rm {shlex.quote(path)}")

    def rename_file(self, path: str, new_relative_path: str) -> str:
        target_path = self.absolute_for_relative(new_relative_path)
        quoted_target = shlex.quote(target_path)
        exists = self._run("shell", f"if [ -e {quoted_target} ]; then echo yes; fi").strip()
        if exists:
            raise StorageError(f"Rename target already exists: {target_path}")
        self.make_parent(new_relative_path)
        LOGGER.info("Renaming ADB file %s -> %s", path, target_path)
        self._run("shell", f"mv {shlex.quote(path)} {shlex.quote(target_path)}")
        return target_path

    def copy_file_to(self, source_path: str, target_storage: BaseStorage, relative_path: str) -> None:
        if isinstance(target_storage, AdbStorage):
            target_storage.make_parent(relative_path)
            with tempfile.TemporaryDirectory(prefix="aft_") as temp_dir:
                temp_file = os.path.join(temp_dir, "transfer" + PurePosixPath(relative_path).suffix)
                self.pull_file(source_path, temp_file)
                target_storage.push_file(temp_file, relative_path)
            return
        if isinstance(target_storage, LocalStorage):
            target_path = target_storage.absolute_for_relative(relative_path)
            LOGGER.info("Pulling ADB file %s -> %s", source_path, target_path)
            # Pull into a short local temp file first, then copy it with Python.
            # adb.exe cannot write Windows paths longer than MAX_PATH and is
            # unreliable when writing straight onto a Samba share.
            with tempfile.TemporaryDirectory(prefix="aft_") as temp_dir:
                temp_file = os.path.join(temp_dir, "transfer" + PurePosixPath(relative_path).suffix)
                self.pull_file(source_path, temp_file)
                try:
                    copy_local_file(temp_file, target_path)
                except OSError as exc:
                    hint = ""
                    if _is_long(target_path):
                        hint = (
                            f" (path is {len(target_path)} characters; enable Windows long paths "
                            "or shorten the file name)"
                        )
                    raise StorageError(f"Cannot write {target_path}: {exc}{hint}") from exc
            return
        raise StorageError(f"Unsupported target storage: {target_storage.kind}")

    def pull_file(self, remote_path: str, local_path: str) -> None:
        fs_call(os.makedirs, os.path.dirname(os.path.abspath(local_path)), exist_ok=True)
        self._run("pull", remote_path, local_path)

    def push_file(self, local_path: str, relative_path: str) -> None:
        self._run("push", local_path, self.absolute_for_relative(relative_path))

    def make_parent(self, relative_path: str) -> None:
        parent = posixpath.dirname(self.absolute_for_relative(relative_path))
        self._run("shell", f"mkdir -p {shlex.quote(parent)}")

    def absolute_for_relative(self, relative_path: str) -> str:
        return posixpath.join(self.root, PurePosixPath(relative_path).as_posix())

    def relative_for_path(self, path: str) -> str:
        rel = posixpath.relpath(path, self.root)
        return "." if rel == "." else rel


def storage_from_uri(uri: str) -> BaseStorage:
    uri = uri.strip()
    if not uri:
        raise StorageError("Path is empty")
    if uri.casefold().startswith("adb:"):
        return AdbStorage(uri)
    return LocalStorage(uri)
