"""Asymmetric image/display parity and transport fault tests, no real API."""
import json
from threading import Thread,Event
from time import sleep
import numpy as np
import pytest
from mesc_reader_app.femtoapi_transport import ReadOnlyFemtoAPI
from mesc_reader_app.femtoapi_binary.client import FemtoAPIBusy,FemtoAPIReadTimeout


@pytest.mark.parametrize('flip_x,flip_y',[(False,False),(True,False),(False,True),(True,True)])
def test_mes_display_flags_do_not_change_raw_pixels_or_coordinates(qtbot,tmp_path,flip_x,flip_y):
    from test_cell_map import volume_project
    from mesc_reader_app.cell_map.window import CellMapWindow
    from mesc_reader_app.cell_map.storage import synchronize
    volume,project=volume_project();pixels=volume.pixels.copy()
    project.image_metadata.update(display_invert_x=flip_x,display_invert_y=flip_y)
    window=CellMapWindow();qtbot.addWidget(window)
    window.set_volume(volume,project.image_metadata,'test',project,initial_plane=2)
    assert window.current_z==2
    assert window.viewer.view.state['xInverted'] is flip_x
    assert window.viewer.view.state['yInverted'] is flip_y
    np.testing.assert_array_equal(window.stack.pixels,pixels)
    synchronize(project)
    np.testing.assert_allclose([project.cells[0].physical_x,project.cells[0].physical_y,project.cells[0].physical_z],[94,-198,-16996])
    window.project_path=tmp_path/'display.cellmap';assert window.save_project()
    window.load_project(window.project_path)
    assert window.viewer.view.state['xInverted'] is flip_x
    assert window.viewer.view.state['yInverted'] is flip_y
    window.close()


def test_legacy_mes_and_tiff_orientation_defaults(qtbot,tmp_path):
    import tifffile
    from test_cell_map import volume_project
    from mesc_reader_app.cell_map.window import CellMapWindow
    volume,project=volume_project();window=CellMapWindow();qtbot.addWidget(window)
    window.set_volume(volume,project.image_metadata,'legacy MES',project)
    assert not window.viewer.view.state['yInverted']
    path=tmp_path/'test.ome.tif'
    tifffile.imwrite(path,np.arange(3*4*5,dtype='uint16').reshape(3,4,5),metadata={'axes':'ZYX'})
    window.open_image(path)
    assert window.viewer.view.state['yInverted']
    window._saved_project_state=window.project.to_dict();window.close()


def test_timeout_discards_socket_and_never_consumes_late_reply():
    class Socket:
        sends=[];aborted=0
        def send(self,command):self.sends.append(command)
        def recv(self):raise TimeoutError('simulated delayed reply')
        def abort(self):self.aborted+=1
    socket=Socket();api=ReadOnlyFemtoAPI(socket)
    with pytest.raises(ConnectionError,match='no request was replayed'):api.query('getFileList')
    assert api.ws is None and socket.aborted==1 and len(socket.sends)==1
    with pytest.raises(RuntimeError,match='Not connected'):api.query('getFileList')
    assert len(socket.sends)==1


@pytest.mark.parametrize('abort_error',[False,True])
def test_failed_socket_shutdown_releases_descriptor_even_if_abort_fails(abort_error):
    class Socket:
        closed=False
        def abort(self):
            if abort_error:raise OSError('already disconnected')
        def shutdown(self):self.closed=True
    socket=Socket();api=ReadOnlyFemtoAPI(socket);api.close();api.close()
    assert socket.closed and api.ws is None


def test_shared_text_socket_serializes_requests():
    class Socket:
        pending=0;maximum=0
        def send(self,command):
            self.pending+=1;self.maximum=max(self.maximum,self.pending);sleep(.01)
        def recv(self):self.pending-=1;return '[]'
    socket=Socket();api=ReadOnlyFemtoAPI(socket);answers=[]
    threads=[Thread(target=lambda:answers.append(api.query('getFileList'))) for _ in range(4)]
    for t in threads:t.start()
    for t in threads:t.join(timeout=2)
    assert answers==[[],[],[],[]] and socket.maximum==1


def test_explicit_text_busy_is_not_a_disconnect():
    class Socket:
        def send(self,command):pass
        def recv(self):return json.dumps('Server is busy!')
    socket=Socket();api=ReadOnlyFemtoAPI(socket)
    with pytest.raises(FemtoAPIBusy):api.query('getFileList')
    assert api.ws is socket


def test_binary_timeout_does_not_start_json_read(repo,monkeypatch):
    from test_binary_download import install
    from test_spike_binary import FakeBinary
    from mesc_reader_app import femtoapi_transport as transport
    r,api,unit,_=repo
    class TimeoutClient(FakeBinary):
        def read_raw(self,*args):raise FemtoAPIReadTimeout('simulated timeout')
    client=TimeoutClient(api);install(monkeypatch,api,client);api.audit.clear()
    with pytest.raises(FemtoAPIReadTimeout):transport.download_recording(api,unit.api_handle)
    assert client.closed
    assert not any(a['method']=='readRawChannelDataJSON' for a in api.audit)


def test_closing_waits_without_blocking_qt(qtbot):
    from PySide6.QtCore import QTimer
    from mesc_reader_app.femto_window import FemtoMainWindow
    window=FemtoMainWindow(viewer_only=True);qtbot.addWidget(window)
    window.connection_timer.stop();window.show();release=Event();started=Event()
    def work(cancel,progress):started.set();release.wait(3)
    window.start_worker(work,lambda value:None)
    qtbot.waitUntil(started.is_set)
    assert not window.close()
    assert window.isVisible()
    # If close blocked Qt, this timer could not release the waiting job.
    QTimer.singleShot(5,release.set)
    qtbot.waitUntil(lambda:not window.isVisible(),timeout=2000)
    assert not window.workers


def test_gui_result_error_is_reported_instead_of_escaping_qt(qtbot):
    from mesc_reader_app.workers import Worker,GuiCallbacks
    from mesc_reader_app.femto_window import FemtoMainWindow
    window=FemtoMainWindow(viewer_only=True);qtbot.addWidget(window);window.connection_timer.stop()
    messages=[]
    def fail(value):raise ValueError('bad display result')
    callbacks=GuiCallbacks(window,Worker(lambda *args:None),fail,messages.append)
    callbacks.result(None)
    assert messages==['bad display result']
    window.close()


def test_private_open_result_is_released_if_window_is_closing(qtbot,fixture_file):
    from mesc_reader_app.workers import Worker,GuiCallbacks
    from mesc_reader_app.file_access import Snapshot
    from mesc_reader_app.femto_window import FemtoMainWindow
    from pathlib import Path
    window=FemtoMainWindow(viewer_only=True);qtbot.addWidget(window);window.connection_timer.stop()
    holder=Snapshot(fixture_file);folder=Path(holder.folder.name)
    window._closing=True
    callbacks=GuiCallbacks(window,Worker(lambda *args:None),lambda value:pytest.fail('Must not publish during close'))
    callbacks.result(holder)
    assert not folder.exists() and fixture_file.exists()
    window.close()


# Existing bounded fake source fixture for binary fault injection.
from test_spike_api_traces import repo
