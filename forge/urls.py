"""
URL configuration for forge project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
# forge/urls.py
from django.contrib import admin
from django.urls import path
from forgeapp.views import health, generate_questions
from django.conf.urls.static import static
from django.conf import settings
urlpatterns = [
    path('admin/', admin.site.urls),          # ← Admin
    path('api/health', health),
    path('api/generate', generate_questions),
    #path('api/import-questions/', import_questions),  # ← 新增批量入库
]
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)


