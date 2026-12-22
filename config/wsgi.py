"""WSGI entry point. Production hosts run this with DJANGO_SETTINGS_MODULE set."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

application = get_wsgi_application()
