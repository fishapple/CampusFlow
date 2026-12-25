from datetime import timedelta

from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from events.models import Event, EventStaff
from events.services import cancel_event, record, register, verify_ticket


class Command(BaseCommand):
    help = '创建合成演示数据；重复执行不删除、不重置已有账号、报名或活动。'

    @transaction.atomic
    def handle(self, *args, **options):
        organizer_group, _ = Group.objects.get_or_create(name='organizer')
        verifier_group, _ = Group.objects.get_or_create(name='verifier')
        users = {}
        profiles = [('organizer', '活动组织者'), ('checker', '现场核验员')]
        profiles += [(f'student{i:02}', f'演示同学{i:02}') for i in range(1, 9)]
        for username, name in profiles:
            user, created = User.objects.get_or_create(username=username, defaults={'first_name': name})
            if created:
                user.set_password('CampusDemo2026!')
                user.save(update_fields=['password'])
            users[username] = user
        users['organizer'].groups.add(organizer_group)
        users['checker'].groups.add(verifier_group)
        owner, checker = users['organizer'], users['checker']
        now = timezone.now()
        samples = [
            ('AI 创意与开发工作坊', '学术交流', '信息楼 A302', 3, 2,
             '从一个校园创意出发，体验需求梳理、原型设计与小功能实现。带上电脑，一起把想法变成可运行的作品。', [1, 3, 4, 2, 5], 'open'),
            ('光影漫步 · 校园摄影计划', '文体活动', '图书馆南门集合', 12, 3,
             '用镜头重新发现熟悉的校园。交流构图与光线，记录秋日的校园日常，零基础也可以参与。', [1, 3, 5, 6, 7], 'open'),
            ('让旧书遇见新读者', '志愿服务', '大学生活动中心 101', 8, 4,
             '整理捐赠图书、制作分类标签，让闲置的好书继续被阅读。一起做一件温暖而具体的小事。', [2, 4, 6], 'open'),
            ('职业探索 · 和未来聊一聊', '校园生活', '就业指导中心 203', 20, 6,
             '通过同伴交流与情景练习，探索自己的兴趣、能力和职业选择。活动尚未开放报名。', [], 'future'),
            ('周四开放麦 · 分享你的声音', '文体活动', '学生活动中心小剧场', 10, 0,
             '一段音乐、一个故事、一个想法。今天的开放麦已进入现场核验时段，演示一次有效入场。', [1, 3, 4, 6], 'checkin'),
            ('校园桌游体验夜', '校园生活', '社团活动室 B102', 16, 5,
             '因场地安排调整，本场模拟活动已取消。保留原报名与审计记录，用于展示活动取消后的处理。', [2, 7], 'cancelled'),
        ]
        created_count = 0
        for title, category, location, capacity, days, description, attendees, phase in samples:
            if Event.objects.filter(owner=owner, title=title).exists():
                continue
            event = Event.objects.create(
                title=title, owner=owner, category=category, location=location, description=description,
                capacity=capacity, registration_opens=now-timedelta(days=1),
                registration_closes=now+timedelta(days=max(days, 1)),
                checkin_opens=now+timedelta(days=max(days, 1), hours=1),
                checkin_closes=now+timedelta(days=max(days, 1), hours=3),
            )
            EventStaff.objects.create(event=event, user=checker)
            record(event, owner, 'publish', after='published')
            registrations = [register(event.pk, users[f'student{i:02}']) for i in attendees]
            if phase == 'future':
                event.registration_opens = now+timedelta(days=2)
                event.save(update_fields=['registration_opens'])
            elif phase == 'checkin':
                # 合成场景先完成报名，再切换到当前核验窗口；不伪造历史核验时间。
                event.registration_opens = now-timedelta(days=2)
                event.registration_closes = now-timedelta(hours=2)
                event.checkin_opens = now-timedelta(hours=1)
                event.checkin_closes = now+timedelta(hours=8)
                event.save(update_fields=['registration_opens', 'registration_closes', 'checkin_opens', 'checkin_closes'])
                verify_ticket(event.pk, registrations[1].token, checker, consume=True)
            elif phase == 'cancelled':
                cancel_event(event.pk, owner)
            created_count += 1
        self.stdout.write(self.style.SUCCESS(f'演示数据就绪：新增 {created_count} 场活动；已有记录保持不变。'))
        self.stdout.write('新建账号密码：CampusDemo2026!；账号 organizer / checker / student01…student08。')
