"""Windows-safe project JSON transport, independent of microscope operations.

MANDATORY: Do not modify ANY existing MES program, code, or installation file.
Retries below apply only to file publication, never hardware callbacks/commands.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import time


@contextmanager
def shared_reader(path):
    """Read one immutable snapshot; live producers never replace that path."""
    with open(path, 'r', encoding='utf-8') as stream:
        yield stream


def read_json(path):
    with shared_reader(path) as stream:
        return json.load(stream)


def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
    # Same bytes, request ID and expiry throughout; never repeat a hardware action.
    for attempt in range(6):
        try:
            os.replace(temporary, path)
            return
        except OSError as error:
            if os.name != 'nt' or getattr(error, 'winerror', None) not in (5, 32, 33) or attempt == 5:
                raise
            time.sleep(0.02 * (attempt + 1))
