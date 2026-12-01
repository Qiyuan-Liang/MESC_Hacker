# Mandatory: Do not modify ANY existing MES program, code, or installation file.
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from mesc_reader_app.file_access import (
    SNAPSHOT_MAGIC, SNAPSHOT_MARKER, DirectFile, Snapshot, cleanup_stale_snapshots,
)
from mesc_reader_app.window import MainWindow


def test_all_zero_recording_is_reported_without_modification(tmp_path, monkeypatch):
    import mesc_reader_app.file_access as access
    source = tmp_path / "lost.mesc"
    source.write_bytes(bytes(4096))
    monkeypatch.setattr(access.tempfile, "tempdir", str(tmp_path))
    for loader in (DirectFile, Snapshot):
        with pytest.raises(OSError, match="contains only zero bytes"):
            loader(source)
        assert source.read_bytes() == bytes(4096)
        assert not list(tmp_path.glob("mesc-reader-*"))


def test_crashed_snapshot_is_recovered_but_live_copy_is_not(fixture_file, tmp_path, monkeypatch):
    import mesc_reader_app.file_access as access
    monkeypatch.setattr(access.tempfile, "tempdir", str(tmp_path))
    snapshot = Snapshot(fixture_file)
    folder = snapshot.path.parent
    assert folder.exists()
    assert cleanup_stale_snapshots(tmp_path) == []  # Held by this process.
    # Simulate a hard quit: no TemporaryDirectory finalizer, OS lock released.
    snapshot.folder._finalizer.detach()
    snapshot._owner.close()
    snapshot._owner = None
    monkeypatch.setattr(access, "_process_alive", lambda pid: False)
    deadline = time.monotonic() + 5
    while folder.exists() and time.monotonic() < deadline:
        cleanup_stale_snapshots(tmp_path)
        if folder.exists():
            time.sleep(0.1)
    if folder.exists() and os.name == "nt":
        pytest.xfail("Windows still holds a killed process's file briefly; deferred cleanup retries on launch or from the File menu")
    assert not folder.exists()
    assert fixture_file.exists()


def test_unmarked_or_suspicious_snapshot_is_retained(tmp_path):
    old = tmp_path / "mesc-reader-old-release"
    old.mkdir()
    (old / "sample.mesc").write_bytes(b"not ours")
    token = "a" * 32
    suspicious = tmp_path / f"mesc-reader-{token}-12345678"
    suspicious.mkdir()
    (suspicious / SNAPSHOT_MARKER).write_text(json.dumps({
        "magic": SNAPSHOT_MAGIC, "token": token, "copy_name": "sample.mesc"}))
    (suspicious / "sample.mesc").write_bytes(b"data")
    (suspicious / "user-note.txt").write_text("keep")
    old_marker = tmp_path / f"mesc-reader-{'b' * 32}-12345678"
    old_marker.mkdir()
    (old_marker / SNAPSHOT_MARKER).write_text(json.dumps({
        "magic": SNAPSHOT_MAGIC, "token": "b" * 32, "copy_name": "sample.mesc"}))
    (old_marker / "sample.mesc").write_bytes(b"old marker has no owner PID")
    assert cleanup_stale_snapshots(tmp_path) == []
    assert (old / "sample.mesc").exists()
    assert (suspicious / "user-note.txt").exists()
    assert (old_marker / "sample.mesc").exists()


def test_live_copy_in_another_process_survives_then_crash_copy_is_cleaned(fixture_file, tmp_path):
    environment = dict(os.environ, TMPDIR=str(tmp_path), TMP=str(tmp_path), TEMP=str(tmp_path))
    child = subprocess.Popen([sys.executable, "-c",
        "import sys,time; from mesc_reader_app.file_access import Snapshot; "
        "copy=Snapshot(sys.argv[1]); print(copy.path.parent,flush=True); time.sleep(60)",
        str(fixture_file)], stdout=subprocess.PIPE, text=True, env=environment)
    folder = None
    try:
        folder = Path(child.stdout.readline().strip())
        assert folder.parent.resolve() == tmp_path.resolve()
        assert folder.exists()
        assert cleanup_stale_snapshots(tmp_path) == []
        assert (folder / fixture_file.name).exists()
    finally:
        child.kill()
        child.wait(timeout=10)
        child.stdout.close()
    deadline = time.monotonic() + 5
    while folder.exists() and time.monotonic() < deadline:
        cleanup_stale_snapshots(tmp_path)
        if folder.exists():
            time.sleep(0.1)
    assert not folder.exists()


def test_context_close_releases_only_selected_file(qtbot, fixture_file, tmp_path):
    second = tmp_path / "another.mesc"
    shutil.copy2(fixture_file, second)
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    window.open_files([fixture_file, second])
    qtbot.waitUntil(lambda: len(window.snapshots) == 2 and window.index_worker is None,
                    timeout=10000)
    first_holder = window.snapshot_by_source[fixture_file.resolve()]
    first_copy = first_holder.path
    # A recovery copy is removed only after byte-for-byte non-comment check.
    recovery = fixture_file.with_name("small.comments-backup.mesc")
    shutil.copy2(fixture_file, recovery)
    root = window.file_items[fixture_file.resolve()]
    assert window.source_for_item(root) == fixture_file.resolve()
    assert window.source_for_item(root.child(0)) == fixture_file.resolve()
    window.tree.setCurrentItem(window.unit_items[(fixture_file.resolve(), "/MSession_0/MUnit_2")])
    qtbot.waitUntil(lambda: window.current_unit is not None and
                    window.unit_key(window.current_unit)[0] == fixture_file.resolve(), timeout=10000)
    window.open_trace()
    trace = window.trace_dialogs[-1]
    qtbot.waitUntil(lambda: trace.data is not None, timeout=10000)
    assert window.close_source(fixture_file)
    assert trace.closing
    assert not first_copy.exists()
    assert not recovery.exists()
    assert fixture_file.resolve() not in window.snapshot_by_source
    assert second.resolve() in window.snapshot_by_source
    assert window.tree.topLevelItemCount() == 1
    window.close()


def test_close_asks_before_discarding_comments_and_keeps_unverified_backup(qtbot, fixture_file, monkeypatch):
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_file(fixture_file)
    qtbot.waitUntil(lambda: window.index_worker is None and window.current_unit is not None,
                    timeout=10000)
    key = (fixture_file.resolve(), "/MSession_0/MUnit_2")
    window.edit_comments.setChecked(True)
    window.unit_items[key].setText(1, "unsaved")
    recovery = fixture_file.with_name("small.comments-backup.mesc")
    recovery.write_bytes(b"unverified recovery data")
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    assert not window.close_source(fixture_file)
    assert fixture_file.resolve() in window.snapshot_by_source
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    assert window.close_source(fixture_file)
    assert not window.pending_comments
    assert recovery.read_bytes() == b"unverified recovery data"
    assert "unverified recovery backup" in window.status.text()
    window.close()
