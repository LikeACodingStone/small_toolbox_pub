"""'Folder structure' compare mode: make Folder B a mirror of Folder A.

A is the master and is never changed. After a mirror run B has every sub-folder
of A and every file of A at the same place:

* songs missing on B are copied, keeping A's sub-folder;
* songs B already has in another folder are moved there on B (same song name,
  format and size), instead of being copied again;
* songs at the same place but with a different size are replaced by A's copy;
* songs only on B are listed but deleted only when ticked;
* other files (cover.jpg, .lrc, ...) are copied or updated the same way; other
  files only on B are left alone;
* folders left empty on B by moves and deletes are removed.

Paths are matched ignoring upper/lower case, so a phone (case-sensitive) and a
Windows or Samba folder (case-insensitive) compare the same way.
"""
import logging
import posixpath
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, List, Optional, Set, Tuple

from .config import SUPPORTED_EXTENSIONS
from .control import Cancelled, JobControl
from .models import SongRecord
from .operations import MAX_CONSECUTIVE_FAILURES
from .scanner import records_from_paths
from .storage import AdbStorage, BaseStorage, LocalStorage, StorageError, storage_from_uri

LOGGER = logging.getLogger(__name__)

# Unfinished copies and write tests of this tool (and of MusicFilter) are never mirrored.
TEMP_SUFFIXES = (".part", ".aft_part")
TEMP_PREFIXES = (".aft_write_test_",)

# Groups of table rows (the same names as in the Song Sync table).
GROUP_COPY, GROUP_MOVE, GROUP_CHANGED, GROUP_B_ONLY = "a", "move", "changed", "b"


def path_key(relative_path: str) -> str:
    """Compare key of a relative path: Unicode-normalised, case-insensitive."""
    return unicodedata.normalize("NFC", relative_path).casefold()


def _skipped(relative_path: str) -> bool:
    parts = PurePosixPath(relative_path).parts
    if not parts or any(part.startswith(".") for part in parts):
        return True
    name = parts[-1].casefold()
    return name.endswith(TEMP_SUFFIXES) or name.startswith(TEMP_PREFIXES)


def is_audio(relative_path: str) -> bool:
    return PurePosixPath(relative_path).suffix.casefold() in SUPPORTED_EXTENSIONS


@dataclass
class FileEntry:
    relative_path: str
    path: str
    size: int


@dataclass
class Tree:
    """Everything below one folder: files and sub-folders, keyed by path_key()."""

    storage: BaseStorage
    records: List[SongRecord]  # the audio files, as SongRecords for the table
    files: Dict[str, FileEntry]
    dirs: Dict[str, str]  # key -> relative path as spelled on this side

    def size_of(self, record: SongRecord) -> int:
        entry = self.files.get(path_key(record.relative_path))
        return entry.size if entry else -1


def scan_tree(uri: str, progress: Optional[Callable[[str], None]] = None) -> Tree:
    storage = storage_from_uri(uri)
    if progress:
        progress(f"Listing all files and folders with {storage.kind} storage: {uri}")
    paths, dir_paths = storage.list_tree()
    files: Dict[str, FileEntry] = {}
    for path, size in paths:
        rel = storage.relative_for_path(path)
        if not _skipped(rel):
            files[path_key(rel)] = FileEntry(rel, path, size)
    dirs: Dict[str, str] = {}
    for path in dir_paths:
        rel = storage.relative_for_path(path)
        if rel not in ("", ".") and not _skipped(rel):
            dirs[path_key(rel)] = rel
    audio_paths = [entry.path for entry in files.values() if is_audio(entry.relative_path)]
    records = records_from_paths(uri, storage, audio_paths)
    if progress:
        progress(f"{uri}: {len(records):,} songs, {len(files) - len(records):,} other files, {len(dirs):,} folders")
    return Tree(storage, records, files, dirs)


def nested_error(a: BaseStorage, b: BaseStorage) -> Optional[str]:
    """A message when the two folders are the same or one is inside the other."""
    if isinstance(a, LocalStorage) and isinstance(b, LocalStorage):
        a_root, b_root = Path(a.root), Path(b.root)
    elif isinstance(a, AdbStorage) and isinstance(b, AdbStorage) and a.serial == b.serial:
        a_root, b_root = PurePosixPath(a.root), PurePosixPath(b.root)
    else:
        return None
    if a_root == b_root:
        return "Folder A and Folder B are the same folder."
    if a_root in b_root.parents:
        return "Folder B is inside Folder A. Choose a Folder B outside Folder A."
    if b_root in a_root.parents:
        return "Folder A is inside Folder B. Choose a Folder A outside Folder B."
    return None


# --------------------------------------------------------------------------- plan


@dataclass
class Move:
    record: SongRecord  # the song on B, where it is now
    source: SongRecord  # the song on A, where it should be
    target: str  # relative path on B


@dataclass
class Change:
    source: SongRecord  # on A
    record: SongRecord  # on B, to be replaced
    a_size: int
    b_size: int


@dataclass
class OtherFile:
    entry: FileEntry  # on A
    target: str  # relative path on B
    update: bool  # True: B has a different file at that place


@dataclass
class MirrorPlan:
    copies: List[Tuple[SongRecord, str]] = field(default_factory=list)  # (A song, target on B)
    moves: List[Move] = field(default_factory=list)
    changes: List[Change] = field(default_factory=list)
    b_only: List[SongRecord] = field(default_factory=list)
    others: List[OtherFile] = field(default_factory=list)
    new_dirs: List[str] = field(default_factory=list)
    same: int = 0
    same_others: int = 0
    b_only_others: int = 0
    a_dir_keys: Set[str] = field(default_factory=set)  # never removed from B

    @property
    def other_copies(self) -> int:
        return sum(1 for item in self.others if not item.update)

    @property
    def other_updates(self) -> int:
        return sum(1 for item in self.others if item.update)


class _TargetPaths:
    """Where an A path goes on B: B's spelling of folders it already has, A's for the rest."""

    def __init__(self, b_dirs: Dict[str, str]):
        self.dirs = dict(b_dirs)

    def folder(self, a_folder: str) -> str:
        if a_folder in ("", "."):
            return ""
        parent, name = posixpath.split(a_folder)
        target = posixpath.join(self.folder(parent), name) if parent else name
        return self.dirs.setdefault(path_key(a_folder), target)

    def file(self, a_relative: str) -> str:
        parent, name = posixpath.split(a_relative)
        folder = self.folder(parent)
        return posixpath.join(folder, name) if folder else name


def plan_mirror(a: Tree, b: Tree) -> MirrorPlan:
    plan = MirrorPlan(a_dir_keys=set(a.dirs))
    targets = _TargetPaths(b.dirs)

    for key in sorted(a.dirs):
        if key not in b.dirs:
            plan.new_dirs.append(targets.folder(a.dirs[key]))

    b_by_key = {path_key(record.relative_path): record for record in b.records}
    matched_b: Set[str] = set()
    unplaced: List[SongRecord] = []
    for record in sorted(a.records, key=lambda r: path_key(r.relative_path)):
        key = path_key(record.relative_path)
        other = b_by_key.get(key)
        if other is None:
            unplaced.append(record)
            continue
        matched_b.add(key)
        a_size, b_size = a.size_of(record), b.size_of(other)
        if a_size >= 0 and b_size >= 0 and a_size != b_size:
            plan.changes.append(Change(record, other, a_size, b_size))
        else:
            plan.same += 1

    # Songs B has in another folder: the same song (artist + title), format and size.
    spare: Dict[tuple, List[SongRecord]] = {}
    for key, record in sorted(b_by_key.items()):
        if key not in matched_b:
            spare.setdefault(_identity(record, b.size_of(record)), []).append(record)
    for record in unplaced:
        target = targets.file(record.relative_path)
        candidates = spare.get(_identity(record, a.size_of(record)))
        if candidates and a.size_of(record) >= 0:
            found = candidates.pop(0)
            matched_b.add(path_key(found.relative_path))
            plan.moves.append(Move(found, record, target))
        else:
            plan.copies.append((record, target))
    plan.b_only = [record for key, record in sorted(b_by_key.items()) if key not in matched_b]

    # Other files: copy or update; the ones only on B are left alone.
    other_b = {key: entry for key, entry in b.files.items() if not is_audio(entry.relative_path)}
    for key, entry in sorted(a.files.items()):
        if is_audio(entry.relative_path):
            continue
        existing = other_b.pop(key, None)
        if existing is None:
            plan.others.append(OtherFile(entry, targets.file(entry.relative_path), update=False))
        elif entry.size >= 0 and existing.size >= 0 and entry.size != existing.size:
            plan.others.append(OtherFile(entry, existing.relative_path, update=True))
        else:
            plan.same_others += 1
    plan.b_only_others = len(other_b)
    LOGGER.info(
        "Mirror plan: %s copy, %s move, %s replace, %s only on B, %s same; other files: %s copy, %s update; "
        "%s new folders",
        len(plan.copies), len(plan.moves), len(plan.changes), len(plan.b_only), plan.same,
        plan.other_copies, plan.other_updates, len(plan.new_dirs),
    )
    return plan


def _identity(record: SongRecord, size: int) -> tuple:
    name = record.key if record.key[1] else ("", path_key(record.stem))
    return name, record.extension, size


# --------------------------------------------------------------------------- run


@dataclass
class Task:
    kind: str  # "move", "copy", "replace", "delete", "other"
    group: str  # table group of the row, "" for other files
    record: Optional[SongRecord]  # the table row's record
    source_path: str = ""  # file to read (A, or B for a move)
    target: str = ""  # relative path on B
    label: str = ""  # for the log


@dataclass
class MirrorResult:
    total: int
    done: Dict[str, int] = field(default_factory=dict)
    failed: List[Tuple[Task, str]] = field(default_factory=list)
    completed: List[Task] = field(default_factory=list)
    folders_created: int = 0
    folders_removed: int = 0
    stopped_early: bool = False
    cancelled: bool = False

    def summary(self) -> str:
        words = [("copy", "copied"), ("replace", "replaced"), ("move", "moved"), ("delete", "deleted"),
                 ("other", "other files copied")]
        parts = [f"{self.done[kind]:,} {word}" for kind, word in words if self.done.get(kind)]
        if self.folders_created:
            parts.append(f"{self.folders_created:,} folder{'s' if self.folders_created != 1 else ''} created")
        if self.folders_removed:
            parts.append(f"{self.folders_removed:,} empty folder{'s' if self.folders_removed != 1 else ''} removed")
        text = "Mirror: " + (", ".join(parts) or "nothing to do")
        if self.failed:
            text += f"; {len(self.failed):,} failed"
        if self.stopped_early:
            text += f"; stopped after {MAX_CONSECUTIVE_FAILURES} failures in a row"
        if self.cancelled:
            text += "; cancelled"
        return text


def build_tasks(plan: MirrorPlan, moves: List[Move], copies: List[Tuple[SongRecord, str]],
                changes: List[Change], deletes: List[SongRecord], others: List[OtherFile]) -> List[Task]:
    """Moves first (they free places and cost nothing), deletes last."""
    tasks = [Task("move", GROUP_MOVE, m.record, m.record.path, m.target, f"{m.record.relative_path} -> {m.target}")
             for m in moves]
    tasks += [Task("copy", GROUP_COPY, record, record.path, target, target) for record, target in copies]
    tasks += [Task("replace", GROUP_CHANGED, c.record, c.source.path, c.record.relative_path, c.record.relative_path)
              for c in changes]
    tasks += [Task("other", "", None, o.entry.path, o.target, o.target) for o in others]
    tasks += [Task("delete", GROUP_B_ONLY, record, record.path, record.relative_path, record.relative_path)
              for record in deletes]
    return tasks


def run_mirror(
    tasks: List[Task],
    new_dirs: List[str],
    keep_dir_keys: Set[str],
    a_storage: BaseStorage,
    b_storage: BaseStorage,
    log: Callable[[str, str], None],
    control: Optional[JobControl] = None,
    item: Optional[Callable[[Task, str, str], None]] = None,
    progress: Optional[Callable[[int, int], None]] = None,
) -> MirrorResult:
    result = MirrorResult(total=len(tasks))
    b_storage.check_writable()
    if new_dirs:
        log(f"Creating {len(new_dirs):,} folders on B", "info")
        b_storage.make_dirs(new_dirs)
        result.folders_created = len(new_dirs)

    emptied: Set[str] = set()  # folders on B that may be empty now
    consecutive = 0
    for number, task in enumerate(tasks, start=1):
        try:
            if control:
                control.checkpoint()
        except Cancelled:
            result.cancelled = True
            break
        if item and task.record is not None:
            item(task, "running", "")
        try:
            _do(task, a_storage, b_storage)
        except (StorageError, OSError) as exc:
            LOGGER.error("Mirror %s failed for %s: %s", task.kind, task.label, exc)
            result.failed.append((task, str(exc)))
            log(f"[{number}/{len(tasks)}] FAILED {task.kind} | {task.label} | {exc}", "error")
            if item and task.record is not None:
                item(task, "failed", str(exc))
            consecutive += 1
            if consecutive >= MAX_CONSECUTIVE_FAILURES:
                result.stopped_early = True
                break
        else:
            consecutive = 0
            result.done[task.kind] = result.done.get(task.kind, 0) + 1
            result.completed.append(task)
            if task.kind in ("move", "delete"):
                emptied.add(posixpath.dirname(task.record.relative_path))
            log(f"[{number}/{len(tasks)}] {task.kind.upper()} | {task.label}", "info")
            if item and task.record is not None:
                item(task, "done", "")
        if progress:
            progress(number, len(tasks))

    result.folders_removed = _remove_emptied(emptied, keep_dir_keys, b_storage)
    LOGGER.info(result.summary())
    return result


def _do(task: Task, a_storage: BaseStorage, b_storage: BaseStorage) -> None:
    if task.kind == "move":
        b_storage.rename_file(task.source_path, task.target)
    elif task.kind == "delete":
        b_storage.remove_file(task.source_path)
    else:  # copy, replace, other: A -> B
        a_storage.copy_file_to(task.source_path, b_storage, task.target)


def _remove_emptied(folders: Set[str], keep_dir_keys: Set[str], storage: BaseStorage) -> int:
    """Remove folders (and their parents) that are empty now and that A does not have."""
    candidates: Set[str] = set()
    for folder in folders:
        while folder and folder not in candidates:
            candidates.add(folder)
            folder = posixpath.dirname(folder)
    removed = 0
    # Deepest first, so a parent is tried after all of its emptied sub-folders.
    for folder in sorted(candidates, key=lambda f: (-f.count("/"), f)):
        if path_key(folder) not in keep_dir_keys and storage.remove_empty_dir(folder):
            removed += 1
    return removed
