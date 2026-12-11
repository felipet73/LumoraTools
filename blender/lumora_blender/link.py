"""Lumora Link inside the add-on: the vendored copy in the package, or the repo's for development."""

try:  # packaged add-on (scripts/package.py copies lumora_link here)
    from .lumora_link import LinkError, LinkServer, MainThreadQueue, panel_url  # noqa: F401
except ImportError:  # running from the repository
    import os
    import sys

    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "link"))
    from lumora_link import LinkError, LinkServer, MainThreadQueue, panel_url  # noqa: F401
