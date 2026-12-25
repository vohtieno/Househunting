from django.urls import path
from django.views.generic import RedirectView

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home_view, name="home"),

    # 3-step owner verification wizard
    path("verify/", views.verify_start, name="verify_start"),
    path("verify/property/", views.verify_property, name="verify_property"),
    path("verify/documents/", views.verify_documents, name="verify_documents"),

    path("listings/", views.my_listings, name="listings"),
    path("inquiries/", views.owner_inquiries, name="inquiries"),
    path("inquiries/<int:pk>/reply/", views.owner_inquiry_reply, name="inquiry_reply"),
    path("settings/", views.owner_settings, name="settings"),
    path("notifications/", views.owner_notifications, name="notifications"),

    path(
        "subscription/",
        RedirectView.as_view(pattern_name="subscriptions:plan_list", permanent=False),
        name="subscription",
    ),
]