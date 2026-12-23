from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView

urlpatterns = [
    path("", TemplateView.as_view(template_name="common/home.html")),
    path("privacy/", TemplateView.as_view(template_name="common/privacy.html")),
    path("api/", include("developers.urls")),
    path("auth/", include("accounts.urls")),
]

# The admin site is for local use only, so there's no login page to attack online.
if settings.DEBUG:
    urlpatterns.append(path("admin/", admin.site.urls))
