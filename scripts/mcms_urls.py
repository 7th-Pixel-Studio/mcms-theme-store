"""URLs for the store's scripts: MCMS's public pages only."""

from django.urls import include, path

urlpatterns = [path("", include("mcms.urls"))]
