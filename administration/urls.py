from django.urls import path

from . import views

app_name = "administration"

urlpatterns = [
    path("", views.dashboard_view, name="dashboard"),

    # Owner verification
    path(
        "verifications/",
        views.pending_verifications,
        name="pending_verifications",
    ),
    path(
        "verifications/<int:pk>/",
        views.verification_detail,
        name="verification_detail",
    ),
    path(
        "verifications/<int:pk>/approve/",
        views.approve_verification,
        name="approve_verification",
    ),
    path(
        "verifications/<int:pk>/reject/",
        views.reject_verification,
        name="reject_verification",
    ),

    # Property moderation
    path(
        "properties/",
        views.pending_properties,
        name="pending_properties",
    ),
    path(
        "properties/<int:pk>/",
        views.property_detail,
        name="property_detail",
    ),
    path(
        "properties/<int:pk>/approve/",
        views.approve_property,
        name="approve_property",
    ),
    path(
        "properties/<int:pk>/reject/",
        views.reject_property,
        name="reject_property",
    ),
]