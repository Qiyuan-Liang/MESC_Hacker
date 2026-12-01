# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from __future__ import annotations

import logging
from threading import Event

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from .models import CancelledError


def discard_private_result(value):
    # A canceled disk-open result may never reach the window's snapshot list.
    # Release only that object's generated private copy and its own marker handle.
    from .file_access import Snapshot
    if isinstance(value, Snapshot):value.close()


class Signals(QObject):
    result = Signal(object)
    error = Signal(str)
    progress = Signal(int, str)
    finished = Signal()


class GuiCallbacks(QObject):
    """Deliver viewer callbacks on the owner's GUI thread, including closures."""
    def __init__(self,owner,worker,receive,error=None):
        super().__init__(owner)
        self.owner=owner;self.worker=worker;self.receive=receive;self.error=error
        self.finished_callbacks=[]
        self.progress_callback=None

    @Slot(int,str)
    def progress(self,value,text):
        if not self.owner._closing and not self.worker.cancel.is_set() and self.progress_callback:
            self.progress_callback(value,text)

    @Slot(object)
    def result(self,value):
        if not self.owner._closing:
            try:self.receive(value)
            except Exception as exc:
                logging.exception('Could not display background result')
                self.failed(str(exc))
        else:
            discard_private_result(value)

    @Slot(str)
    def failed(self,message):
        if not self.owner._closing and not self.worker.cancel.is_set():
            (self.error or self.owner.show_error)(message)

    @Slot()
    def done(self):
        self.owner.workers.discard(self.worker)
        if not self.owner._closing:
            for callback in self.finished_callbacks:callback()
        self.deleteLater()


class Worker(QRunnable):
    def __init__(self, function):
        super().__init__()
        self.function = function
        self.signals = Signals()
        self.cancel = Event()

    @Slot()
    def run(self):
        try:
            value = self.function(self.cancel, self.signals.progress.emit)
            if not self.cancel.is_set():
                self.signals.result.emit(value)
            # ExportResult deliberately reports completed files even after cancellation.
            elif hasattr(value, "cancelled"):
                self.signals.result.emit(value)
            else:
                discard_private_result(value)
        except CancelledError:
            pass
        except Exception as exc:
            logging.exception("Background operation failed")
            self.signals.error.emit(str(exc))
        finally:
            self.signals.finished.emit()

