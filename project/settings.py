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
ALLOWED_HOSTS = [
    "api.prothomaacademy.com",
    "teacher.prothomaacademy.com",
    "prothomaacademy.com",]


CORS_ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:3001",
    "http://localhost:5073",
    "http://localhost:5074",
    "https://prothoma-academy.vercel.app",
    "https://prothoma-academy-dashboard.vercel.app",
    "https://prothomaacademy.com",
    "https://teacher.prothomaacademy.com",
]
CORS_ALLOW_ALL_ORIGINS = DEBUG
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = [
    "http://127.0.0.1:8000",
    "https://api.prothomaacademy.com",
    # "https://temporary.api.prothomaacademy.com",
    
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
    'apps.reviews',
    'apps.teacher_dashboard',
    'apps.student_dashboard',
    'apps.authentication',
    'apps.access_management',
    'apps.monitor',
    'apps.operations',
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


# DATABASES = {
#     'default': dj_database_url.config(
#         default=f'sqlite:///{BASE_DIR / "db.sqlite3"}',
#         conn_max_age=600,
#     )
# }

DATABASES = {
    "default": {
        "ENGINE": config('DB_ENGINE'),
        "NAME": config('DB_NAME'),
        "USER": config('DB_USER'),
        "PASSWORD": config('DB_PASSWORD'),
        "HOST": config('DB_HOST'),
        "PORT": config('DB_PORT'),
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




# OTP Security Settings - Enhanced Rate Limiting
OTP_ATTEMPT_WINDOW = config('OTP_ATTEMPT_WINDOW', default=300, cast=int)      # 5 minutes
OTP_ATTEMPT_LIMIT = config('OTP_ATTEMPT_LIMIT', default=3, cast=int)          # Reduced from 5 to 3 attempts
OTP_LOCKOUT_SECONDS = config('OTP_LOCKOUT_SECONDS', default=3600, cast=int)   # Increased from 10 min to 1 hour
OTP_RESEND_WINDOW = config('OTP_RESEND_WINDOW', default=900, cast=int)        # 15 minutes
OTP_RESEND_LIMIT = config('OTP_RESEND_LIMIT', default=3, cast=int)            # 3 resends per window
OTP_MAX_DAILY_ATTEMPTS = config('OTP_MAX_DAILY_ATTEMPTS', default=10, cast=int)  # New: Daily limit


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
    'ACCESS_TOKEN_LIFETIME': timedelta(days=100),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=300),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
}


# ─── Logging (Production only) ────────────────────────────────────────────────
if not DEBUG:
    LOGS_DIR = BASE_DIR / 'logs'
    LOGS_DIR.mkdir(exist_ok=True)

    LOGGING = {
        'version': 1,
        'disable_existing_loggers': False,

        'formatters': {
            'standard': {
                'format': '[{asctime}] {levelname} {name}: {message}',
                'style': '{',
                'datefmt': '%Y-%m-%d %H:%M:%S',
            },
        },

        'handlers': {
            'console': {
                'class': 'logging.StreamHandler',
                'formatter': 'standard',
            },
            'general': {
                'class': 'logging.handlers.RotatingFileHandler',
                'filename': LOGS_DIR / 'general.log',
                'maxBytes': 1024 * 1024 * 5,  # 5 MB
                'backupCount': 5,
                'formatter': 'standard',
            },
            'security': {
                'class': 'logging.handlers.RotatingFileHandler',
                'filename': LOGS_DIR / 'security.log',
                'maxBytes': 1024 * 1024 * 5,  # 5 MB
                'backupCount': 10,
                'formatter': 'standard',
            },
            'errors': {
                'class': 'logging.handlers.RotatingFileHandler',
                'filename': LOGS_DIR / 'errors.log',
                'level': 'ERROR',
                'maxBytes': 1024 * 1024 * 5,  # 5 MB
                'backupCount': 10,
                'formatter': 'standard',
            },
        },

        'loggers': {
            'apps': {
                'handlers': ['console', 'general', 'errors'],
                'level': 'INFO',
                'propagate': False,
            },
            'django.security': {
                'handlers': ['console', 'security', 'errors'],
                'level': 'WARNING',
                'propagate': False,
            },
            'django': {
                'handlers': ['console', 'errors'],
                'level': 'WARNING',
                'propagate': False,
            },
        },
    }
