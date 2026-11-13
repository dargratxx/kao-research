from django.urls import path

from . import views

urlpatterns = [
    path("submit/", views.submit, name="submit"),
    path("cabinet/", views.cabinet, name="cabinet"),
    path("submissions/<int:pk>/edit/", views.submit, name="submission_edit"),
    path("submissions/<int:pk>/", views.submission_detail, name="submission_detail"),
    path("editor/", views.editor_queue, name="editor_queue"),
    path("editor/<int:pk>/", views.editor_review, name="editor_review"),
]
