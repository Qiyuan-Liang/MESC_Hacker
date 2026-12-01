"""GUI-thread and close-boundary tests, without microscope or native files.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
from PySide6.QtCore import QThread
from mesc_reader_app.window import MainWindow


def test_background_callback_closures_run_on_gui_thread(qtbot,qapp):
    w=MainWindow();qtbot.addWidget(w);received=[];errors=[];finished=[]
    worker=w.start_worker(lambda cancel,progress:42,lambda value:received.append((value,QThread.currentThread())),autostart=False)
    worker.gui_callbacks.finished_callbacks.append(lambda:finished.append(QThread.currentThread()))
    w.pool.start(worker);qtbot.waitUntil(lambda:bool(finished),timeout=5000)
    assert received==[(42,qapp.thread())] and finished==[qapp.thread()]
    def fail(cancel,progress):raise ValueError('synthetic background failure')
    worker=w.start_worker(fail,lambda value:None,lambda message:errors.append((message,QThread.currentThread())))
    qtbot.waitUntil(lambda:bool(errors),timeout=5000)
    assert errors==[('synthetic background failure',qapp.thread())]
    w.close()


def test_late_error_and_result_are_suppressed_after_close_boundary(qtbot):
    w=MainWindow();qtbot.addWidget(w);called=[]
    def fail(cancel,progress):raise ValueError('late synthetic failure')
    worker=w.start_worker(fail,lambda value:called.append('result'),lambda message:called.append('error'),autostart=False)
    worker.gui_callbacks.finished_callbacks.append(lambda:called.append('finished widget update'))
    w._closing=True;w.pool.start(worker)
    qtbot.waitUntil(lambda:worker not in w.workers,timeout=5000)
    assert not called
    w.close()
