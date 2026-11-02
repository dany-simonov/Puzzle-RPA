import pytest

from backend.data.source import DataSource


@pytest.fixture(scope="session")
def source():
    return DataSource()
