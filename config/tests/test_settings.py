import os
import subprocess
import sys

import pytest
from django.conf import settings

LOAD_SETTINGS = "import django; django.setup()"


def load_settings_without(*names):
    env = {k: v for k, v in os.environ.items() if k not in names}
    return subprocess.run([sys.executable, "-c", LOAD_SETTINGS], env=env, capture_output=True, text=True, cwd=settings.BASE_DIR)


@pytest.mark.parametrize("name", ["DB_HOST", "DB_PASSWORD"])
def test_refuses_to_start_without_database_settings(name):
    # A silent localhost default once pointed a host-run command at an unrelated Postgres.
    result = load_settings_without(name)

    assert result.returncode != 0
    assert f"{name} is not set" in result.stderr


def test_starts_when_database_settings_are_present():
    assert load_settings_without().returncode == 0
