from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home_view, name="home"),
    path("listings/", views.my_listings, name="listings"),
    path("inquiries/", views.owner_inquiries, name="inquiries"),
    path("inquiries/<int:pk>/reply/", views.owner_inquiry_reply, name="inquiry_reply"),
    path("settings/", views.owner_settings, name="settings"),
    path("notifications/", views.owner_notifications, name="notifications"),

    # Legacy redirect: anything still pointing at /dashboard/subscription/
    path(
        "subscription/",
        RedirectView.as_view(pattern_name="subscriptions:plan_list", permanent=False),
        name="subscription",
    ),
]