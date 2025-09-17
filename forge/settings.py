from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")  # 加载 .env

# ---- 基础 ----
SECRET_KEY = 'django-insecure-^wbgqok=&*ufc-scc#9gc+hvouve5dv$uebb_9w9^3@(xirq1$'
DEBUG = True
ALLOWED_HOSTS = []

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # 可有可无
    # 'rest_framework',
    'forgeapp',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'forge.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'forge.wsgi.application'

# ---- 数据库 ----
'''# default：sat-forge 自己的数据库（本地开发随便用）
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        # SQLite 并发写入时适当加大 timeout
        'OPTIONS': {'timeout': 20},
    }
}

# battle：指向你的 battle 项目 SQLite（仅当 .env 设置时才启用）
BATTLE_DB_PATH = os.getenv("BATTLE_DB_PATH")
if BATTLE_DB_PATH:
    DATABASES['battle'] = {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BATTLE_DB_PATH,            # 绝对路径
        'OPTIONS': {'timeout': 20},
    }
'''
# 让 forge 直接连 battle 的 sqlite3
BATTLE_DB_PATH = os.getenv("BATTLE_DB_PATH", str(BASE_DIR / "db.sqlite3"))

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BATTLE_DB_PATH,
    }
}

# 媒体（如果你要在 forge 里生成图片并复用 battle 的 MEDIA_ROOT，建议也指到 battle 的 media 目录）
MEDIA_ROOT = os.getenv("MEDIA_ROOT", os.path.join(BASE_DIR, "media"))
MEDIA_URL = "/media/"
# 其它数据库类型（Postgres/MySQL）将来可以用环境变量改造：
# 例：POSTGRES_DSN=postgres://user:pass@host:5432/dbname
# 然后用 dj_database_url.parse 配置 DATABASES['battle']

# ---- 密码校验 ----
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',},
]

# ---- 国际化 ----
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# ---- 静态/媒体 ----
STATIC_URL = 'static/'

MEDIA_ROOT = os.getenv("MEDIA_ROOT") or str(BASE_DIR / "media")
MEDIA_URL = "/media/"

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
