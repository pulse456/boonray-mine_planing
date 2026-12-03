"""Point the frozen module's provenance lookup at its bundled source snapshot.

PyInstaller sets __file__ to a virtual .pyc path. Scientific hashing deliberately
uses original source bytes, not machine-specific bytecode. No algorithm changes.
"""
from pathlib import Path
import sys
import operations_engine
operations_engine.__file__=str(Path(sys._MEIPASS)/'operations_engine.py')
