"""Application entry point."""
from __future__ import annotations
import argparse, sys
from PySide6.QtWidgets import QApplication
from app.ui.window import App
from app.version import __version__

def main() -> None:
    parser = argparse.ArgumentParser(description="Windows media to Discord Rich Presence")
    parser.add_argument("--minimized", action="store_true", help="Start hidden in the system tray")
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("Эта программа предназначена для Windows 10/11.")
    application = QApplication(sys.argv[:1])
    application.setApplicationName("NowPlaying")
    application.setApplicationVersion(__version__)
    window = App(start_minimized=args.minimized)
    if not args.minimized: window.show()
    raise SystemExit(application.exec())

if __name__ == "__main__": main()
