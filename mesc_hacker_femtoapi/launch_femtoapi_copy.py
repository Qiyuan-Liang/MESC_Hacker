"""Launch only this copied app, even if another MESC Hacker is installed.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from mesc_reader_app.app import main

if __name__ == "__main__":
    main()
