from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("listings/", views.my_listings, name="listings"),
    path("inquiries/", views.owner_inquiries, name="inquiries"),
    path("inquiries/<int:pk>/reply/", views.owner_inquiry_reply, name="inquiry_reply"),
    path("settings/", views.owner_settings, name="settings"),
]