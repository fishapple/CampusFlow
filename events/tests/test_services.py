from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from events.models import AuditLog, CheckIn, Event, EventStaff, Registration
from events.services import BusinessError, cancel_event, cancel_registration, register, verify_ticket


class BusinessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('owner')
        cls.staff = User.objects.create_user('staff')
        cls.a = User.objects.create_user('a')
        cls.b = User.objects.create_user('b')
        cls.c = User.objects.create_user('c')

    def setUp(self):
        self.now = timezone.now()
        self.event = Event.objects.create(
            title='测试活动', owner=self.owner, capacity=1, location='图书馆',
            registration_opens=self.now-timedelta(hours=1),
            registration_closes=self.now+timedelta(hours=1),
            checkin_opens=self.now+timedelta(hours=2),
            checkin_closes=self.now+timedelta(hours=3),
        )
        EventStaff.objects.create(event=self.event, user=self.staff)

    def test_capacity_and_fifo_promotion(self):
        first = register(self.event.pk, self.a)
        second = register(self.event.pk, self.b)
        third = register(self.event.pk, self.c)
        self.assertEqual([first.status, second.status, third.status], ['confirmed', 'waiting', 'waiting'])
        self.assertEqual([first.sequence, second.sequence, third.sequence], [1, 2, 3])
        cancel_registration(self.event.pk, self.a)
        second.refresh_from_db()
        third.refresh_from_db()
        self.event.refresh_from_db()
        self.assertEqual(second.status, 'confirmed')
        self.assertIsNotNone(second.token)
        self.assertEqual(third.status, 'waiting')
        self.assertEqual(self.event.occupied, 1)

    def test_duplicate_does_not_consume_capacity_or_sequence(self):
        first = register(self.event.pk, self.a)
        again = register(self.event.pk, self.a)
        self.assertEqual(again.pk, first.pk)
        self.event.refresh_from_db()
        self.assertEqual((self.event.occupied, self.event.next_sequence), (1, 2))
        self.assertEqual(AuditLog.objects.filter(action='register').count(), 1)

    def test_cancel_waiting_does_not_release_a_seat(self):
        register(self.event.pk, self.a)
        register(self.event.pk, self.b)
        cancel_registration(self.event.pk, self.b)
        self.event.refresh_from_db()
        self.assertEqual(self.event.occupied, 1)

    def test_reregister_rotates_token_and_moves_to_queue_end(self):
        first = register(self.event.pk, self.a)
        old_token = first.token
        register(self.event.pk, self.b)
        cancel_registration(self.event.pk, self.a)
        again = register(self.event.pk, self.a)
        self.assertEqual(again.pk, first.pk)
        self.assertEqual((again.status, again.sequence), ('waiting', 3))
        self.assertNotEqual(again.token, old_token)
        with self.assertRaises(BusinessError):
            verify_ticket(self.event.pk, old_token, self.staff)

    def test_registration_at_deadline_is_rejected(self):
        with patch('events.services.timezone.now', return_value=self.event.registration_closes):
            with self.assertRaises(BusinessError):
                register(self.event.pk, self.a)
        self.assertEqual(Registration.objects.count(), 0)

    def test_before_open_is_rejected(self):
        with patch('events.services.timezone.now', return_value=self.event.registration_opens-timedelta(seconds=1)):
            with self.assertRaises(BusinessError):
                register(self.event.pk, self.a)

    def test_cancel_at_deadline_is_rejected(self):
        register(self.event.pk, self.a)
        with patch('events.services.timezone.now', return_value=self.event.registration_closes):
            with self.assertRaises(BusinessError):
                cancel_registration(self.event.pk, self.a)
        self.assertEqual(Registration.objects.get().status, 'confirmed')

    def test_unregistered_cancel_is_rejected(self):
        with self.assertRaises(BusinessError):
            cancel_registration(self.event.pk, self.a)

    def test_cancel_event_blocks_registration_and_preserves_history(self):
        register(self.event.pk, self.a)
        cancel_event(self.event.pk, self.owner)
        with self.assertRaises(BusinessError):
            register(self.event.pk, self.b)
        self.assertEqual(Registration.objects.count(), 1)
        self.assertTrue(AuditLog.objects.filter(action='cancel_event').exists())

    def test_unauthorized_cannot_cancel_event(self):
        with self.assertRaises(BusinessError):
            cancel_event(self.event.pk, self.a)
        self.event.refresh_from_db()
        self.assertEqual(self.event.status, 'published')

    def test_event_rejects_invalid_times(self):
        self.event.registration_closes = self.event.checkin_closes + timedelta(hours=1)
        with self.assertRaises(ValidationError):
            self.event.full_clean()

    def test_database_capacity_constraint(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Event.objects.filter(pk=self.event.pk).update(occupied=2)

    def test_unique_current_registration(self):
        register(self.event.pk, self.a)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Registration.objects.create(event=self.event, user=self.a, sequence=2)

    def test_audit_failure_rolls_back_cancel_and_promotion(self):
        register(self.event.pk, self.a)
        register(self.event.pk, self.b)
        with patch('events.services.record', side_effect=RuntimeError('simulated storage failure')):
            with self.assertRaises(RuntimeError):
                cancel_registration(self.event.pk, self.a)
        self.assertEqual(Registration.objects.get(user=self.a).status, 'confirmed')
        self.assertEqual(Registration.objects.get(user=self.b).status, 'waiting')
        self.event.refresh_from_db()
        self.assertEqual(self.event.occupied, 1)

    def at_checkin(self):
        return patch('events.services.timezone.now', return_value=self.event.checkin_opens)

    def test_preview_has_no_writes_then_only_one_checkin(self):
        reg = register(self.event.pk, self.a)
        before = AuditLog.objects.count()
        with self.at_checkin():
            verify_ticket(self.event.pk, reg.token, self.staff)
            self.assertEqual(CheckIn.objects.count(), 0)
            self.assertEqual(AuditLog.objects.count(), before)
            verify_ticket(self.event.pk, reg.token, self.staff, consume=True)
            with self.assertRaises(BusinessError):
                verify_ticket(self.event.pk, reg.token, self.staff, consume=True)
        reg.refresh_from_db()
        self.event.refresh_from_db()
        self.assertEqual(reg.status, 'checked_in')
        self.assertEqual(CheckIn.objects.count(), 1)
        self.assertEqual(self.event.occupied, 1)

    def test_unauthorized_staff_cannot_preview_or_consume(self):
        reg = register(self.event.pk, self.a)
        with self.at_checkin():
            for consume in [False, True]:
                with self.assertRaises(BusinessError):
                    verify_ticket(self.event.pk, reg.token, self.b, consume=consume)
        self.assertEqual(CheckIn.objects.count(), 0)

    def test_checkin_time_and_event_scope(self):
        reg = register(self.event.pk, self.a)
        with self.assertRaises(BusinessError):
            verify_ticket(self.event.pk, reg.token, self.staff, consume=True)
        with patch('events.services.timezone.now', return_value=self.event.checkin_closes):
            with self.assertRaises(BusinessError):
                verify_ticket(self.event.pk, reg.token, self.staff, consume=True)
        with self.at_checkin():
            with self.assertRaises(BusinessError):
                verify_ticket(self.event.pk, 'fake-ticket', self.staff, consume=True)

    def test_cancelled_event_rejects_valid_ticket(self):
        reg = register(self.event.pk, self.a)
        cancel_event(self.event.pk, self.owner)
        with self.at_checkin(), self.assertRaises(BusinessError):
            verify_ticket(self.event.pk, reg.token, self.staff, consume=True)

    def test_checked_in_cannot_cancel(self):
        reg = register(self.event.pk, self.a)
        with self.at_checkin():
            verify_ticket(self.event.pk, reg.token, self.staff, consume=True)
        with self.assertRaises(BusinessError):
            cancel_registration(self.event.pk, self.a)

    def test_checkin_failure_rolls_back_status(self):
        reg = register(self.event.pk, self.a)
        with self.at_checkin(), patch('events.services.record', side_effect=RuntimeError('disk error')):
            with self.assertRaises(RuntimeError):
                verify_ticket(self.event.pk, reg.token, self.staff, consume=True)
        reg.refresh_from_db()
        self.assertEqual(reg.status, 'confirmed')
        self.assertEqual(CheckIn.objects.count(), 0)

    def test_historical_audit_sequence_survives_reregistration(self):
        register(self.event.pk, self.a)
        cancel_registration(self.event.pk, self.a)
        register(self.event.pk, self.a)
        logs = list(AuditLog.objects.filter(actor=self.a).order_by('pk'))
        self.assertEqual([log.registration_sequence for log in logs], [1, 1, 2])
