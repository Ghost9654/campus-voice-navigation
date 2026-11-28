from django.urls import path

from . import views

urlpatterns = [
    path("places/", views.places),
    path("route/", views.route),
    path("checkpoint/", views.checkpoint),
    path("speech/", views.speech),
]
