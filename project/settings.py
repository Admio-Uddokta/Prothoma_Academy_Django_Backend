from datetime import timedelta
from pathlib import Path

import dj_database_url
from decouple import config

from .unfold_config import UNFOLD


BASE_DIR = Path(__file__).resolve().parent.parent


def _cast_debug(value):
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on", "debug", "development"}:
        return True
    if normalized in {"0", "false", "no", "off", "release", "production"}:
        return False
    return bool(value)


SECRET_KEY = config('SECRET_KEY', default='django-insecure-change-me')
DEBUG = config('DEBUG', default=True, cast=_cast_debug)
ALLOWED_HOSTS = ["api.prothomaacademy.com", "*"]


CORS_ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:3001",
    "https://prothoma-academy.vercel.app",
    "https://prothomaacademy.com",
    "https://teacher.prothomaacademy.com",
]
CORS_ALLOW_ALL_ORIGINS = DEBUG
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = [
    "http://127.0.0.1:8000",
    "https://api.prothomaacademy.com",
    
]


INSTALLED_APPS = [
    'unfold',
    'unfold.contrib.filters',
    'unfold.contrib.forms',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'apps.courses',
    'apps.lessons',
    'apps.mcqs',
    'apps.payments',
    'apps.notifications',
    'apps.support',
    'apps.content',
    'apps.reviews',
    'apps.teacher_dashboard',
    'apps.student_dashboard',
    'apps.authentication',
]


MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'project.cors.SimpleCorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]


ROOT_URLCONF = 'project.urls'


TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'django.template.context_processors.debug',
                'django.template.context_processors.i18n',
                'django.template.context_processors.media',
                'django.template.context_processors.static',
                'django.template.context_processors.tz',
            ],
        },
    },
]


WSGI_APPLICATION = 'project.wsgi.application'
ASGI_APPLICATION = 'project.asgi.application'


DATABASE_URL = config('DATABASE_URL', default=None)

if DATABASE_URL:
    DATABASES = {
        'default': dj_database_url.parse(DATABASE_URL, conn_max_age=600)
    }
else:
    # Read values from .env file repository to prevent Linux OS environment collisions (e.g. $USER='root')
    _db_user_env = config('DB_USER', default=None)
    _repo_data = getattr(getattr(getattr(config, 'config', None), 'repository', None), 'data', {})
    _env_user = _repo_data.get('DB_USER') or _repo_data.get('USER')
    _env_host = _repo_data.get('DB_HOST') or _repo_data.get('HOST')
    _env_name = _repo_data.get('DB_NAME') or _repo_data.get('NAME')
    _env_engine = _repo_data.get('DB_ENGINE') or _repo_data.get('ENGINE')
    _env_password = _repo_data.get('DB_PASSWORD') or _repo_data.get('PASSWORD')
    _env_port = _repo_data.get('DB_PORT') or _repo_data.get('PORT')

    DATABASES = {
        "default": {
            "ENGINE": config('DB_ENGINE', default=_env_engine or 'django.db.backends.postgresql'),
            "NAME": config('DB_NAME', default=_env_name or 'prothoma_db'),
            "USER": _db_user_env or _env_user or 'prothoma_user',
            "PASSWORD": config('DB_PASSWORD', default=_env_password or ''),
            "HOST": config('DB_HOST', default=_env_host or '127.0.0.1'),
            "PORT": config('DB_PORT', default=_env_port or '5432'),
        }
    }



# AUTH_PASSWORD_VALIDATORS = [
#     {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
#     {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
#     {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
#     {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
# ]
AUTH_PASSWORD_VALIDATORS = []


LANGUAGE_CODE = 'en-us'
TIME_ZONE = config('TIME_ZONE', default='UTC')
USE_I18N = True
USE_TZ = True


STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'


DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

AUTH_USER_MODEL = 'authentication.User'
AUTHENTICATION_BACKENDS = [
    'apps.authentication.backends.EmailOrPhoneBackend',
    'django.contrib.auth.backends.ModelBackend',
]


EMAIL_BACKEND = config('EMAIL_BACKEND', default='django.core.mail.backends.console.EmailBackend')
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default='no-reply@example.com')
SERVER_EMAIL = config('SERVER_EMAIL', default=None)  # For admin notifications
EMAIL_HOST = config('EMAIL_HOST', default=None)
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default=None)
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default=None)
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=_cast_debug)
EMAIL_USE_SSL = config('EMAIL_USE_SSL', default=False, cast=_cast_debug)
EMAIL_TIMEOUT = config('EMAIL_TIMEOUT', default=10, cast=int)


# Site settings
SITE_NAME = config('SITE_NAME', default='Prothoma Academy')
SITE_URL = config('SITE_URL', default='http://localhost:3000')


# Google Identity Services / OAuth OpenID Connect settings
GOOGLE_OAUTH_CLIENT_ID = config('GOOGLE_OAUTH_CLIENT_ID', default='')


# Firebase settings
FIREBASE_SERVICE_ACCOUNT_FILE = config(
    'FIREBASE_SERVICE_ACCOUNT_FILE',
    default=str(BASE_DIR / 'firebase-service-account.json'),
)
FIREBASE_PROJECT_ID = config('FIREBASE_PROJECT_ID', default='')
FIREBASE_WEB_API_KEY = config('FIREBASE_WEB_API_KEY', default='')
FIREBASE_AUTH_DOMAIN = config('FIREBASE_AUTH_DOMAIN', default='')
FIREBASE_APP_ID = config('FIREBASE_APP_ID', default='')


OTP_ATTEMPT_WINDOW = config('OTP_ATTEMPT_WINDOW', default=300, cast=int)
OTP_ATTEMPT_LIMIT = config('OTP_ATTEMPT_LIMIT', default=5, cast=int)
OTP_LOCKOUT_SECONDS = config('OTP_LOCKOUT_SECONDS', default=600, cast=int)
OTP_RESEND_WINDOW = config('OTP_RESEND_WINDOW', default=900, cast=int)
OTP_RESEND_LIMIT = config('OTP_RESEND_LIMIT', default=3, cast=int)


# SMS settings
BULKSMSBD_API_KEY = config('BULKSMSBD_API_KEY', default='')
BULKSMSBD_SENDER_ID = config('BULKSMSBD_SENDER_ID', default='8809617611470')


REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.AllowAny',
    ),
}


SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(days=15),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=30),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
}


UNFOLD = UNFOLD
