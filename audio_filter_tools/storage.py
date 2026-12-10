import logging
import os
import posixpath
import shlex
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Dict, Iterator, List, Optional, Tuple

from .config import SUPPORTED_EXTENSIONS

LOGGER = logging.getLogger(__name__)
ADB_COMMAND_TIMEOUT_SECONDS = 120
ADB_STATE_TIMEOUT_SECONDS = 15
# read_heads() batches: keep the adb command line and the reply size bounded.
ADB_HEAD_SCRIPT_CHARS = 30000
ADB_HEAD_BATCH_BYTES = 48 * 1024 * 1024
# Windows tools (adb.exe included) fail on paths of 260+ characters (MAX_PATH).
WINDOWS_SAFE_PATH_LENGTH = 240
IS_WINDOWS = os.name == "nt"
_LONG_PREFIX = "\\\\?\\"
_LONG_UNC_PREFIX = "\\\\?\\UNC\\"


class StorageError(RuntimeError):
    pass


@dataclass
class Head:
    """The first bytes of a file, as read by read_heads()."""

    data: bytes
    size: int
    error: Optional[str] = None


@dataclass
class LocationInfo:
    """What a folder path points at, for the folder cards in the UI."""

    kind: str  # "empty", "adb", "network" or "local"
    title: str
    chip: str
    detail: str = ""


def _network_mount_source(path: str) -> Optional[Tuple[str, str]]:
    """Linux: (fstype, source) when path lives on a network mount, else None."""
    try:
        with open("/proc/mounts", encoding="utf-8", errors="replace") as handle:
            mounts = [line.split()[:3] for line in handle if len(line.split()) >= 3]
    except OSError:
        return None
    path = os.path.abspath(path)
    best = None
    for source, mount_point, fstype in mounts:
        mount_point = mount_point.replace("\\040", " ")
        if path == mount_point or path.startswith(mount_point.rstrip("/") + "/"):
            if best is None or len(mount_point) > len(best[1]):
                best = (source, mount_point, fstype)
    if best and best[2] in {"cifs", "smb3", "smbfs", "nfs", "nfs4", "fuse.sshfs"}:
        return best[2], best[0]
    return None


def location_info(uri: str, resolve: bool = True) -> LocationInfo:
    """Describe a folder path. resolve=False skips the slow network lookup of mapped drives."""
    uri = uri.strip()
    if not uri:
        return LocationInfo("empty", "Not set", "")
    if uri.casefold().startswith("adb:"):
        storage = AdbStorage(uri)
        return LocationInfo("adb", "Phone", "ADB", storage.serial or "")
    if uri.startswith(("\\\\", "//")):
        return LocationInfo("network", "Network share", "SAMBA", "")
    if IS_WINDOWS and len(uri) >= 2 and uri[1] == ":":
        try:
            import ctypes

            drive_type = ctypes.windll.kernel32.GetDriveTypeW(uri[:2] + "\\")
        except Exception:  # pragma: no cover - only on unusual Windows setups
            drive_type = 0
        if drive_type == 4:  # DRIVE_REMOTE: a mapped network drive
            resolved = ""
            if resolve:
                try:
                    resolved = str(Path(uri).resolve())
                except OSError:
                    resolved = ""
            if resolved.startswith("\\\\"):
                resolved = "\\\\" + "\\".join(resolved[2:].split("\\")[:2])
            return LocationInfo("network", "Network share", "SAMBA", resolved)
        return LocationInfo("local", "Local folder", "LOCAL", "")
    if not IS_WINDOWS:
        mount = _network_mount_source(os.path.expanduser(uri))
        if mount:
            fstype, source = mount
            chip = "NFS" if fstype.startswith("nfs") else "SAMBA"
            return LocationInfo("network", "Network share", chip, source)
    return LocationInfo("local", "Local folder", "LOCAL", "")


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

    def read_heads(self, requests: Dict[str, int], control=None) -> Iterator[Tuple[str, Head]]:
        """Yield (path, Head) with up to the requested number of leading bytes of each file."""
        raise NotImplementedError

    def fetch_file(self, path: str, local_path: str) -> None:
        """Copy one song to a local (temporary) file."""
        raise NotImplementedError

    def replace_file(self, path: str, local_path: str) -> None:
        """Overwrite an existing song with a local file, without leaving a half-written song."""
        raise NotImplementedError

    def absolute_for_relative(self, relative_path: str) -> str:
        raise NotImplementedError

    def relative_for_path(self, path: str) -> str:
        raise NotImplementedError

    def list_tree(self) -> Tuple[List[Tuple[str, int]], List[str]]:
        """Every file as (path, size in bytes; -1 if unknown) and every sub-folder path.

        Hidden folders (name starting with ".") are not entered.
        """
        raise NotImplementedError

    def make_dirs(self, relative_paths: List[str]) -> None:
        """Create these folders (and their parents); existing ones are fine."""
        raise NotImplementedError

    def remove_empty_dir(self, relative_path: str) -> bool:
        """Remove the folder if it is empty. True when it was removed."""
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

    def read_heads(self, requests: Dict[str, int], control=None) -> Iterator[Tuple[str, Head]]:
        for path, length in requests.items():
            if control:
                control.checkpoint()
            try:
                with fs_call(open, path, "rb") as handle:
                    size = os.fstat(handle.fileno()).st_size
                    data = handle.read(length)
            except OSError as exc:
                yield path, Head(b"", -1, str(exc))
                continue
            yield path, Head(data, size)

    def fetch_file(self, path: str, local_path: str) -> None:
        fs_call(shutil.copyfile, path, local_path)

    def replace_file(self, path: str, local_path: str) -> None:
        try:
            copy_local_file(local_path, path)
        except OSError as exc:
            raise StorageError(f"Cannot write {path}: {exc}") from exc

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

    def list_tree(self) -> Tuple[List[Tuple[str, int]], List[str]]:
        if not self.root.is_dir():
            raise StorageError(f"Folder does not exist: {self.root}")
        started = time.monotonic()
        files: List[Tuple[str, int]] = []
        dirs: List[str] = []

        def on_walk_error(exc: OSError) -> None:
            LOGGER.warning("Cannot read folder, skipped: %s", exc)

        for dirpath, dirnames, filenames in os.walk(self.root, onerror=on_walk_error):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            dirs.extend(os.path.join(dirpath, d) for d in dirnames)
            for file_name in filenames:
                path = os.path.join(dirpath, file_name)
                try:
                    size = fs_call(os.path.getsize, path)
                except OSError:
                    size = -1
                files.append((path, size))
        LOGGER.info(
            "Local tree scan: %s files, %s folders under %s in %.2fs",
            len(files), len(dirs), self.root, time.monotonic() - started,
        )
        return files, dirs

    def make_dirs(self, relative_paths: List[str]) -> None:
        for relative_path in relative_paths:
            fs_call(os.makedirs, self.absolute_for_relative(relative_path), exist_ok=True)

    def remove_empty_dir(self, relative_path: str) -> bool:
        try:
            fs_call(os.rmdir, self.absolute_for_relative(relative_path))
        except OSError:
            return False
        LOGGER.info("Removed empty local folder: %s", relative_path)
        return True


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
        return self._run_raw(*args, timeout=timeout).decode("utf-8", errors="replace")

    def _run_raw(self, *args: str, timeout: float = ADB_COMMAND_TIMEOUT_SECONDS, log_cmd: bool = True) -> bytes:
        cmd = self._adb_cmd(*args)
        shown = cmd if log_cmd else cmd[:3] + ["<script>"]
        LOGGER.debug("Running ADB command: %s", shown)
        started = time.monotonic()
        try:
            completed = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            raise StorageError("ADB was not found. Install adb and add it to PATH.") from exc
        except subprocess.TimeoutExpired as exc:
            LOGGER.error("ADB command timed out after %ss: %s", timeout, cmd)
            raise StorageError(
                f"ADB command timed out after {timeout:.0f}s. Check USB debugging, phone authorization, and the folder path."
            ) from exc
        LOGGER.debug("ADB command finished in %.2fs: %s", time.monotonic() - started, shown)
        if completed.returncode != 0:
            stderr = completed.stderr.decode("utf-8", errors="replace").strip()
            LOGGER.error("ADB command failed with code %s: %s", completed.returncode, shown)
            LOGGER.error("ADB stderr: %s", stderr)
            raise StorageError(stderr or f"ADB command failed: {' '.join(shown)}")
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

    def fetch_file(self, path: str, local_path: str) -> None:
        self.pull_file(path, local_path)

    def replace_file(self, path: str, local_path: str) -> None:
        # Push next to the song first, then rename over it: an interrupted push
        # leaves only the temporary file behind, never a broken song.
        partial = path + ".aft_part"
        self._run("push", local_path, partial)
        self._run("shell", f"mv -f {shlex.quote(partial)} {shlex.quote(path)}")

    def check_writable(self) -> None:
        probe = shlex.quote(posixpath.join(self.root, f".aft_write_test_{os.getpid()}.tmp"))
        try:
            self._run("shell", f"touch {probe} && rm {probe}")
        except StorageError as exc:
            raise StorageError(
                f"Cannot write to {self.root} on the phone: {exc}\n\n"
                "Nothing was copied. Android may not allow adb to write to this folder "
                "(SD cards are often read-only for adb)."
            ) from exc

    def read_heads(self, requests: Dict[str, int], control=None) -> Iterator[Tuple[str, Head]]:
        """Read the start of many phone files with one adb call per batch.

        One adb round trip per file takes ~0.2 s; a batch streams up to ~100 files.
        Each file is framed as "@@AFT <bytes sent> <file size>\\n" followed by the bytes.
        """
        batch: List[Tuple[str, int]] = []
        script_chars = 0
        batch_bytes = 0
        for path, length in requests.items():
            batch.append((path, length))
            script_chars += len(path) + 160
            batch_bytes += length
            if script_chars >= ADB_HEAD_SCRIPT_CHARS or batch_bytes >= ADB_HEAD_BATCH_BYTES:
                if control:
                    control.checkpoint()
                yield from self._read_head_batch(batch)
                batch, script_chars, batch_bytes = [], 0, 0
        if batch:
            if control:
                control.checkpoint()
            yield from self._read_head_batch(batch)

    def _read_head_batch(self, batch: List[Tuple[str, int]]) -> Iterator[Tuple[str, Head]]:
        parts = []
        for path, length in batch:
            parts.append(
                f"f={shlex.quote(path)}; if [ -f \"$f\" ]; then s=$(stat -c %s \"$f\"); n={int(length)}; "
                f"[ \"$s\" -lt \"$n\" ] && n=$s; echo \"@@AFT $n $s\"; head -c \"$n\" \"$f\"; "
                "else echo '@@AFT -1 -1'; fi"
            )
        total = sum(length for _, length in batch)
        timeout = 60 + total / (2 * 1024 * 1024)
        try:
            output = self._run_raw("exec-out", "; ".join(parts), timeout=timeout, log_cmd=False)
        except StorageError as exc:
            for path, _ in batch:
                yield path, Head(b"", -1, str(exc))
            return
        pos = 0
        for path, _ in batch:
            line_end = output.find(b"\n", pos)
            header = output[pos:line_end].split() if line_end >= 0 else []
            if len(header) != 3 or header[0] != b"@@AFT":
                yield path, Head(b"", -1, "Unexpected reply from adb while reading tags")
                continue
            sent, size = int(header[1]), int(header[2])
            pos = line_end + 1
            if sent < 0:
                yield path, Head(b"", -1, "File not found on the phone")
                continue
            data = output[pos:pos + sent]
            pos += sent
            if len(data) != sent:
                yield path, Head(b"", -1, "Short read from adb")
                continue
            yield path, Head(data, size)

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

    def list_tree(self) -> Tuple[List[Tuple[str, int]], List[str]]:
        state = self._run("get-state", timeout=ADB_STATE_TIMEOUT_SECONDS).strip()
        LOGGER.info("ADB device state: %s", state)
        root = shlex.quote(self.root)
        started = time.monotonic()
        # Hidden folders (.thumbnails and the like) are pruned, as on local folders.
        prune = f"find {root} -mindepth 1 -type d -name '.*' -prune -o"
        dir_output = self._run("shell", f"{prune} -type d -print")
        file_output = self._run("shell", f"{prune} -type f -exec stat -c '%s %n' {{}} +")
        dirs = [line.rstrip("\r") for line in dir_output.splitlines() if line.strip()]
        files: List[Tuple[str, int]] = []
        for line in file_output.splitlines():
            line = line.rstrip("\r")
            size, _, path = line.partition(" ")
            if path and size.isdigit():
                files.append((path, int(size)))
        LOGGER.info(
            "ADB tree scan: %s files, %s folders under %s in %.2fs",
            len(files), len(dirs), self.root, time.monotonic() - started,
        )
        return files, dirs

    def make_dirs(self, relative_paths: List[str]) -> None:
        # One adb round trip per batch instead of one per folder.
        batch: List[str] = []
        length = 0
        for relative_path in relative_paths:
            quoted = shlex.quote(self.absolute_for_relative(relative_path))
            if batch and length + len(quoted) > ADB_HEAD_SCRIPT_CHARS:
                self._run("shell", "mkdir -p " + " ".join(batch))
                batch, length = [], 0
            batch.append(quoted)
            length += len(quoted) + 1
        if batch:
            self._run("shell", "mkdir -p " + " ".join(batch))

    def remove_empty_dir(self, relative_path: str) -> bool:
        quoted = shlex.quote(self.absolute_for_relative(relative_path))
        output = self._run("shell", f"if rmdir {quoted} 2>/dev/null; then echo removed; fi")
        removed = output.strip() == "removed"
        if removed:
            LOGGER.info("Removed empty ADB folder: %s", relative_path)
        return removed


def storage_from_uri(uri: str) -> BaseStorage:
    uri = uri.strip()
    if not uri:
        raise StorageError("Path is empty")
    if uri.casefold().startswith("adb:"):
        return AdbStorage(uri)
    return LocalStorage(uri)
