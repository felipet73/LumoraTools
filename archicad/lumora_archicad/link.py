"""Lumora Link for the companion: the installed/vendored package, or the repository copy."""

try:
    from .lumora_link import LinkError, LinkServer  # noqa: F401  (vendored by scripts/package.py)
except ImportError:
    try:
        from lumora_link import LinkError, LinkServer  # noqa: F401
    except ImportError:  # running from the repository
        import os
        import sys

        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "link"))
        from lumora_link import LinkError, LinkServer  # noqa: F401
