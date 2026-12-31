"""Early-stage studies of a house described in one JSON file."""
import os
import sys

if sys.platform == 'win32':
    # With several threads of its own, the last numpy for Python 3.10 crashes on Windows when a scan is worked through. This has to be set before numpy is read.
    os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')

__version__ = "0.8.0"
