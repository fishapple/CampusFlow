import csv
import io
from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.test import Client, TestCase
from django.utils import timezone

from events.models import AuditLog, CheckIn, Event, EventStaff, Registration
from events.services import cancel_event, register


class PageTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('organizer', password='Demo2026!')
        self.owner.groups.add(Group.objects.get_or_create(name='organizer')[0])
        self.student = User.objects.create_user('student', password='Demo2026!')
        self.other = User.objects.create_user('other')
        self.staff = User.objects.create_user('checker')
        now = timezone.now()
        self.event = Event.objects.create(
            title='开发工作坊', owner=self.owner, location='实验室', capacity=2,
            registration_opens=now-timedelta(days=1), registration_closes=now+timedelta(days=1),
            checkin_opens=now+timedelta(days=2), checkin_closes=now+timedelta(days=3),
        )
        EventStaff.objects.create(event=self.event, user=self.staff)
        self.client.force_login(self.student)

    def test_anonymous_redirect_to_login(self):
        response = Client().get('/')
        self.assertEqual(response.status_code, 302)
        self.assertIn('/login/', response.url)

    def test_pages_render(self):
        for url in ['/', '/my/', f'/events/{self.event.pk}/']:
            self.assertEqual(self.client.get(url).status_code, 200)

    def test_search_filters_events(self):
        self.assertContains(self.client.get('/?q=开发'), '开发工作坊')
        self.assertNotContains(self.client.get('/?q=不存在'), '开发工作坊')

    def test_registration_post_updates_my_page(self):
        response = self.client.post(f'/events/{self.event.pk}/register/')
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get('/my/'), '已确认')
        self.client.post(f'/events/{self.event.pk}/cancel/')
        self.assertEqual(Registration.objects.get().status, 'cancelled')

    def test_mutations_reject_get(self):
        for action in ['register', 'cancel', 'cancel-event']:
            self.assertEqual(self.client.get(f'/events/{self.event.pk}/{action}/').status_code, 405)

    def test_csrf_rejects_forged_post(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.student)
        self.assertEqual(client.post(f'/events/{self.event.pk}/register/').status_code, 403)
        self.assertEqual(Registration.objects.count(), 0)

    def test_student_cannot_manage_create_or_export(self):
        for url in ['/manage/', '/events/new/', f'/events/{self.event.pk}/export/']:
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_other_organizer_cannot_export(self):
        self.other.groups.add(Group.objects.get(name='organizer'))
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f'/events/{self.event.pk}/export/').status_code, 403)
        self.assertEqual(self.client.post(f'/events/{self.event.pk}/cancel-event/').status_code, 403)

    def test_student_cannot_view_another_ticket(self):
        reg = register(self.event.pk, self.other)
        self.assertEqual(self.client.get(f'/tickets/{reg.pk}/').status_code, 404)
        self.assertEqual(self.client.get(f'/tickets/{reg.pk}/qr/').status_code, 404)
        self.assertNotContains(self.client.get(f'/events/{self.event.pk}/'), str(reg.token))

    def test_own_ticket_renders_local_svg(self):
        reg = register(self.event.pk, self.student)
        self.assertContains(self.client.get(f'/tickets/{reg.pk}/'), str(reg.token))
        response = self.client.get(f'/tickets/{reg.pk}/qr/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/svg+xml')
        self.assertIn(b'<svg', response.content)
        self.assertIn('no-store', response['Cache-Control'])

    def test_waiting_or_cancelled_has_no_ticket(self):
        reg = register(self.event.pk, self.student)
        self.client.post(f'/events/{self.event.pk}/cancel/')
        self.assertEqual(self.client.get(f'/tickets/{reg.pk}/').status_code, 404)

    def test_publish_with_staff_and_audit(self):
        self.staff.groups.add(Group.objects.get_or_create(name='verifier')[0])
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get('/events/new/').status_code, 200)
        response = self.client.post('/events/new/', {
            'title': '新活动', 'description': '初步开发', 'category': '学术交流', 'location': '教室', 'capacity': 20,
            'registration_opens': '2027-01-01T09:00', 'registration_closes': '2027-01-02T09:00',
            'checkin_opens': '2027-01-02T10:00', 'checkin_closes': '2027-01-02T12:00', 'staff': [self.staff.pk],
        })
        self.assertEqual(response.status_code, 302)
        event = Event.objects.get(title='新活动')
        self.assertEqual(event.owner, self.owner)
        self.assertTrue(event.staff_assignments.filter(user=self.staff).exists())
        self.assertTrue(AuditLog.objects.filter(event=event, action='publish').exists())

    def test_invalid_publish_does_not_save(self):
        self.client.force_login(self.owner)
        response = self.client.post('/events/new/', {
            'title': '非法活动', 'category': '学术交流', 'location': '教室', 'capacity': 0,
            'registration_opens': '2027-01-03T09:00', 'registration_closes': '2027-01-02T09:00',
            'checkin_opens': '2027-01-02T10:00', 'checkin_closes': '2027-01-02T12:00',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Event.objects.filter(title='非法活动').exists())

    def test_export_counts_and_formula_escape(self):
        self.student.first_name = '=1+1'
        self.student.save()
        register(self.event.pk, self.student)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get('/manage/'), '开发工作坊')
        self.assertContains(self.client.get(f'/events/{self.event.pk}/'), '已确认')
        response = self.client.get(f'/events/{self.event.pk}/export/')
        self.assertEqual(response.status_code, 200)
        rows = list(csv.reader(io.StringIO(response.content.decode('utf-8-sig'))))
        self.assertEqual(len(rows), 2)
        self.assertIn("'=1+1", rows[1])
        self.assertIn('已确认', rows[1])
        self.assertNotIn(str(Registration.objects.get().token), response.content.decode())

    def test_checkin_page_requires_event_assignment(self):
        self.assertEqual(self.client.get(f'/events/{self.event.pk}/checkin/').status_code, 403)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(f'/events/{self.event.pk}/checkin/').status_code, 200)

    def test_get_preview_does_not_consume_then_post_checks_in(self):
        reg = register(self.event.pk, self.student)
        now = timezone.now()
        Event.objects.filter(pk=self.event.pk).update(
            registration_opens=now-timedelta(days=2), registration_closes=now-timedelta(days=1),
            checkin_opens=now-timedelta(hours=1), checkin_closes=now+timedelta(hours=1),
        )
        self.client.force_login(self.staff)
        url = f'/events/{self.event.pk}/checkin/'
        response = self.client.get(url, {'token': str(reg.token)})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '确认入场')
        self.assertEqual(CheckIn.objects.count(), 0)
        self.client.post(url, {'token': str(reg.token)})
        self.assertEqual(CheckIn.objects.count(), 1)
        self.client.post(url, {'token': str(reg.token)})
        self.assertEqual(CheckIn.objects.count(), 1)

    def test_rejected_checkin_is_audited_without_token(self):
        self.client.force_login(self.staff)
        self.client.post(f'/events/{self.event.pk}/checkin/', {'token': 'secret-invalid-token'})
        log = AuditLog.objects.get(action='checkin_rejected')
        self.assertNotIn('secret-invalid-token', str(log.__dict__))

    def test_cancelled_events_do_not_count_as_active_participation_or_waiting(self):
        Event.objects.filter(pk=self.event.pk).update(capacity=1)
        register(self.event.pk, self.student)
        register(self.event.pk, self.other)
        cancel_event(self.event.pk, self.owner)
        self.assertEqual(self.client.get('/').context['my_count'], 0)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get('/').context['waiting_count'], 0)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get('/manage/').context['totals']['waiting'], 0)
