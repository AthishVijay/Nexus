"""Application bootstrap."""
from __future__ import annotations

import logging
import os
import signal
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from . import APP_NAME, __version__
from .config import ASSETS_DIR, DB_PATH, STATE_DIR, ensure_dirs, setup_logging
from .database.db import Database
from .database.repositories import Repositories

log = logging.getLogger("nexus")


def create_app(argv=None) -> tuple[QApplication, object, object]:
    from .services.sync_service import AppCore
    from .ui.main_window import MainWindow
    from .ui.theme import QSS

    app = QApplication.instance() or _new_qapp(argv)
    app.setQuitOnLastWindowClosed(False)  # the main window decides: hide to tray, or quit
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("nexus")  # matches nexus.desktop so Wayland compositors pick up the icon
    app.setWindowIcon(QIcon(str(ASSETS_DIR / "icons" / "nexus.svg")))
    f = QFont("Adwaita Sans")
    f.setPixelSize(13)
    f.setHintingPreference(QFont.PreferNoHinting)
    app.setFont(f)
    app.setStyle("Fusion")
    app.setStyleSheet(QSS.replace(":/nexus/check.svg", str(ASSETS_DIR / "icons" / "check.svg")))

    db = Database(DB_PATH)
    repos = Repositories(db)
    core = AppCore(repos)
    win = MainWindow(core)
    app.aboutToQuit.connect(lambda: (core.shutdown(), db.close()))
    return app, core, win


def _new_qapp(argv=None) -> QApplication:
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    return QApplication(argv or sys.argv)


def _socket_path() -> str:
    """Per-user socket used to keep a single NEXUS running."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return os.path.join(runtime, "nexus.sock") if runtime else str(STATE_DIR / "nexus.sock")


def _hand_off_to_running_instance(path: str) -> bool:
    """If NEXUS is already running, ask it to show its window and return True."""
    sock = QLocalSocket()
    sock.connectToServer(path)
    if not sock.waitForConnected(500):
        return False
    sock.write(b"show\n")
    sock.flush()
    sock.waitForBytesWritten(500)
    sock.disconnectFromServer()
    return True


def main() -> int:
    if "--version" in sys.argv:
        print(f"{APP_NAME} {__version__}")
        return 0
    if "--help" in sys.argv or "-h" in sys.argv:
        print(f"{APP_NAME} {__version__}: personal command center\n\n"
              "  --hidden    start in the system tray\n  --version   print the version and exit")
        return 0
    ensure_dirs()
    setup_logging()
    app = _new_qapp()
    path = _socket_path()
    if _hand_off_to_running_instance(path):
        log.info("NEXUS is already running; brought it to the front")
        return 0
    QLocalServer.removeServer(path)  # clear a stale socket left by a crash
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(path):
        log.warning("Single-instance socket unavailable: %s", server.errorString())

    log.info("Starting NEXUS %s", __version__)
    app, core, win = create_app()

    def on_connection():
        while server.hasPendingConnections():
            c = server.nextPendingConnection()
            c.readyRead.connect(lambda c=c: (c.readAll(), win.show_window()))
            c.disconnected.connect(c.deleteLater)

    server.newConnection.connect(on_connection)
    app._nexus_server = server  # keep it alive for the app's lifetime

    start_hidden = "--hidden" in sys.argv and QSystemTrayIcon.isSystemTrayAvailable()
    if not start_hidden:
        win.show()
    QTimer.singleShot(250, core.startup)
    # let Ctrl+C in a terminal close the app
    signal.signal(signal.SIGINT, lambda *_: win.quit_app())
    t = QTimer()
    t.start(500)
    t.timeout.connect(lambda: None)
    return app.exec()
