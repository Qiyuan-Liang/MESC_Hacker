# Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""Private-copy/direct browsing, crash cleanup, and confirmed comment writes.

Snapshot mode avoids HDF5 handles on the source after its short binary copy.
Direct mode temporarily opens the source for each operation.
"""
from __future__ import annotations

import os
import json
import shutil
import tempfile
import itertools
import re
import secrets
import time
from pathlib import Path

import h5py
import numpy as np

from .reader import check_cancel, index_file, native
from .models import CancelledError

SNAPSHOT_MARKER = ".mesc-hacker-snapshot.json"
SNAPSHOT_MAGIC = "mesc-hacker-private-snapshot-v1"
SNAPSHOT_NAME = re.compile(r"mesc-reader-([0-9a-f]{32})-[A-Za-z0-9_]+")


def _process_alive(pid):
    """Conservatively treat inaccessible processes as alive."""
    if not isinstance(pid, int) or pid <= 0:
        return True
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        api.OpenProcess.restype = wintypes.HANDLE
        api.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        api.GetExitCodeProcess.restype = wintypes.BOOL
        api.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = api.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() != 87  # ERROR_INVALID_PARAMETER: no such PID
        try:
            state = wintypes.DWORD()
            if not api.GetExitCodeProcess(handle, ctypes.byref(state)):
                return True
            return state.value == 259  # STILL_ACTIVE
        finally:
            api.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _try_owner_lock(stream):
    """An OS lock identifies copies still owned by another app process."""
    try:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def cleanup_stale_snapshots(temp_root=None, cancel=None):
    """Delete only marked, unlocked, structurally intact copies from old runs.

    Unmarked folders (including snapshots made by older releases), symlinks,
    folders with unexpected contents, and locked live copies are untouched.
    """
    root = Path(temp_root or tempfile.gettempdir()).resolve()
    removed = []
    for folder in root.iterdir():
        check_cancel(cancel)
        match = SNAPSHOT_NAME.fullmatch(folder.name)
        if not match or folder.is_symlink() or not folder.is_dir():
            continue
        marker = folder / SNAPSHOT_MARKER
        if marker.is_symlink() or not marker.is_file():
            continue
        try:
            with marker.open("r+b") as owner:
                if not _try_owner_lock(owner):
                    continue
                if marker.stat().st_size > 4096:
                    continue
                owner.seek(0)
                info = json.load(owner)
                if not isinstance(info, dict):
                    continue
                name = info.get("copy_name")
                if (info.get("magic") != SNAPSHOT_MAGIC or info.get("token") != match.group(1)
                        or not isinstance(name, str) or Path(name).name != name
                        or Path(name).suffix.lower() != ".mesc"):
                    continue
                # A second guard protects live Windows copies even on systems
                # where file-lock/sharing semantics differ. Missing-PID markers
                # from older builds are retained rather than guessed at.
                if _process_alive(info.get("pid")):
                    continue
                copy = folder / name
                entries = list(folder.iterdir())
                if any(entry.name not in {SNAPSHOT_MARKER, name} or entry.is_symlink()
                       or not entry.is_file() for entry in entries):
                    continue
            # Windows cannot always unlink a file immediately after a process
            # dies or while our own marker handle is still open. The owner is
            # proven gone; close our handle, then retry transient sharing errors.
            for attempt in range(5):
                try:
                    copy.unlink(missing_ok=True)
                    marker.unlink(missing_ok=True)
                    folder.rmdir()
                    removed.append(folder)
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.1 * (attempt + 1))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            # An inaccessible or suspicious copy is not ours to discard.
            continue
    return removed


def equivalent_recordings(first, second, cancel=None):
    """Only comments may differ; compare all other attributes and every pixel.
    Direct-read mode may temporarily open the original for this verification."""
    with h5py.File(first, 'r') as a, h5py.File(second, 'r') as b:
        paths_a, paths_b = [], []
        a.visit(paths_a.append); b.visit(paths_b.append)
        if paths_a != paths_b:
            return False
        for path in ['']+paths_a:
            check_cancel(cancel)
            x, y = a[path or '/'], b[path or '/']
            if type(x) is not type(y):
                return False
            skip = {'Comment'} if re.fullmatch(r'MSession_\d+/MUnit_\d+', path) else set()
            keys_x, keys_y = set(x.attrs)-skip, set(y.attrs)-skip
            if keys_x != keys_y or any(not np.array_equal(x.attrs[k],y.attrs[k]) for k in keys_x):
                return False
            if isinstance(x,h5py.Dataset):
                if x.shape != y.shape or x.dtype != y.dtype:
                    return False
                if not x.shape:
                    if not np.array_equal(x[()],y[()]): return False
                    continue
                tile=[]; remaining=max(1,8*1024*1024//max(1,x.dtype.itemsize))
                for size in reversed(x.shape):
                    n=max(1,min(size,remaining)); tile.insert(0,n); remaining=max(1,remaining//n)
                for starts in itertools.product(*(range(0,n,t) for n,t in zip(x.shape,tile))):
                    check_cancel(cancel)
                    sl=tuple(slice(s,min(s+t,n)) for s,t,n in zip(starts,tile,x.shape))
                    if not np.array_equal(x[sl],y[sl]): return False
    return True


def comment_backups(source):
    source = Path(source)
    pattern = re.compile(re.escape(source.stem)+r'\.comments-backup(?:-\d+)?\.mesc$')
    return [path for path in source.parent.iterdir()
            if pattern.fullmatch(path.name) and not path.is_symlink() and path.is_file()]


def cleanup_backups(snapshot, cancel=None):
    if getattr(snapshot, "read_only", False):
        return []
    removed=[]
    for backup in comment_backups(snapshot.source):
        try:
            before=signature(backup)
            equivalent=equivalent_recordings(snapshot.path,backup,cancel)
            if equivalent and signature(snapshot.source)==snapshot.source_signature and signature(backup)==before:
                backup.unlink()
                removed.append(str(backup))
        except (OSError,ValueError):
            # An inaccessible, changed or unverified backup is recovery data.
            continue
    return removed


def signature(path):
    stat = Path(path).stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def binary_file(path, write=False):
    if os.name != "nt":
        stream = open(path, "r+b" if write else "rb")
        if write:
            import fcntl
            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BaseException:
                stream.close()
                raise
        return stream
    # Explicit Windows read/write/delete sharing: do not deny Femtonics access.
    import ctypes
    import msvcrt
    from ctypes import wintypes
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    create = api.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    handle = create(str(path), 0xC0000000 if write else 0x80000000,
                    0 if write else 0x1 | 0x2 | 0x4, None, 3, 0x08000000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, (os.O_RDWR if write else os.O_RDONLY) | os.O_BINARY)
    except BaseException:
        api.CloseHandle.argtypes = [wintypes.HANDLE]
        api.CloseHandle(handle)
        raise
    return os.fdopen(descriptor, "r+b" if write else "rb")


def index_or_diagnose(path, cancel=None, progress=None):
    """Explain a missing HDF5 signature without changing the source file."""
    try:
        return index_file(path, cancel, progress)
    except OSError as exc:
        if "file signature not found" not in str(exc).lower():
            raise
        # Read only after HDF5 has rejected the file. In snapshot mode this is
        # the private copy, so the original is no longer held open.
        with Path(path).open("rb") as stream:
            while chunk := stream.read(8 * 1024 * 1024):
                check_cancel(cancel)
                if any(chunk):
                    raise OSError("Not a readable HDF5/MESC recording: the file signature is missing. "
                                  "The file may be damaged, encrypted, or a different format. "
                                  "The original was not changed.") from exc
        raise OSError("This recording contains only zero bytes; its HDF5 header and scan data are absent. "
                      "MESC Hacker cannot reconstruct it. Restore a nonzero copy from the acquisition PC "
                      "or backup. The original was not changed.") from exc


class Snapshot:
    def __init__(self, source, cancel=None, progress=None):
        self.source = Path(source).resolve()
        self.token = secrets.token_hex(16)
        self.folder = tempfile.TemporaryDirectory(prefix=f"mesc-reader-{self.token}-")
        self.path = Path(self.folder.name)/self.source.name
        self._owner = None
        try:
            self._owner = (Path(self.folder.name)/SNAPSHOT_MARKER).open("x+b")
            self._owner.write(b" ")  # Windows byte-range locks require a byte.
            self._owner.flush()
            if not _try_owner_lock(self._owner):
                raise OSError("Could not lock the private recording copy.")
            self._owner.seek(0)
            self._owner.truncate()
            self._owner.write(json.dumps({"magic": SNAPSHOT_MAGIC, "token": self.token,
                                          "copy_name": self.source.name, "pid": os.getpid()}).encode("utf-8"))
            self._owner.flush()
            os.fsync(self._owner.fileno())
            self.source_signature = signature(self.source)
            size = self.source_signature[2]
            if shutil.disk_usage(self.folder.name).free < size + 32*1024*1024:
                raise OSError("Not enough temporary disk space for a safe private recording copy.")
            with binary_file(self.source) as src, self.path.open("xb") as dest:
                copied = 0
                while copied < size:
                    check_cancel(cancel)
                    data = src.read(min(8*1024*1024, size-copied))
                    if not data:
                        break
                    dest.write(data)
                    copied += len(data)
                    if progress:
                        progress(int(70*copied/max(1,size)), "Creating private snapshot; source will be released…")
            if signature(self.source) != self.source_signature or copied != size:
                raise OSError("The recording changed while being copied. Stop acquisition and close it in Femtonics, then reopen it here.")
            self.units = index_or_diagnose(self.path, cancel, lambda n, s: progress(70+int(n*.3), s) if progress else None)
            for unit in self.units:
                unit.source_file = self.source
            self.removed_backups = cleanup_backups(self, cancel)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self._owner is not None:
            self._owner.close()
            self._owner = None
        self.folder.cleanup()


class DirectFile:
    """Index the original without retaining a handle or making a full-size copy.

    Subsequent operations open the original independently. This saves disk space,
    but does *not* provide the source isolation of Snapshot during those reads.
    """

    def __init__(self, source, cancel=None, progress=None):
        self.source = Path(source).resolve()
        self.path = self.source
        self.source_signature = signature(self.source)
        self.units = index_or_diagnose(self.path, cancel, progress)
        if signature(self.source) != self.source_signature:
            raise OSError("The recording changed while indexing. Stop acquisition and close it in Femtonics, then reopen it here.")
        for unit in self.units:
            unit.source_file = self.source
        self.removed_backups = []

    def close(self):
        pass


def save_comments(snapshot, edits, cancel=None):
    """Called only after explicit user confirmation that Femtonics is closed.
    Acquire an exclusive OS lock BEFORE validating/backing up/writing. HDF5
    then uses that already-locked file object. Never bypass a locking error.
    """
    if getattr(snapshot, "read_only", False):
        raise PermissionError("FemtoAPI sources are read-only; comment writes are forbidden")
    source = snapshot.source
    if signature(source) != snapshot.source_signature:
        raise OSError("The original file changed since loading. Comments were NOT saved. Reopen the file before editing.")
    check_cancel(cancel)
    backup = source.with_name(source.stem+".comments-backup.mesc")
    if backup.exists():
        raise OSError(f"An unverified recovery backup already exists: {backup}. No duplicate backup or write will be made. Reopen the recording to check whether it can be safely removed.")
    # Back up the exact current original before opening it as an HDF5 writer.
    try:
        with binary_file(source, write=True) as src:
            if signature(source) != snapshot.source_signature:
                raise OSError("The original changed before saving. Comments were NOT saved.")
            with backup.open("xb") as dest:
                while data := src.read(8*1024*1024):
                    check_cancel(cancel)
                    dest.write(data)
            check_cancel(cancel)
            src.seek(0)
            with h5py.File(src, "r+") as file:
                for path, text in edits.items():
                    if path not in file or "\x00" in text:
                        raise ValueError("Invalid recording path or comment.")
                for path, text in edits.items():
                    file[path].attrs["Comment"] = text
                file.flush()
            src.flush()
            os.fsync(src.fileno())
            src.seek(0)
            with h5py.File(src, "r") as file:
                for path, text in edits.items():
                    if file[path].attrs["Comment"] != text:
                        raise OSError("Comment verification failed.")
        snapshot.source_signature = signature(source)
        backup.unlink() # successful save was flushed and independently reopened
        return backup
    except BaseException as exc:
        # Never replace a possibly active original during error handling.
        note = f"Backup retained at {backup}" if backup.exists() else "No backup or comment changes were made"
        raise OSError(f"Comment save did not complete: {exc}. {note}. Do not overwrite an active recording.") from exc


def _remove_trials(file, paths, modified):
    for path in paths:
        del file[path]
    # VecMUnitsSize is an ID high-water mark (existing MES files have gaps),
    # not the number of surviving groups. Do not renumber/reuse trial IDs.
    file.attrs["NeedsH5Repack"] = np.uint8(1)
    if "ModificationTime" in file.attrs:
        file.attrs.modify("ModificationTime", modified)
    file.flush()


def _verify_trial_deletion(stream, backup, deleted):
    with h5py.File(stream, "r") as current, h5py.File(backup, "r") as before:
        old_paths, new_paths = [], []
        before.visit(old_paths.append)
        current.visit(new_paths.append)
        expected = {path for path in old_paths if not any('/'+path == d or ('/'+path).startswith(d+'/') for d in deleted)}
        if set(new_paths) != expected:
            raise OSError("Surviving recording paths did not match the recovery copy.")
        for path in [""]+sorted(expected):
            x, y = before[path or '/'], current[path or '/']
            ignored = {"NeedsH5Repack", "ModificationTime"} if not path else set()
            keys_x, keys_y = set(x.attrs)-ignored, set(y.attrs)-ignored
            if keys_x != keys_y or any(not np.array_equal(x.attrs[k], y.attrs[k]) for k in keys_x):
                raise OSError(f"Unrelated metadata changed at {path or '/'}.")
            if isinstance(x, h5py.Dataset) and (not isinstance(y, h5py.Dataset) or x.shape != y.shape or x.dtype != y.dtype):
                raise OSError(f"Unrelated dataset layout changed at {path}.")
        return {path: current[path].attrs.get("Comment", "") for path in new_paths
                if re.fullmatch(r"MSession_\d+/MUnit_\d+", path) and "Comment" in current[path].attrs}


def delete_trials(snapshot, paths, cancel=None, progress=None):
    """Confirmed original-file deletion; recoverable if writing/verification fails.

    Called only after GUI readers have stopped and the user confirms Femtonics
    is closed. Auxiliary units are retained. HDF5 unlinking preserves trial IDs;
    disk space is reclaimed only by a later MES/HDF5 repack.
    """
    if getattr(snapshot, "read_only", False):
        raise PermissionError("FemtoAPI sources are read-only; trial deletion is forbidden")
    source = snapshot.source
    paths = tuple(sorted(set(paths)))
    if not paths or any(not re.fullmatch(r"/MSession_\d+/MUnit_\d+", path) for path in paths):
        raise ValueError("Select measurement trials to delete.")
    if signature(source) != snapshot.source_signature:
        raise OSError("The original changed since loading. No trials were deleted; reopen the file first.")
    backup = source.with_name(source.stem+".deletion-backup.mesc")
    if backup.exists():
        raise OSError(f"A recovery copy already exists: {backup}. No deletion was attempted.")
    mutation_started = False
    backup_created = False
    modified = int(time.time())
    try:
        with binary_file(source, write=True) as stream:
            if signature(source) != snapshot.source_signature:
                raise OSError("The original changed before deletion.")
            with h5py.File(stream, "r") as file:
                for path in paths:
                    if path not in file or not isinstance(file[path], h5py.Group):
                        raise ValueError(f"Not a measurement trial: {path}")
                    attrs = file[path].attrs
                    role = native(attrs.get("ImageRole"))
                    label = str(native(attrs.get("ImageRoleDebugString", "measurement"))).casefold()
                    try:
                        auxiliary = int(role) != 0 if role is not None else label != "measurement"
                    except (TypeError, ValueError):
                        auxiliary = label != "measurement"
                    if auxiliary:
                        raise ValueError(f"Not a measurement trial: {path}")
                def dependency(name, obj):
                    if not re.fullmatch(r"MSession_\d+/MUnit_\d+", name) or '/'+name in paths:
                        return
                    for key, value in obj.attrs.items():
                        if key.endswith("ImagePath"):
                            value = value.decode('utf-8') if isinstance(value, bytes) else value
                            if isinstance(value, str) and value in paths:
                                raise ValueError(f"{value} is referenced by {name}; delete was not started.")
                file.visititems(dependency)
            stream.seek(0)
            with backup.open("xb") as dest:
                backup_created = True
                total, size = 0, snapshot.source_signature[2]
                while data := stream.read(8*1024*1024):
                    check_cancel(cancel)
                    dest.write(data)
                    total += len(data)
                    if progress:
                        progress(round(70*total/max(1, size)), f"Preparing recovery copy of {source.name}…")
                dest.flush()
                os.fsync(dest.fileno())
            check_cancel(cancel)
            if total != size or signature(source) != snapshot.source_signature:
                raise OSError("The original changed while preparing deletion.")
            stream.seek(0)
            mutation_started = True
            # Once writing starts, complete verification even if Cancel is
            # clicked. The next file in a batch can still be cancelled.
            with h5py.File(stream, "r+") as file:
                _remove_trials(file, paths, modified)
            stream.flush()
            os.fsync(stream.fileno())
            stream.seek(0)
            comments = _verify_trial_deletion(stream, backup, paths)
        snapshot.source_signature = signature(source)
        if snapshot.path != source:
            with h5py.File(snapshot.path, "r+") as file:
                _remove_trials(file, paths, modified)
                for path, text in comments.items():
                    file[path].attrs["Comment"] = text
                file.flush()
        try:
            units = index_file(snapshot.path)
        except ValueError as exc:
            if str(exc) != "No MSession/MUnit recordings were found in this HDF5 file.":
                raise
            units = []
        for unit in units:
            unit.source_file = source
        snapshot.units = units
        backup.unlink()
        return units
    except BaseException as exc:
        if not mutation_started:
            if backup_created:
                backup.unlink(missing_ok=True)
            if isinstance(exc, CancelledError):
                raise
            raise OSError(f"No trials were deleted: {exc}") from exc
        raise OSError(f"Deletion could not be fully verified: {exc}. Recovery copy retained at {backup}. "
                      "Keep the file closed in Femtonics and restore that copy if necessary.") from exc
