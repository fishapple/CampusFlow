import uuid

from django.db import transaction
from django.utils import timezone

from .models import AuditLog, CheckIn, Event, EventStaff, Registration


class BusinessError(Exception):
    pass


def is_organizer(user):
    return user.is_authenticated and user.groups.filter(name='organizer').exists()


def can_verify(event, user):
    return user.is_authenticated and (
        event.owner_id == user.pk or EventStaff.objects.filter(event=event, user=user).exists()
    )


def record(event, actor, action, registration=None, before='', after=''):
    AuditLog.objects.create(
        event=event, actor=actor, action=action, registration=registration,
        registration_sequence=registration.sequence if registration else None,
        before=before, after=after,
    )


def locked_event(event_id):
    # 所有写入口以活动为首把锁；SQLite 不实现此行锁，仅供顺序演示。
    try:
        return Event.objects.select_for_update().get(pk=event_id)
    except Event.DoesNotExist:
        raise BusinessError('活动不存在。')


def require_published(event):
    if event.status != 'published':
        raise BusinessError('活动已取消，无法继续操作。')


def require_registration_window(event):
    require_published(event)
    if not event.registration_opens <= timezone.now() < event.registration_closes:
        raise BusinessError('不在报名时间内；截止后停止报名、取消和递补。')


@transaction.atomic
def register(event_id, user):
    if not user.is_authenticated:
        raise BusinessError('请先登录。')
    event = locked_event(event_id)
    require_registration_window(event)
    reg = Registration.objects.filter(event=event, user=user).first()
    if reg and reg.status != Registration.Status.CANCELLED:
        return reg
    before = reg.status if reg else ''
    if reg is None:
        reg = Registration(event=event, user=user)
    waiting = event.registrations.filter(status=Registration.Status.WAITING).exists()
    reg.status = Registration.Status.CONFIRMED if event.occupied < event.capacity and not waiting else Registration.Status.WAITING
    reg.sequence = event.next_sequence
    reg.token = uuid.uuid4() if reg.status == Registration.Status.CONFIRMED else None
    reg.save()
    event.next_sequence += 1
    if reg.status == Registration.Status.CONFIRMED:
        event.occupied += 1
    event.save(update_fields=['next_sequence', 'occupied'])
    record(event, user, 'register', reg, before, reg.status)
    return reg


@transaction.atomic
def cancel_registration(event_id, user):
    event = locked_event(event_id)
    require_registration_window(event)
    reg = Registration.objects.filter(event=event, user=user).first()
    if not reg or reg.status not in [Registration.Status.CONFIRMED, Registration.Status.WAITING]:
        raise BusinessError('没有可取消的报名，已核验记录不可取消。')
    before = reg.status
    reg.status = Registration.Status.CANCELLED
    reg.token = None
    reg.save(update_fields=['status', 'token', 'updated_at'])
    if before == Registration.Status.CONFIRMED:
        next_reg = event.registrations.filter(status=Registration.Status.WAITING).order_by('sequence').first()
        if next_reg:
            next_reg.status = Registration.Status.CONFIRMED
            next_reg.token = uuid.uuid4()
            next_reg.save(update_fields=['status', 'token', 'updated_at'])
            record(event, user, 'promote', next_reg, Registration.Status.WAITING, Registration.Status.CONFIRMED)
        else:
            event.occupied -= 1
            event.save(update_fields=['occupied'])
    record(event, user, 'cancel_registration', reg, before, reg.status)
    return reg


@transaction.atomic
def cancel_event(event_id, actor):
    event = locked_event(event_id)
    if event.owner_id != actor.pk:
        raise BusinessError('只能管理自己发布的活动。')
    require_published(event)
    event.status = 'cancelled'
    event.save(update_fields=['status'])
    record(event, actor, 'cancel_event', before='published', after='cancelled')
    return event


@transaction.atomic
def verify_ticket(event_id, token, actor, consume=False):
    event = locked_event(event_id)
    if not can_verify(event, actor):
        raise BusinessError('你没有此活动的核验权限。')
    require_published(event)
    if not event.checkin_opens <= timezone.now() < event.checkin_closes:
        raise BusinessError('不在核验时间内。')
    try:
        ticket_uuid = uuid.UUID(str(token))
    except (ValueError, AttributeError, TypeError):
        raise BusinessError('凭证格式无效。')
    reg = Registration.objects.select_related('user', 'event').filter(event=event, token=ticket_uuid).first()
    if reg is None:
        raise BusinessError('凭证不存在、已失效或不属于本活动。')
    if reg.status == Registration.Status.CHECKED_IN:
        raise BusinessError('此凭证已核验，请勿重复入场。')
    if reg.status != Registration.Status.CONFIRMED:
        raise BusinessError('此报名没有有效入场资格。')
    if consume:
        CheckIn.objects.create(registration=reg, operator=actor)
        reg.status = Registration.Status.CHECKED_IN
        reg.save(update_fields=['status', 'updated_at'])
        record(event, actor, 'checkin', reg, Registration.Status.CONFIRMED, reg.status)
    return reg
