import pytest


@pytest.fixture(autouse=True)
def media_root(settings, tmp_path):
    """Use temporary directory for media files during tests"""
    settings.MEDIA_ROOT = tmp_path / 'media'
    settings.MEDIA_ROOT.mkdir(exist_ok=True)
    return settings.MEDIA_ROOT


@pytest.fixture
def enable_db_access_for_all_tests(db):
    pass
