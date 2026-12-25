from django import forms
from django.contrib.auth.models import User

from .models import Event


class EventForm(forms.ModelForm):
    category = forms.ChoiceField(label='活动类别', choices=[(s, s) for s in ['学术交流', '文体活动', '志愿服务', '校园生活']])
    staff = forms.ModelMultipleChoiceField(
        label='授权核验员', queryset=User.objects.filter(groups__name='verifier', is_active=True).distinct(),
        required=False, help_text='按住 Ctrl 可多选。发布者本人也可核验。',
    )

    class Meta:
        model = Event
        fields = ['title', 'category', 'location', 'capacity', 'description', 'registration_opens', 'registration_closes', 'checkin_opens', 'checkin_closes']
        widgets = {
            'description': forms.Textarea(attrs={'rows': 4}),
            **{name: forms.DateTimeInput(format='%Y-%m-%dT%H:%M', attrs={'type': 'datetime-local'})
               for name in ['registration_opens', 'registration_closes', 'checkin_opens', 'checkin_closes']},
        }


class TicketForm(forms.Form):
    token = forms.UUIDField(label='入场凭证', error_messages={'invalid': '请输入完整的 UUID 凭证。'})
