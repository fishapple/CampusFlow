import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Event(models.Model):
    title = models.CharField('活动名称', max_length=120)
    description = models.TextField('活动介绍', blank=True)
    category = models.CharField('类别', max_length=20, default='校园生活')
    location = models.CharField('活动地点', max_length=120)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    capacity = models.PositiveIntegerField('人数上限')
    occupied = models.PositiveIntegerField(default=0)
    next_sequence = models.PositiveIntegerField(default=1)
    registration_opens = models.DateTimeField('报名开始')
    registration_closes = models.DateTimeField('报名截止')
    checkin_opens = models.DateTimeField('核验开始')
    checkin_closes = models.DateTimeField('核验结束')
    status = models.CharField(max_length=12, choices=[('published', '已发布'), ('cancelled', '已取消')], default='published')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['checkin_opens', 'pk']
        constraints = [
            models.CheckConstraint(condition=Q(capacity__gte=1), name='positive_capacity'),
            models.CheckConstraint(condition=Q(occupied__lte=F('capacity')), name='within_capacity'),
            models.CheckConstraint(condition=Q(registration_opens__lt=F('registration_closes')), name='registration_time_order'),
            models.CheckConstraint(condition=Q(registration_closes__lte=F('checkin_opens')), name='registration_before_checkin'),
            models.CheckConstraint(condition=Q(checkin_opens__lt=F('checkin_closes')), name='checkin_time_order'),
        ]

    def clean(self):
        if all([self.registration_opens, self.registration_closes, self.checkin_opens, self.checkin_closes]):
            if not self.registration_opens < self.registration_closes <= self.checkin_opens < self.checkin_closes:
                raise ValidationError('时间须满足：报名开始 < 报名截止 ≤ 核验开始 < 核验结束。')

    @property
    def phase(self):
        now = timezone.now()
        if self.status == 'cancelled':
            return '已取消'
        if now < self.registration_opens:
            return '即将开放'
        if now < self.registration_closes:
            return '报名中' if self.occupied < self.capacity else '候补中'
        if now < self.checkin_opens:
            return '报名已截止'
        if now < self.checkin_closes:
            return '核验中'
        return '已结束'

    @property
    def registration_available(self):
        return self.status == 'published' and self.registration_opens <= timezone.now() < self.registration_closes

    @property
    def percent(self):
        return round(self.occupied * 100 / self.capacity)

    def __str__(self):
        return self.title


class EventStaff(models.Model):
    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='staff_assignments')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['event', 'user'], name='unique_event_staff')]


class Registration(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = 'confirmed', '已确认'
        WAITING = 'waiting', '候补中'
        CANCELLED = 'cancelled', '已取消'
        CHECKED_IN = 'checked_in', '已核验'

    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name='registrations')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.WAITING)
    sequence = models.PositiveIntegerField()
    token = models.UUIDField(default=uuid.uuid4, null=True, unique=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sequence']
        constraints = [
            models.UniqueConstraint(fields=['event', 'user'], name='unique_event_student'),
            models.UniqueConstraint(fields=['event', 'sequence'], name='unique_event_sequence'),
        ]

    @property
    def queue_position(self):
        if self.status != self.Status.WAITING:
            return None
        return Registration.objects.filter(event=self.event, status=self.Status.WAITING, sequence__lte=self.sequence).count()

    @property
    def ticket_available(self):
        return self.event.status == 'published' and self.status in [self.Status.CONFIRMED, self.Status.CHECKED_IN]


class CheckIn(models.Model):
    registration = models.OneToOneField(Registration, on_delete=models.PROTECT)
    operator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class AuditLog(models.Model):
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name='logs')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=30)
    registration = models.ForeignKey(Registration, null=True, on_delete=models.PROTECT)
    registration_sequence = models.PositiveIntegerField(null=True)
    before = models.CharField(max_length=20, blank=True)
    after = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
