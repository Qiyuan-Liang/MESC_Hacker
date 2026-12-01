# Mandatory: Do not modify ANY existing MES program, code, or installation file.
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QCheckBox, QMenu, QScrollBar, QSlider, QTabBar

from mesc_reader_app.qt_setup import configure_light_theme


def test_light_theme_replaces_dark_system_palette(qapp, qtbot):
    original = qapp.palette()
    try:
        dark = QPalette()
        for role in (QPalette.Window, QPalette.Base, QPalette.Button):
            dark.setColor(role, QColor("#202020"))
        dark.setColor(QPalette.Text, QColor("white"))
        qapp.setPalette(dark)
        configure_light_theme(qapp)
        assert qapp.style().objectName().lower() == "fusion"
        for widget_type in (QCheckBox, QMenu, QScrollBar, QSlider, QTabBar):
            widget = widget_type()
            qtbot.addWidget(widget)
            for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
                palette = widget.palette()
                assert palette.color(group, QPalette.Window).lightness() > 230
                assert palette.color(group, QPalette.Button).lightness() > 230
                assert palette.color(group, QPalette.Base).name() == "#ffffff"
                assert palette.color(group, QPalette.Text).lightness() < 170
    finally:
        qapp.setPalette(original)
