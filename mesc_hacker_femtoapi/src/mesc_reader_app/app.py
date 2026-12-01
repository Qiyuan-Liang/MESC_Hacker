# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from __future__ import annotations

import argparse
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys

# Select one binding even in research environments that also contain PyQt5.
os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"

from .qt_setup import configure_qt, configure_light_theme

from PySide6.QtCore import QStandardPaths, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication
import pyqtgraph as pg

from .window import STYLE
from .femto_window import FemtoMainWindow as MainWindow
from . import APP_NAME, __version__


def main():
    parser = argparse.ArgumentParser(description="Femtonics MESC Hacker")
    parser.add_argument("file", nargs="?")
    parser.add_argument("--viewer-only", action="store_true", help="Browse recordings without microscope control")
    parser.add_argument("--smoke-check", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--smoke-check-mes86", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--output", help=argparse.SUPPRESS)
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    configure_qt()
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setOrganizationName("MESCFOV")
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent/'assets/smile.png')))
    configure_light_theme(app)
    app.setStyleSheet(STYLE)
    pg.setConfigOptions(imageAxisOrder="row-major", antialias=True, useOpenGL=False)
    log_dir = Path(__file__).resolve().parents[2] / "runtime" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir/"mesc-reader.log", maxBytes=2_000_000, backupCount=2)
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(message)s")
    window = MainWindow(viewer_only=args.viewer_only)
    window.show()
    QTimer.singleShot(0, window.cleanup_previous_copies)
    # Windows may release a terminated process's file handles shortly after
    # startup; a second bounded pass picks up a copy missed on the first pass.
    QTimer.singleShot(5000, window.cleanup_previous_copies)
    if args.smoke_check_mes86:
        from .verification86 import verify_application
        verify_application(app, window, Path(args.file), Path(args.output))
    elif args.smoke_check:
        from .verification import verify_application
        verify_application(app, window, Path(args.file), Path(args.output))
    elif args.file:
        QTimer.singleShot(0, lambda: window.open_file(args.file))
    sys.exit(app.exec())
