# Mandatory: Do not modify ANY existing MES program, code, or installation file.
import shutil
from threading import Event

import h5py
import numpy as np
import pytest

from mesc_reader_app.file_access import DirectFile, Snapshot, delete_trials, signature
from mesc_reader_app.models import CancelledError


def add_survivor(path):
    with h5py.File(path, 'r+') as file:
        file.copy('MSession_0/MUnit_2', 'MSession_0/MUnit_5')
        file['MSession_0'].attrs['VecMUnitsSize'] = np.uint64(6)
        file['MSession_0/MUnit_5'].attrs['Comment'] = 'Keep'


@pytest.mark.parametrize('loader', [Snapshot, DirectFile])
def test_confirmed_deletion_preserves_survivors_links_ids_and_no_backup(fixture_file, loader):
    add_survivor(fixture_file)
    holder = loader(fixture_file)
    try:
        units = delete_trials(holder, ['/MSession_0/MUnit_2'])
        assert {u.path for u in units} == {'/MSession_0/MUnit_5', '/MSession_1/MUnit_0'}
        assert holder.source_signature == signature(fixture_file)
        for path in {fixture_file, holder.path}:
            with h5py.File(path, 'r') as file:
                assert 'MSession_0/MUnit_2' not in file
                keep = file['MSession_0/MUnit_5']
                assert keep.attrs['Comment'] == 'Keep'
                assert keep.attrs['BackgroundImagePath'] in file
                np.testing.assert_array_equal(keep['Channel_0'][:], np.arange(35).reshape(1, 7, 5))
                assert file['MSession_0'].attrs['VecMUnitsSize'] == 6
                assert file.attrs['NeedsH5Repack'] == 1
        assert not fixture_file.with_name('small.deletion-backup.mesc').exists()
    finally:
        holder.close()


def test_failed_deletion_verification_retains_original_recovery(fixture_file, monkeypatch):
    import mesc_reader_app.file_access as access
    add_survivor(fixture_file)
    original = fixture_file.read_bytes()
    holder = Snapshot(fixture_file)
    monkeypatch.setattr(access, '_verify_trial_deletion', lambda *args: (_ for _ in ()).throw(OSError('simulated verification failure')))
    try:
        with pytest.raises(OSError, match='Recovery copy retained'):
            delete_trials(holder, ['/MSession_0/MUnit_2'])
        backup = fixture_file.with_name('small.deletion-backup.mesc')
        assert backup.read_bytes() == original
    finally:
        holder.close()


def test_cancelled_or_changed_original_never_deletes(fixture_file):
    holder = Snapshot(fixture_file)
    try:
        cancel = Event(); cancel.set()
        with pytest.raises(CancelledError):
            delete_trials(holder, ['/MSession_0/MUnit_2'], cancel)
        assert not fixture_file.with_name('small.deletion-backup.mesc').exists()
        with h5py.File(fixture_file, 'r+') as file:
            file['MSession_0/MUnit_2'].attrs['Comment'] = 'Changed elsewhere'
        with pytest.raises(OSError, match='original changed'):
            delete_trials(holder, ['/MSession_0/MUnit_2'])
        with h5py.File(fixture_file, 'r') as file:
            assert 'MSession_0/MUnit_2' in file
    finally:
        holder.close()


def test_existing_recovery_and_referenced_trial_are_not_deleted(fixture_file):
    add_survivor(fixture_file)
    with h5py.File(fixture_file, 'r+') as file:
        file['MSession_0/MUnit_5'].attrs['BackgroundImagePath'] = '/MSession_0/MUnit_2'
    holder = DirectFile(fixture_file)
    with pytest.raises(OSError, match='referenced'):
        delete_trials(holder, ['/MSession_0/MUnit_2'])
    recovery = fixture_file.with_name('small.deletion-backup.mesc')
    recovery.write_bytes(b'keep this recovery data')
    with pytest.raises(OSError, match='recovery copy already exists'):
        delete_trials(holder, ['/MSession_0/MUnit_2'])
    assert recovery.read_bytes() == b'keep this recovery data'


def test_legacy_auxiliary_without_numeric_role_is_protected(fixture_file):
    with h5py.File(fixture_file, 'r+') as file:
        group = file['MSession_1/MUnit_0']
        del group.attrs['ImageRole']
        group.attrs['ImageRoleDebugString'] = 'background'
    holder = DirectFile(fixture_file)
    with pytest.raises(OSError, match='Not a measurement trial'):
        delete_trials(holder, ['/MSession_1/MUnit_0'])
    assert not fixture_file.with_name('small.deletion-backup.mesc').exists()


def test_gui_trial_delete_cancel_then_confirm_with_multiple_files(qtbot, fixture_file, tmp_path, monkeypatch):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QMessageBox
    from mesc_reader_app.window import MainWindow
    add_survivor(fixture_file)
    second = tmp_path/'another.mesc'
    shutil.copy2(fixture_file, second)
    window = MainWindow()
    window.settings = QSettings(str(tmp_path/'preferences.ini'), QSettings.Format.IniFormat)
    qtbot.addWidget(window)
    window.open_files([fixture_file, second])
    qtbot.waitUntil(lambda: len(window.snapshots) == 2 and window.index_worker is None, timeout=10000)
    keys = [(p.resolve(), '/MSession_0/MUnit_2') for p in (fixture_file, second)]
    window.tree.clearSelection()
    for key in keys:
        window.unit_items[key].setSelected(True)
    # Disabled editing blocks deletion before even showing confirmation.
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: pytest.fail('Unexpected deletion confirmation while editing is disabled'))
    window.confirm_delete_trials()
    assert window.delete_worker is None and window.edit_comments.text() == 'Enable editing'
    window.edit_comments.setChecked(True)
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: QMessageBox.StandardButton.Cancel)
    window.confirm_delete_trials()
    assert window.delete_worker is None
    monkeypatch.setattr(QMessageBox, 'warning', lambda *args: QMessageBox.StandardButton.Yes)
    window.confirm_delete_trials()
    qtbot.waitUntil(lambda: window.last_deletion_result is not None and window.delete_worker is None, timeout=10000)
    assert sum(len(x.deleted) for x in window.last_deletion_result.outcomes) == 2
    assert all(key not in window.unit_items for key in keys)
    for path in (fixture_file, second):
        with h5py.File(path, 'r') as file:
            assert 'MSession_0/MUnit_2' not in file
            assert 'MSession_0/MUnit_5' in file and 'MSession_1/MUnit_0' in file
        assert not path.with_name(path.stem+'.deletion-backup.mesc').exists()
    window.close()
