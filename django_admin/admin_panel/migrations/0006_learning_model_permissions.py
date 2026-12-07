# Register unmanaged models for Django permissions. Startup bootstrap owns the tables.

import admin_panel.models
import django.core.validators
import django.db.models.deletion
import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('admin_panel', '0005_authvignetteitem'),
    ]

    operations = [
        migrations.CreateModel(
            name='Hackathon',
            fields=[
                ('id', models.CharField(default=admin_panel.models.generate_uuid, editable=False, max_length=64, primary_key=True, serialize=False)),
                ('title', models.CharField(max_length=255, verbose_name='Название')),
                ('description', models.TextField(blank=True, verbose_name='Описание')),
                ('case_brief', models.TextField(verbose_name='ТЗ кейса')),
                ('allowed_groups', models.JSONField(blank=True, default=list, help_text='JSON-массив названий групп. Пустой массив открывает хакатон всем.', verbose_name='Группы')),
                ('starts_at', models.DateTimeField(verbose_name='Начало')),
                ('ends_at', models.DateTimeField(verbose_name='Дедлайн')),
                ('prize_1_coins', models.PositiveIntegerField(default=0, verbose_name='Монеты за 1 место')),
                ('prize_2_coins', models.PositiveIntegerField(default=0, verbose_name='Монеты за 2 место')),
                ('prize_3_coins', models.PositiveIntegerField(default=0, verbose_name='Монеты за 3 место')),
                ('status', models.CharField(choices=[('UPCOMING', 'Предстоящий'), ('ACTIVE', 'Идёт'), ('JUDGING', 'На судействе'), ('FINISHED', 'Завершён')], default='UPCOMING', max_length=16, verbose_name='Статус')),
            ],
            options={
                'verbose_name': 'Хакатон',
                'verbose_name_plural': 'Хакатоны',
                'db_table': 'Hackathon',
                'ordering': ['-starts_at', 'id'],
                'managed': False,
            },
        ),
        migrations.CreateModel(
            name='HackathonSubmission',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('github_url', models.URLField(max_length=500, verbose_name='GitHub')),
                ('deploy_url', models.URLField(max_length=500, verbose_name='Деплой')),
                ('pitch_note', models.TextField(blank=True, verbose_name='Описание решения')),
                ('mentor_score', models.PositiveSmallIntegerField(blank=True, null=True, validators=[django.core.validators.MaxValueValidator(100)], verbose_name='Оценка')),
                ('mentor_comment', models.TextField(blank=True, verbose_name='Комментарий ментора')),
                ('place', models.PositiveSmallIntegerField(blank=True, null=True, validators=[django.core.validators.MinValueValidator(1), django.core.validators.MaxValueValidator(3)], verbose_name='Место')),
                ('submitted_at', models.DateTimeField(default=django.utils.timezone.now, verbose_name='Время отправки решения')),
            ],
            options={
                'verbose_name': 'Работа хакатона',
                'verbose_name_plural': 'Работы хакатонов',
                'db_table': 'HackathonSubmission',
                'ordering': ['submitted_at', 'id'],
                'managed': False,
            },
        ),
        migrations.CreateModel(
            name='HackathonTeam',
            fields=[
                ('id', models.CharField(default=admin_panel.models.generate_uuid, editable=False, max_length=64, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=100, verbose_name='Название команды')),
            ],
            options={
                'verbose_name': 'Команда хакатона',
                'verbose_name_plural': 'Команды хакатонов',
                'db_table': 'HackathonTeam',
                'ordering': ['name', 'id'],
                'managed': False,
            },
        ),
        migrations.CreateModel(
            name='LessonCompletion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ],
            options={
                'db_table': 'LessonCompletion',
                'managed': False,
            },
        ),
        migrations.CreateModel(
            name='TutorDailyQuota',
            fields=[
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, serialize=False, to='admin_panel.user')),
                ('day', models.DateField()),
                ('used', models.PositiveSmallIntegerField(default=0)),
            ],
            options={
                'db_table': 'TutorDailyQuota',
                'managed': False,
            },
        ),
    ]
