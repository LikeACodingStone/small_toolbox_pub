import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from .control import Cancelled, JobControl
from .models import SongRecord
from .song_matcher import NUMBER_PREFIX_RE
from .storage import BaseStorage, StorageError

LOGGER = logging.getLogger(__name__)
NUMBERED_COPY_RE = re.compile(r"\(\d+\)")
FORMAT_PRIORITY = {
    ".opus": 0,
    ".flac": 1,
    ".mp3": 2,
    ".aac": 3,
}

# Stop a batch after this many failures in a row: the device or share is most
# likely gone, and every remaining file would fail the same way.
MAX_CONSECUTIVE_FAILURES = 5

Failure = Tuple[SongRecord, str]
MessageCallback = Optional[Callable[[str], None]]
# item_callback(record, state, error): state is "running", "done" or "failed".
ItemCallback = Optional[Callable[[SongRecord, str, str], None]]


def _checkpoint(control: Optional[JobControl]) -> None:
    if control:
        control.checkpoint()


class BatchResult:
    """Outcome of a per-file batch: which records worked and which failed."""

    def __init__(self, total: int):
        self.total = total
        self.done: List[SongRecord] = []
        self.failed: List[Failure] = []
        self.stopped_early = False
        self.cancelled = False

    def summary(self, verb: str) -> str:
        text = f"{verb} {len(self.done)} of {self.total} files"
        if self.failed:
            text += f", {len(self.failed)} failed"
        if self.stopped_early:
            text += f"; stopped after {MAX_CONSECUTIVE_FAILURES} failures in a row"
        if self.cancelled:
            text += "; cancelled"
        return text


def _run_batch(
    records: Iterable[SongRecord],
    action: Callable[[SongRecord], None],
    verb: str,
    progress_callback: MessageCallback = None,
    control: Optional[JobControl] = None,
    item_callback: ItemCallback = None,
) -> BatchResult:
    records = list(records)
    result = BatchResult(len(records))
    consecutive_failures = 0
    for idx, record in enumerate(records, start=1):
        try:
            _checkpoint(control)
        except Cancelled:
            result.cancelled = True
            break
        prefix = f"[{idx}/{result.total}]"
        if item_callback:
            item_callback(record, "running", "")
        try:
            action(record)
        except (StorageError, OSError) as exc:
            LOGGER.error("%s failed for %s: %s", verb, record.path, exc)
            result.failed.append((record, str(exc)))
            if item_callback:
                item_callback(record, "failed", str(exc))
            if progress_callback:
                progress_callback(f"{prefix} FAILED | {record.relative_path} | {exc}")
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                result.stopped_early = True
                break
            continue
        consecutive_failures = 0
        result.done.append(record)
        if item_callback:
            item_callback(record, "done", "")
        if progress_callback:
            progress_callback(f"{prefix} {verb.upper()} | {record.relative_path}")
    LOGGER.info(result.summary(verb))
    return result


def delete_records(
    records: Iterable[SongRecord],
    storage: BaseStorage,
    progress_callback: MessageCallback = None,
    control: Optional[JobControl] = None,
    item_callback: ItemCallback = None,
) -> BatchResult:
    return _run_batch(
        records, lambda record: storage.remove_file(record.path), "Deleted", progress_callback, control, item_callback
    )


def sync_records(
    records: Iterable[SongRecord],
    source: BaseStorage,
    target: BaseStorage,
    progress_callback: MessageCallback = None,
    control: Optional[JobControl] = None,
    item_callback: ItemCallback = None,
) -> BatchResult:
    records = list(records)
    if records:
        target.check_writable()
    return _run_batch(
        records,
        lambda record: source.copy_file_to(record.path, target, record.relative_path),
        "Copied",
        progress_callback,
        control,
        item_callback,
    )


def sync_tag_records(
    records: Iterable[SongRecord],
    pair_for: Callable[[SongRecord], Tuple[SongRecord, SongRecord]],
    source: BaseStorage,
    target: BaseStorage,
    progress_callback: MessageCallback = None,
    control: Optional[JobControl] = None,
    item_callback: ItemCallback = None,
) -> BatchResult:
    """Copy tag information for each record; pair_for(record) gives (source song, target song)."""
    from .tag_sync import copy_tags  # imported here so the name-only workflow never needs mutagen

    records = list(records)
    if records:
        target.check_writable()

    def action(record: SongRecord) -> None:
        source_record, target_record = pair_for(record)
        copy_tags(source, source_record.path, target, target_record.path)

    return _run_batch(records, action, "Tagged", progress_callback, control, item_callback)


@dataclass
class MergeResult:
    copied: int = 0
    skipped: List[SongRecord] = field(default_factory=list)
    failed: List[Failure] = field(default_factory=list)
    cancelled: bool = False

    def summary(self) -> str:
        text = f"{self.copied} merged, {len(self.skipped)} skipped duplicates, {len(self.failed)} failed"
        return text + ("; cancelled" if self.cancelled else "")


def merge_records(
    source_records: Iterable[SongRecord],
    source_storages: Dict[str, BaseStorage],
    target: BaseStorage,
    existing_keys: Set[Tuple[str, str]],
    progress_callback: Optional[Callable[[str, SongRecord, str], None]] = None,
    control: Optional[JobControl] = None,
) -> MergeResult:
    """Copy songs whose artist + title the target does not have yet.

    progress_callback(action, record, error) gets "merged", "skipped" or "failed".
    """
    result = MergeResult()
    seen_keys = set(existing_keys)
    target.check_writable()
    for record in source_records:
        try:
            _checkpoint(control)
        except Cancelled:
            result.cancelled = True
            break
        if not record.key[1] or record.key in seen_keys:
            result.skipped.append(record)
            if progress_callback:
                progress_callback("skipped", record, "")
            continue
        source = source_storages[record.root_uri]
        try:
            source.copy_file_to(record.path, target, record.relative_path)
        except (StorageError, OSError) as exc:
            LOGGER.error("Merge copy failed for %s: %s", record.path, exc)
            result.failed.append((record, str(exc)))
            if progress_callback:
                progress_callback("failed", record, str(exc))
            continue
        seen_keys.add(record.key)
        result.copied += 1
        if progress_callback:
            progress_callback("merged", record, "")
    LOGGER.info("Merge: %s", result.summary())
    return result


@dataclass
class CleanupResult:
    deleted: int = 0
    renamed: int = 0
    skipped_renames: int = 0
    failed: int = 0
    cancelled: bool = False

    def summary(self) -> str:
        text = (
            f"{self.deleted} deleted, {self.renamed} renamed, "
            f"{self.skipped_renames} rename conflicts skipped, {self.failed} failed"
        )
        return text + ("; cancelled" if self.cancelled else "")


def cleanup_internal_duplicates(
    records: Iterable[SongRecord],
    storage: BaseStorage,
    progress_callback: MessageCallback = None,
    control: Optional[JobControl] = None,
    step_callback: Optional[Callable[[int, int], None]] = None,
) -> CleanupResult:
    """Delete numbered copies and duplicates in one folder, then strip track-number prefixes.

    step_callback(done, total) reports how many records have been looked at.
    """
    records = list(records)
    result = CleanupResult()
    total_steps = 2 * len(records)
    steps = 0

    def progress(message: str) -> None:
        if progress_callback:
            progress_callback(message)

    def step() -> None:
        nonlocal steps
        steps += 1
        if step_callback:
            step_callback(steps, total_steps)
        _checkpoint(control)

    def try_remove(record: SongRecord) -> bool:
        try:
            storage.remove_file(record.path)
            return True
        except (StorageError, OSError) as exc:
            LOGGER.error("Delete failed for %s: %s", record.path, exc)
            result.failed += 1
            progress(f"FAILED delete | {record.relative_path} | {exc}")
            return False

    try:
        numbered_copy_paths = set()
        for record in records:
            step()
            if NUMBERED_COPY_RE.search(record.stem):
                if not try_remove(record):
                    continue
                numbered_copy_paths.add(record.path)
                result.deleted += 1
                progress(f"DELETED numbered copy | {record.relative_path}")

        remaining = [record for record in records if record.path not in numbered_copy_paths]
        groups: Dict[Tuple[str, str], List[SongRecord]] = defaultdict(list)
        for record in remaining:
            if record.key[1]:
                groups[record.key].append(record)

        kept_paths = set(record.path for record in remaining)
        for group_records in groups.values():
            if len(group_records) <= 1:
                continue
            keeper = min(
                group_records,
                key=lambda record: (
                    FORMAT_PRIORITY.get(record.extension.casefold(), 99),
                    len(record.relative_path),
                    record.relative_path.casefold(),
                ),
            )
            progress(f"KEEP duplicate group | {keeper.relative_path}")
            for record in group_records:
                if record.path == keeper.path:
                    continue
                _checkpoint(control)
                if not try_remove(record):
                    continue
                kept_paths.discard(record.path)
                result.deleted += 1
                progress(f"DELETED duplicate | {record.relative_path}")

        for record in records:
            step()
            if record.path not in kept_paths:
                continue
            clean_stem = NUMBER_PREFIX_RE.sub("", record.stem).strip()
            if not clean_stem or clean_stem == record.stem:
                continue
            parent = PurePosixPath(record.relative_path).parent
            new_name = f"{clean_stem}{record.extension}"
            new_relative = new_name if str(parent) == "." else (parent / new_name).as_posix()
            if new_relative == record.relative_path:
                continue
            try:
                storage.rename_file(record.path, new_relative)
                result.renamed += 1
                progress(f"RENAMED number prefix | {record.relative_path} -> {new_relative}")
            except (StorageError, OSError) as exc:
                result.skipped_renames += 1
                progress(f"SKIPPED rename conflict | {record.relative_path} | {exc}")
    except Cancelled:
        result.cancelled = True

    LOGGER.info("Cleaned internal duplicates: %s", result.summary())
    return result
