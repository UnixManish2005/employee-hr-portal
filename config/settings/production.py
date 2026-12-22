"""
Production settings for Render, PythonAnywhere or any other host.

Set DJANGO_SETTINGS_MODULE=config.settings.production and provide every
variable listed in .env.example through the host's environment settings.
"""
from .base import *  # noqa: F401,F403
from .base import env, env_bool, env_list

DEBUG = False

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# HTTPS and cookies
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", True)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(env("DJANGO_SECURE_HSTS_SECONDS", "3600"))
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = False

# `check --deploy` warns about the two HSTS choices above. They are deliberate:
# preload needs the domain's owner to submit it, and a shared host's subdomains
# are not ours to force onto HTTPS. Silencing exactly these two lets
# `check --deploy --fail-level WARNING` act as a pass/fail gate for the rest.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
if not SECURE_HSTS_INCLUDE_SUBDOMAINS:
    SILENCED_SYSTEM_CHECKS.append("security.W005")
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Compressed, cache-busted static files served by WhiteNoise
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Shared cache: the login lockout counter must be seen by every Gunicorn worker.
# The database cache needs a one-off `python manage.py createcachetable`.
CACHES = {
    "default": {
        "BACKEND": env("CACHE_BACKEND", "django.core.cache.backends.db.DatabaseCache"),
        "LOCATION": env("CACHE_LOCATION", "django_cache"),
    }
}

EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")

# The dashboard APIs answer with plain JSON in production; DRF's browsable HTML
# API stays available in development for trying the endpoints.
REST_FRAMEWORK = {
    **REST_FRAMEWORK,  # noqa: F405 (from base)
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
}
