"""Test runner that keeps uploaded files and generated payslips out of the real media folder."""
import shutil
import tempfile

from django.test.runner import DiscoverRunner
from django.test.utils import override_settings


class TempMediaTestRunner(DiscoverRunner):
    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self._media_dir = tempfile.mkdtemp(prefix="hr-portal-test-media-")
        self._media_override = override_settings(MEDIA_ROOT=self._media_dir)
        self._media_override.enable()

    def teardown_test_environment(self, **kwargs):
        self._media_override.disable()
        shutil.rmtree(self._media_dir, ignore_errors=True)
        super().teardown_test_environment(**kwargs)
