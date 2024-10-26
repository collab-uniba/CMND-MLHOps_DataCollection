from django.urls import path
from tesi_django.patients import views

urlpatterns = [
    path('upload_csv/', views.upload_csv, name='upload_csv'),
]
