"""Settings used to be named TGSEARCH_*; installs that still set those keep working."""

from __future__ import annotations

import os

PREFIX = "TGPB_"
OLD_PREFIX = "TGSEARCH_"


def adopt_old_names() -> None:
    """Rename every TGSEARCH_* variable of this process to TGPB_*. A TGPB_* one that
    already has a value wins. The old name is removed, so no secret stays behind under it."""
    for old in [name for name in os.environ if name.startswith(OLD_PREFIX)]:
        value, new = os.environ.pop(old), PREFIX + old[len(OLD_PREFIX) :]
        if not os.environ.get(new):
            os.environ[new] = value
