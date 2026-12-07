"""VimanPath - start the app.

Run:  python main.py
"""

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from app import APP_DISPLAY_NAME
from app.config import Settings
from app.i18n import T
from app.mainwindow import MainWindow, apply_font
from app.resources import resource


def main() -> int:
    if sys.platform.startswith("win"):
        # Lets Windows show our own icon in the taskbar and on notifications.
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VimanPath.AircraftTracker")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setOrganizationName("VimanPath")
    icon = QIcon(resource("assets", "vimanpath.png"))
    app.setWindowIcon(icon)

    settings = Settings.load()
    T.set_language(settings["language"])
    apply_font(app, settings["language"])

    window = MainWindow(app, settings, icon)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
