"""Set up Django with ``mcms_settings`` (for scripts that use MCMS itself)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def setup(migrate: bool = False) -> None:
    """Configure Django; with ``migrate``, create the scripts' database."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mcms_settings")
    try:
        import django
    except ImportError:
        sys.exit('This script needs MCMS: pip install "django-mcms>=0.4.0"')
    django.setup()
    if migrate:
        from django.core.management import call_command

        call_command("migrate", interactive=False, verbosity=0)
