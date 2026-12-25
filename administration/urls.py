from django.urls import path

from . import views

app_name = "administration"

urlpatterns = [
    # Overview
    path("", views.dashboard_view, name="dashboard"),

    # Analytics / Notifications
    path("analytics/", views.analytics_view, name="analytics"),
    path("notifications/", views.notifications_view, name="notifications"),

    # Profile / Settings
    path("profile/", views.profile_view, name="profile"),
    path("settings/", views.settings_view, name="settings"),

    # Owner verifications
    path("verifications/", views.pending_verifications, name="pending_verifications"),
    path("verifications/all/", views.all_verifications, name="all_verifications"),
    path("verifications/<int:pk>/", views.verification_detail, name="verification_detail"),
    path("verifications/<int:pk>/approve/", views.approve_verification, name="approve_verification"),
    path("verifications/<int:pk>/reject/", views.reject_verification, name="reject_verification"),
    # NEW: per-property document approve/reject
    path(
        "verifications/property-docs/<int:pk>/review/",
        views.verify_property_doc,
        name="verify_property_doc",
    ),

    # Properties
    path("properties/", views.pending_properties, name="pending_properties"),
    path("properties/all/", views.all_properties, name="all_properties"),
    path("properties/<int:pk>/", views.property_detail, name="property_detail"),
    path("properties/<int:pk>/approve/", views.approve_property, name="approve_property"),
    path("properties/<int:pk>/reject/", views.reject_property, name="reject_property"),
    path("properties/<int:pk>/featured/", views.toggle_featured, name="toggle_featured"),
    path("properties/<int:pk>/delete/", views.delete_property, name="delete_property"),

    # People — users
    path("users/", views.users_list, name="users_list"),
    path("users/<int:pk>/", views.user_detail, name="user_detail"),
    path("users/<int:pk>/toggle-active/", views.toggle_user_active, name="toggle_user_active"),
    path("users/<int:pk>/toggle-verified/", views.toggle_document_verified, name="toggle_document_verified"),

    # People — inquiries
    path("inquiries/", views.inquiries_list, name="inquiries_list"),
    path("inquiries/<int:pk>/", views.inquiry_detail, name="inquiry_detail"),
    path("inquiries/<int:pk>/status/", views.set_inquiry_status, name="set_inquiry_status"),

    # Finance — payments
    path("payments/", views.payments_list, name="payments_list"),
    path("payments/<int:pk>/", views.payment_detail, name="payment_detail"),

    # Finance — subscription plans
    path("plans/", views.plans_list, name="plans_list"),
    path("plans/new/", views.plan_create, name="plan_create"),
    path("plans/<int:pk>/edit/", views.plan_edit, name="plan_edit"),
    path("plans/<int:pk>/delete/", views.plan_delete, name="plan_delete"),

    # Communications — announcements
    path("announcements/", views.announcements_list, name="announcements_list"),
    path("announcements/new/", views.announcement_create, name="announcement_create"),
    path("announcements/<int:pk>/toggle/", views.announcement_toggle, name="announcement_toggle"),
    path("announcements/<int:pk>/delete/", views.announcement_delete, name="announcement_delete"),
]