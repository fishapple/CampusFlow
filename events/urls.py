from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path('login/', auth_views.LoginView.as_view(template_name='registration/login.html'), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('', views.home, name='home'),
    path('my/', views.my_registrations, name='my'),
    path('manage/', views.manage, name='manage'),
    path('checkin/', views.checkin_events, name='checkin_events'),
    path('events/new/', views.create_event, name='create_event'),
    path('events/<int:event_id>/', views.detail, name='detail'),
    path('events/<int:event_id>/register/', views.register_view, name='register'),
    path('events/<int:event_id>/cancel/', views.cancel_view, name='cancel_registration'),
    path('events/<int:event_id>/cancel-event/', views.cancel_event_view, name='cancel_event'),
    path('events/<int:event_id>/checkin/', views.checkin, name='checkin'),
    path('events/<int:event_id>/export/', views.export, name='export'),
    path('tickets/<int:registration_id>/', views.ticket, name='ticket'),
    path('tickets/<int:registration_id>/qr/', views.ticket_qr, name='ticket_qr'),
]
