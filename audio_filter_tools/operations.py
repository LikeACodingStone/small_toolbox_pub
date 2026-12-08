import logging
import re
from collections import defaultdict
from pathlib import PurePosixPath
from typing import Callable, Iterable, List, Optional, Set, Tuple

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


class BatchResult:
    """Outcome of a per-file batch: which records worked and which failed."""

    def __init__(self, total: int):
        self.total = total
        self.done: List[SongRecord] = []
        self.failed: List[Failure] = []
        self.stopped_early = False

    def summary(self, verb: str) -> str:
        text = f"{verb} {len(self.done)} of {self.total} files"
        if self.failed:
            text += f", {len(self.failed)} failed"
        if self.stopped_early:
            text += f"; stopped after {MAX_CONSECUTIVE_FAILURES} failures in a row"
        return text


def _run_batch(
    records: Iterable[SongRecord],
    action: Callable[[SongRecord], None],
    verb: str,
    progress_callback: Optional[Callable[[str], None]],
) -> BatchResult:
    records = list(records)
    result = BatchResult(len(records))
    consecutive_failures = 0
    for idx, record in enumerate(records, start=1):
        prefix = f"[{idx}/{result.total}]"
        try:
            action(record)
        except (StorageError, OSError) as exc:
            LOGGER.error("%s failed for %s: %s", verb, record.path, exc)
            result.failed.append((record, str(exc)))
            if progress_callback:
                progress_callback(f"{prefix} FAILED | {record.relative_path} | {exc}")
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                result.stopped_early = True
                break
            continue
        consecutive_failures = 0
        result.done.append(record)
        if progress_callback:
            progress_callback(f"{prefix} {verb.upper()} | {record.relative_path}")
    LOGGER.info(result.summary(verb))
    return result


def delete_records(
    records: Iterable[SongRecord],
    storage: BaseStorage,
    progress_callback: Optional[Callable[[str], None]] = None,
) -> BatchResult:
    return _run_batch(records, lambda record: storage.remove_file(record.path), "Deleted", progress_callback)


def sync_records(
    records: Iterable[SongRecord],
    source: BaseStorage,
    target: BaseStorage,
    progress_callback: Optional[Callable[[str], None]] = None,
) -> BatchResult:
    records = list(records)
    if records:
        target.check_writable()
    return _run_batch(
        records,
        lambda record: source.copy_file_to(record.path, target, record.relative_path),
        "Copied",
        progress_callback,
    )


def merge_records(
    source_records: Iterable[SongRecord],
    source_storages: dict[str, BaseStorage],
    target: BaseStorage,
    existing_keys: Set[Tuple[str, str]],
    progress_callback: Optional[Callable[[str, SongRecord], None]] = None,
) -> Tuple[int, List[SongRecord], List[Failure]]:
    copied = 0
    skipped: List[SongRecord] = []
    failed: List[Failure] = []
    seen_keys = set(existing_keys)
    target.check_writable()
    for record in source_records:
        if not record.key[1] or record.key in seen_keys:
            skipped.append(record)
            if progress_callback:
                progress_callback("skipped", record)
            continue
        source = source_storages[record.root_uri]
        try:
            source.copy_file_to(record.path, target, record.relative_path)
        except (StorageError, OSError) as exc:
            LOGGER.error("Merge copy failed for %s: %s", record.path, exc)
            failed.append((record, str(exc)))
            if progress_callback:
                progress_callback("failed", record)
            continue
        seen_keys.add(record.key)
        copied += 1
        if progress_callback:
            progress_callback("merged", record)
    LOGGER.info("Merged %s files, skipped %s duplicates, %s failed", copied, len(skipped), len(failed))
    return copied, skipped, failed


def cleanup_internal_duplicates(
    records: Iterable[SongRecord],
    storage: BaseStorage,
    progress_callback: Optional[Callable[[str], None]] = None,
) -> Tuple[int, int, int]:
    records = list(records)
    deleted = 0
    renamed = 0
    skipped_renames = 0

    def progress(message: str) -> None:
        if progress_callback:
            progress_callback(message)

    def try_remove(record: SongRecord) -> bool:
        try:
            storage.remove_file(record.path)
            return True
        except (StorageError, OSError) as exc:
            LOGGER.error("Delete failed for %s: %s", record.path, exc)
            progress(f"FAILED delete | {record.relative_path} | {exc}")
            return False

    numbered_copy_paths = set()
    for record in records:
        if NUMBERED_COPY_RE.search(record.stem):
            if not try_remove(record):
                continue
            numbered_copy_paths.add(record.path)
            deleted += 1
            progress(f"DELETED numbered copy | {record.relative_path}")

    remaining = [record for record in records if record.path not in numbered_copy_paths]
    groups: dict[Tuple[str, str], List[SongRecord]] = defaultdict(list)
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
            if not try_remove(record):
                continue
            kept_paths.discard(record.path)
            deleted += 1
            progress(f"DELETED duplicate | {record.relative_path}")

    for record in remaining:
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
            renamed += 1
            progress(f"RENAMED number prefix | {record.relative_path} -> {new_relative}")
        except StorageError as exc:
            skipped_renames += 1
            progress(f"SKIPPED rename conflict | {record.relative_path} | {exc}")

    LOGGER.info("Cleaned internal duplicates: deleted %s, renamed %s, skipped renames %s", deleted, renamed, skipped_renames)
    return deleted, renamed, skipped_renames
