import csv
import io
from urllib.parse import urlencode

import qrcode
import qrcode.image.svg
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .forms import EventForm, TicketForm
from .models import Event, EventStaff, Registration
from .services import BusinessError, can_verify, cancel_event, cancel_registration, is_organizer, record, register, verify_ticket


def event_counts(queryset):
    return queryset.select_related('owner').annotate(
        confirmed_count=Count('registrations', filter=Q(registrations__status='confirmed')),
        waiting_count=Count('registrations', filter=Q(registrations__status='waiting')),
        checked_count=Count('registrations', filter=Q(registrations__status='checked_in')),
        cancelled_count=Count('registrations', filter=Q(registrations__status='cancelled')),
    )


@login_required
def home(request):
    events = event_counts(Event.objects.all())
    query = request.GET.get('q', '').strip()
    category = request.GET.get('category', '')
    state = request.GET.get('state', '')
    if query:
        events = events.filter(Q(title__icontains=query) | Q(location__icontains=query))
    if category:
        events = events.filter(category=category)
    if state == 'open':
        events = events.filter(status='published', registration_opens__lte=timezone.now(), registration_closes__gt=timezone.now())
    if state == 'checkin':
        events = events.filter(status='published', checkin_opens__lte=timezone.now(), checkin_closes__gt=timezone.now())
    own = {r.event_id: r for r in Registration.objects.filter(user=request.user)}
    cards = [(event, own.get(event.pk)) for event in events]
    now = timezone.now()
    return render(request, 'events/home.html', {
        'cards': cards, 'query': query, 'category': category, 'state': state,
        'categories': ['学术交流', '文体活动', '志愿服务', '校园生活'],
        'open_count': Event.objects.filter(status='published', registration_opens__lte=now, registration_closes__gt=now).count(),
        'my_count': Registration.objects.filter(user=request.user, event__status='published').exclude(status='cancelled').count(),
        'waiting_count': Registration.objects.filter(user=request.user, status='waiting', event__status='published').count(),
    })


@login_required
def my_registrations(request):
    registrations = Registration.objects.filter(user=request.user).select_related('event').order_by('-updated_at')
    return render(request, 'events/my.html', {'registrations': registrations})


@login_required
def detail(request, event_id):
    event = get_object_or_404(event_counts(Event.objects.all()), pk=event_id)
    reg = Registration.objects.filter(event=event, user=request.user).first()
    owner = event.owner_id == request.user.pk
    return render(request, 'events/detail.html', {
        'event': event, 'registration': reg, 'owner': owner, 'verifier': can_verify(event, request.user),
        'roster': event.registrations.select_related('user') if owner else None,
        'logs': event.logs.select_related('actor', 'registration__user')[:20] if owner else None,
    })


@login_required
@require_POST
def register_view(request, event_id):
    get_object_or_404(Event, pk=event_id)
    try:
        reg = register(event_id, request.user)
        messages.success(request, '报名已确认，可以查看入场凭证。' if reg.status == 'confirmed' else '当前名额已满，已加入候补队列。')
    except BusinessError as exc:
        messages.error(request, str(exc))
    return redirect('detail', event_id=event_id)


@login_required
@require_POST
def cancel_view(request, event_id):
    get_object_or_404(Event, pk=event_id)
    try:
        cancel_registration(event_id, request.user)
        messages.success(request, '已取消报名；如有候补，系统已按顺序递补。')
    except BusinessError as exc:
        messages.error(request, str(exc))
    return redirect('my')


@login_required
def manage(request):
    if not is_organizer(request.user):
        raise PermissionDenied
    events = list(event_counts(Event.objects.filter(owner=request.user)))
    return render(request, 'events/manage.html', {
        'events': events,
        'totals': {'events': len(events), 'occupied': sum(e.occupied for e in events),
                   'waiting': sum(e.waiting_count for e in events if e.status == 'published'), 'checked': sum(e.checked_count for e in events)},
    })


@login_required
def create_event(request):
    if not is_organizer(request.user):
        raise PermissionDenied
    form = EventForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            event = form.save(commit=False)
            event.owner = request.user
            event.save()
            EventStaff.objects.bulk_create([EventStaff(event=event, user=user) for user in form.cleaned_data['staff']])
            record(event, request.user, 'publish', after='published')
        messages.success(request, '活动已发布。容量和时间在发布后固定。')
        return redirect('detail', event_id=event.pk)
    return render(request, 'events/create.html', {'form': form})


@login_required
@require_POST
def cancel_event_view(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    if event.owner_id != request.user.pk:
        raise PermissionDenied
    try:
        cancel_event(event_id, request.user)
        messages.success(request, '活动已取消，历史报名和操作记录保留。')
    except BusinessError as exc:
        messages.error(request, str(exc))
    return redirect('detail', event_id=event_id)


def own_ticket(request, registration_id):
    reg = get_object_or_404(Registration.objects.select_related('event'), pk=registration_id, user=request.user)
    if not reg.ticket_available:
        from django.http import Http404
        raise Http404('当前报名没有有效凭证。')
    return reg


@login_required
@never_cache
def ticket(request, registration_id):
    return render(request, 'events/ticket.html', {'registration': own_ticket(request, registration_id)})


@login_required
@never_cache
def ticket_qr(request, registration_id):
    reg = own_ticket(request, registration_id)
    url = request.build_absolute_uri(reverse('checkin', args=[reg.event_id])) + '?' + urlencode({'token': str(reg.token)})
    buffer = io.BytesIO()
    qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=7, border=4).save(buffer)
    return HttpResponse(buffer.getvalue(), content_type='image/svg+xml')


@login_required
@never_cache
def checkin(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    if not can_verify(event, request.user):
        raise PermissionDenied
    data = request.POST if request.method == 'POST' else request.GET
    form = TicketForm(data if data else None)
    preview = None
    if data and form.is_valid():
        try:
            preview = verify_ticket(event_id, form.cleaned_data['token'], request.user, consume=request.method == 'POST')
            if request.method == 'POST':
                messages.success(request, '核验成功，已登记一次有效入场。')
                return redirect('checkin', event_id=event_id)
        except BusinessError as exc:
            form.add_error('token', str(exc))
    if request.method == 'POST' and form.errors:
        record(event, request.user, 'checkin_rejected')
    return render(request, 'events/checkin.html', {'event': event, 'form': form, 'preview': preview})


@login_required
def checkin_events(request):
    events = Event.objects.filter(Q(owner=request.user) | Q(staff_assignments__user=request.user)).distinct()
    return render(request, 'events/checkin_events.html', {'events': events})


def csv_safe(value):
    text = str(value)
    return "'" + text if text.lstrip().startswith(('=', '+', '-', '@')) or text.startswith(('\t', '\r', '\n')) else text


@login_required
@never_cache
def export(request, event_id):
    event = get_object_or_404(Event, pk=event_id)
    if event.owner_id != request.user.pk:
        raise PermissionDenied
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="event-{event_id}-registrations.csv"'
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow(['申请序号', '演示账号', '展示姓名', '当前状态', '更新时间'])
    for reg in event.registrations.select_related('user').order_by('sequence'):
        writer.writerow([reg.sequence, csv_safe(reg.user.username), csv_safe(reg.user.get_full_name()),
                         reg.get_status_display(), timezone.localtime(reg.updated_at).isoformat()])
    record(event, request.user, 'export')
    return response
