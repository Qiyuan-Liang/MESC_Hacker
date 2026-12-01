# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from pathlib import Path
import shutil

import h5py
from PySide6.QtWidgets import QMessageBox
from mesc_reader_app.file_access import DirectFile, Snapshot
from mesc_reader_app.reader import index_file
from mesc_reader_app.window import MainWindow


def test_nonzero_legacy_image_roles_are_auxiliary(fixture_file):
    with h5py.File(fixture_file, "r+") as file:
        for number, role in enumerate((3, 4), 1):
            group = file.create_group(f"MSession_1/MUnit_{number}")
            group.attrs.update(MethodType=11, ImageRole=role,
                               ImageRoleDebugString="aicAmplitudes" if role == 3 else "aicFactors")
    units = index_file(fixture_file)
    assert [unit.background for unit in units] == [False, True, True, True]


def test_direct_open_uses_original_without_persistent_handle(fixture_file):
    direct = DirectFile(fixture_file)
    assert direct.path == direct.source == fixture_file.resolve()
    assert direct.units[0].file == fixture_file.resolve()
    assert not direct.removed_backups
    direct.close()
    # Indexing has finished and released HDF5; another writer can open it.
    with h5py.File(fixture_file, "r+") as file:
        assert "MSession_0" in file


def test_multiple_sources_tree_selection_and_comment_identity(qtbot, fixture_file, tmp_path):
    second = tmp_path / "another.mesc"
    shutil.copy2(fixture_file, second)
    with h5py.File(second, "r+") as file:
        file["MSession_0/MUnit_2"].attrs["Comment"] = "Other file"
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    window.open_files([fixture_file, second])
    qtbot.waitUntil(lambda: len(window.snapshot_by_source) == 2 and window.index_worker is None,
                    timeout=20000)
    assert all(isinstance(holder, Snapshot) for holder in window.snapshots)
    assert window.tree.topLevelItemCount() == 2
    assert {window.tree.topLevelItem(i).text(0) for i in range(2)} == {fixture_file.name, second.name}
    assert all(window.tree.topLevelItem(i).child(0).text(0) == "MUnit_2" for i in range(2))
    assert all(window.tree.topLevelItem(i).child(0).text(0) != "MSession_0" for i in range(2))
    first_key = (fixture_file.resolve(), "/MSession_0/MUnit_2")
    second_key = (second.resolve(), "/MSession_0/MUnit_2")
    first, other = window.unit_items[first_key], window.unit_items[second_key]
    first.setSelected(True)
    other.setSelected(True)
    assert {Path(unit.source_file) for unit in window.selected_units()} == {fixture_file.resolve(), second.resolve()}
    window.tree.setCurrentItem(other)
    qtbot.waitUntil(lambda: window.current_unit is not None and window.current_unit.comment == "Other file",
                    timeout=10000)
    assert window.snapshot.source == second.resolve()
    window.edit_comments.setChecked(True)
    other.setText(1, "Edited second")
    assert window.pending_comments == {second_key: "Edited second"}
    with h5py.File(fixture_file, "r") as file:
        assert file["MSession_0/MUnit_2"].attrs["Comment"] == "A:test"
    window.pending_comments.clear()  # No source write in this test.
    window.close()


def test_new_open_can_use_direct_mode_without_replacing_first(qtbot, fixture_file, tmp_path):
    second = tmp_path / "direct.mesc"
    shutil.copy2(fixture_file, second)
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_file(fixture_file)
    qtbot.waitUntil(lambda: len(window.snapshots) == 1 and window.index_worker is None, timeout=10000)
    window.temporary_copy.setChecked(False)
    window.open_file(second)
    qtbot.waitUntil(lambda: len(window.snapshots) == 2 and window.index_worker is None, timeout=10000)
    assert isinstance(window.snapshot_by_source[fixture_file.resolve()], Snapshot)
    assert isinstance(window.snapshot_by_source[second.resolve()], DirectFile)
    assert len(window.units) == 4
    assert window.snapshot_by_source[second.resolve()].path == second.resolve()
    window.close()


def test_comment_save_affects_only_selected_source(qtbot, fixture_file, tmp_path, monkeypatch):
    other_path = tmp_path / "second.mesc"
    shutil.copy2(fixture_file, other_path)
    window = MainWindow()
    qtbot.addWidget(window)
    window.open_files([fixture_file, other_path])
    qtbot.waitUntil(lambda: len(window.snapshots) == 2 and window.index_worker is None,
                    timeout=10000)
    key = "/MSession_0/MUnit_2"
    first = window.unit_items[(fixture_file.resolve(), key)]
    second = window.unit_items[(other_path.resolve(), key)]
    window.edit_comments.setChecked(True)
    first.setText(1, "First edit")
    second.setText(1, "Second edit")
    window.tree.setCurrentItem(first)
    qtbot.waitUntil(lambda: window.snapshot.source == fixture_file.resolve(), timeout=10000)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: QMessageBox.StandardButton.Save)
    window.confirm_save_comments()
    qtbot.waitUntil(lambda: window.comment_worker is None and
                    (fixture_file.resolve(), key) not in window.pending_comments, timeout=10000)
    assert window.pending_comments == {(other_path.resolve(), key): "Second edit"}
    with h5py.File(fixture_file, "r") as file:
        assert file[key].attrs["Comment"] == "First edit"
    with h5py.File(other_path, "r") as file:
        assert file[key].attrs["Comment"] == "A:test"
    window.pending_comments.clear()
    window.close()
