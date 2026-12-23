from django.urls import path

from . import views

app_name = "properties"

urlpatterns = [
    # Public
    path("", views.public_property_list, name="list"),
    path("<int:pk>/", views.public_property_detail, name="detail"),

    # Owner CRUD
    path("add/", views.add_property, name="add"),
    path("<int:pk>/edit/", views.edit_property, name="edit"),
    path("<int:pk>/delete/", views.delete_property, name="delete"),
    path("<int:pk>/manage/", views.owner_property_detail, name="manage"),
]