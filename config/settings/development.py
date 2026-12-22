"""Development settings: debug on, emails printed to the console."""
import sys

from .base import *  # noqa: F401,F403
from .base import LOGGING, env_bool

DEBUG = env_bool("DJANGO_DEBUG", True)

INTERNAL_IPS = ["127.0.0.1"]

# Reset emails appear in the terminal running `runserver`.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# While running tests, hide the expected 403/404 warnings so real failures stand out.
if len(sys.argv) > 1 and sys.argv[1] == "test":
    LOGGING["handlers"]["console"]["level"] = "ERROR"
