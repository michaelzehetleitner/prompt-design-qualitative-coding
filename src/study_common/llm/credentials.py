"""Load one API key inside the call process; never execute dotenv contents."""

from __future__ import annotations

import os
from pathlib import Path

from study_common.llm.errors import ProviderError

# The Belegwerk data folder and where it keeps API keys (``<data>/credentials/<name>``).
# BELEGWERK_DATA overrides the folder.
DATA_ENV = "BELEGWERK_DATA"
DATA_DEFAULT = "~/Belegwerk-Daten"


def workspace_credential_file(name="openai.env"):
    """``<data>/credentials/<name>``, the data folder being ``$BELEGWERK_DATA`` or ``~/Belegwerk-Daten``. Only the
    path: :func:`load_api_key` reads the key from it, after the environment, and never executes it."""
    return Path(os.environ.get(DATA_ENV) or DATA_DEFAULT).expanduser() / "credentials" / name


def load_api_key(credential_file=None, variable="OPENAI_API_KEY"):
    key = os.environ.get(variable)
    if key:
        return key
    if credential_file is not None:
        try:
            with Path(credential_file).open(encoding="utf-8") as stream:
                for line in stream:
                    line = line.strip()
                    if line.startswith("export "):
                        line = line[7:].lstrip()
                    name, separator, value = line.partition("=")
                    if separator and name.strip() == variable:
                        value = value.strip()
                        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
                            value = value[1:-1]
                        elif " #" in value:
                            value = value.split(" #", 1)[0].rstrip()
                        if value:
                            return value
        except (OSError, UnicodeError):
            pass
    raise ProviderError(f"{variable} is unavailable; supply an environment key or explicit credential file")
