from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import skipUnless

from django.contrib.auth.models import User
from django.db import close_old_connections, connection, connections
from django.test import TransactionTestCase
from django.utils import timezone

from events.models import CheckIn, Event, EventStaff, Registration
from events.services import BusinessError, cancel_registration, register, verify_ticket


@skipUnless(connection.vendor == 'postgresql', '需要真实 PostgreSQL；SQLite 不验证活动行锁或并发正确性。')
class PostgreSQLConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = User.objects.create_user('pg-owner')
        self.users = User.objects.bulk_create([User(username=f'pg-student-{i}') for i in range(50)])
        now = timezone.now()
        self.event = Event.objects.create(
            title='并发验证', owner=self.owner, location='模拟', capacity=20,
            registration_opens=now-timedelta(days=1), registration_closes=now+timedelta(days=1),
            checkin_opens=now+timedelta(days=2), checkin_closes=now+timedelta(days=3),
        )

    def run_parallel(self, function, items):
        def worker(item):
            close_old_connections()
            try:
                return function(item)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=20) as pool:
            return list(pool.map(worker, items))

    def test_fifty_accounts_twenty_seats_five_rounds(self):
        for round_number in range(5):
            if round_number:
                self.event.pk = None
                self.event.occupied = 0
                self.event.next_sequence = 1
                self.event.save()
            event_id = self.event.pk
            self.run_parallel(lambda user: register(event_id, user), self.users)
            self.event.refresh_from_db()
            self.assertEqual(self.event.occupied, 20)
            self.assertEqual(self.event.registrations.filter(status='confirmed').count(), 20)
            self.assertEqual(self.event.registrations.filter(status='waiting').count(), 30)

    def test_ten_duplicate_requests_only_consume_one_seat(self):
        self.run_parallel(lambda _: register(self.event.pk, self.users[0]), range(10))
        self.event.refresh_from_db()
        self.assertEqual(self.event.occupied, 1)
        self.assertEqual(self.event.next_sequence, 2)
        self.assertEqual(self.event.registrations.count(), 1)

    def test_cancel_and_new_registration_cannot_overtake_queue(self):
        Event.objects.filter(pk=self.event.pk).update(capacity=1)
        register(self.event.pk, self.users[0])
        register(self.event.pk, self.users[1])
        def action(kind):
            if kind == 'cancel':
                cancel_registration(self.event.pk, self.users[0])
            else:
                register(self.event.pk, self.users[2])
        self.run_parallel(action, ['cancel', 'register'])
        self.assertEqual(Registration.objects.get(event=self.event, user=self.users[1]).status, 'confirmed')
        self.assertEqual(Registration.objects.get(event=self.event, user=self.users[2]).status, 'waiting')
        self.event.refresh_from_db()
        self.assertEqual(self.event.occupied, 1)

    def test_twenty_checkins_only_one_success(self):
        reg = register(self.event.pk, self.users[0])
        now = timezone.now()
        Event.objects.filter(pk=self.event.pk).update(
            registration_opens=now-timedelta(days=2), registration_closes=now-timedelta(days=1),
            checkin_opens=now-timedelta(hours=1), checkin_closes=now+timedelta(hours=1),
        )
        EventStaff.objects.create(event=self.event, user=self.users[1])
        def action(_):
            try:
                verify_ticket(self.event.pk, reg.token, self.users[1], consume=True)
                return True
            except BusinessError:
                return False
        results = self.run_parallel(action, range(20))
        self.assertEqual(sum(results), 1)
        self.assertEqual(CheckIn.objects.count(), 1)
