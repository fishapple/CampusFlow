from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase

from events.models import Event, Registration


class DemoTests(TestCase):
    def test_seed_is_repeatable_and_preserves_data(self):
        call_command('seed_demo', stdout=StringIO())
        before = (Event.objects.count(), Registration.objects.count(), User.objects.count())
        call_command('seed_demo', stdout=StringIO())
        self.assertEqual(before, (Event.objects.count(), Registration.objects.count(), User.objects.count()))
        self.assertEqual(Event.objects.count(), 6)
        self.assertTrue(User.objects.get(username='organizer').check_password('CampusDemo2026!'))
        self.assertEqual(Registration.objects.get(event__title='AI 创意与开发工作坊', user__username='student02').status, 'waiting')
