from django.urls import path

from . import views

app_name = "subscriptions"

urlpatterns = [
    path("", views.plan_list, name="plan_list"),
    path("plans/<slug:slug>/", views.plan_detail, name="plan_detail"),
    path("checkout/<int:plan_id>/", views.checkout, name="checkout"),
    path("history/", views.history, name="history"),
]