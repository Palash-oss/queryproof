"""Where Vercel looks for the app. Everything else starts queryproof.api:app itself."""

import sys
from pathlib import Path

# In case the host copies these files without installing the package.
sys.path.insert(0, str(Path(__file__).parent / "src"))

from queryproof.api import app  # noqa: E402

__all__ = ["app"]
