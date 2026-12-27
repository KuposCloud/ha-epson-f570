"""Test setup."""
import pytest


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    """Load the plugin from this repository."""
