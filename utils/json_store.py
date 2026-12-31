"""Publish complete JSON snapshots without exposing in-progress writes."""
import json
import os
from tempfile import NamedTemporaryFile


def write_cache(path, data, *, indent=None):
    """Readers must see a complete old or new snapshot, even during refresh."""
    temp_path = None
    try:
        with NamedTemporaryFile('w', dir=os.path.dirname(path), delete=False) as handle:
            temp_path = handle.name
            json.dump(data, handle, indent=indent)
        os.replace(temp_path, path)
        temp_path = None
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)
