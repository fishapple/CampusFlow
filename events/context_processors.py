from django.db import connection

from .services import is_organizer


def workspace(request):
    return {
        'organizer': is_organizer(request.user),
        'db_label': 'PostgreSQL' if connection.vendor == 'postgresql' else 'SQLite · 功能演示',
    }
