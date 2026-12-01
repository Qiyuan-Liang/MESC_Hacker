# Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""Keep the chosen Qt wheel independent of another Qt installation in Conda."""
import os
from pathlib import Path

os.environ["PYQTGRAPH_QT_LIB"] = "PySide6"
os.environ["QT_STYLE_OVERRIDE"] = "Fusion"

import PySide6
from PySide6.QtCore import QCoreApplication


def configure_qt():
    plugins = Path(PySide6.__file__).parent / "Qt" / "plugins"
    if plugins.is_dir():
        os.environ["QT_PLUGIN_PATH"] = str(plugins)
        QCoreApplication.setLibraryPaths([str(plugins)])
        os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(plugins / "platforms")


configure_qt()


def configure_light_theme(app):
    """Use one light appearance, including controls not covered by our CSS."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPalette

    # Qt 6.8+ also informs the platform integration (e.g. Windows chrome).
    # The explicit palette is needed for older Qt and offscreen platforms too.
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):
        hints.setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    palette = QPalette()
    colors = {
        "Window": "#f4f6f8", "WindowText": "#25364a",
        "Base": "#ffffff", "AlternateBase": "#edf1f5",
        "Text": "#25364a", "Button": "#edf1f5", "ButtonText": "#25364a",
        "BrightText": "#ffffff", "Light": "#ffffff", "Midlight": "#e6ebf0",
        "Mid": "#cbd5df", "Dark": "#8999a8", "Shadow": "#657789",
        "Highlight": "#147d85", "HighlightedText": "#ffffff",
        "ToolTipBase": "#ffffff", "ToolTipText": "#25364a",
        "Link": "#147d85", "LinkVisited": "#61558a",
        "PlaceholderText": "#657789", "Accent": "#147d85",
    }
    for name, color in colors.items():
        role = getattr(QPalette.ColorRole, name, None)
        if role is not None:
            palette.setColor(role, QColor(color))
    for name in ("WindowText", "Text", "ButtonText", "PlaceholderText"):
        palette.setColor(QPalette.ColorGroup.Disabled,
                         getattr(QPalette.ColorRole, name), QColor("#8896a4"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Highlight,
                     QColor("#dce3e9"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.HighlightedText,
                     QColor("#657789"))
    app.setPalette(palette)
