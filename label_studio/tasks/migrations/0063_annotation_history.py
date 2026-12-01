from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def snapshot_existing_annotations(apps, schema_editor):
    """Keep one current snapshot for the five newest annotations on each task.

    Older overwritten versions cannot be reconstructed; this only records the
    result that exists at migration time.
    """
    Annotation = apps.get_model('tasks', 'Annotation')
    AnnotationHistory = apps.get_model('tasks', 'AnnotationHistory')
    Task = apps.get_model('tasks', 'Task')

    for task_id in Task.objects.values_list('id', flat=True).iterator():
        newest_ids = list(
            Annotation.objects.filter(task_id=task_id)
            .order_by('-updated_at', '-id')
            .values_list('id', flat=True)[:5]
        )
        if not newest_ids:
            continue
        rows = []
        annotations = Annotation.objects.filter(id__in=newest_ids).order_by('updated_at', 'id')
        for annotation in annotations:
            if annotation.was_cancelled:
                action = 'skipped'
            else:
                action = annotation.last_action or 'submitted'
            rows.append(
                AnnotationHistory(
                    annotation_id=annotation.id,
                    task_id=task_id,
                    project_id=annotation.project_id,
                    result=annotation.result,
                    action=action,
                    created_by_id=annotation.updated_by_id or annotation.completed_by_id,
                    created_at=annotation.updated_at or annotation.created_at,
                    was_cancelled=annotation.was_cancelled,
                    lead_time=annotation.lead_time,
                )
            )
        AnnotationHistory.objects.bulk_create(rows)


class Migration(migrations.Migration):
    dependencies = [
        ('tasks', '0062_task_data_trgm_idx_async'),
        ('projects', '0036_projecthotkeypreference'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AnnotationHistory',
            fields=[
                (
                    'id',
                    models.AutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name='ID'
                    ),
                ),
                (
                    'result',
                    models.JSONField(
                        default=None,
                        help_text='Annotation result at the time it was submitted',
                        null=True,
                        verbose_name='result',
                    ),
                ),
                (
                    'action',
                    models.CharField(
                        choices=[
                            ('prediction', 'Created from prediction'),
                            ('propagated_annotation', 'Created from another annotation'),
                            ('imported', 'Imported'),
                            ('submitted', 'Submitted'),
                            ('updated', 'Updated'),
                            ('skipped', 'Skipped'),
                            ('accepted', 'Accepted'),
                            ('rejected', 'Rejected'),
                            ('fixed_and_accepted', 'Fixed and accepted'),
                            ('deleted_review', 'Deleted review'),
                        ],
                        help_text='What happened in this submission (submitted, updated, skipped, imported, ...)',
                        max_length=128,
                        verbose_name='action',
                    ),
                ),
                ('created_at', models.DateTimeField(auto_now_add=True, verbose_name='created at')),
                ('was_cancelled', models.BooleanField(default=False, verbose_name='was cancelled')),
                ('lead_time', models.FloatField(default=None, null=True, verbose_name='lead time')),
                (
                    'annotation',
                    models.ForeignKey(
                        help_text='Annotation this submission snapshot belongs to',
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='history',
                        to='tasks.annotation',
                    ),
                ),
                (
                    'created_by',
                    models.ForeignKey(
                        help_text='User who submitted this version',
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name='annotation_history',
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    'project',
                    models.ForeignKey(
                        help_text='Project ID for this submission snapshot',
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='annotation_history',
                        to='projects.project',
                    ),
                ),
                (
                    'task',
                    models.ForeignKey(
                        help_text='Task this submission snapshot belongs to',
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name='annotation_history',
                        to='tasks.task',
                    ),
                ),
            ],
            options={
                'db_table': 'task_annotation_history',
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.AddIndex(
            model_name='annotationhistory',
            index=models.Index(fields=['task', 'created_at'], name='task_ann_hist_task_created_idx'),
        ),
        migrations.AddIndex(
            model_name='annotationhistory',
            index=models.Index(fields=['annotation', 'created_at'], name='task_ann_hist_ann_created_idx'),
        ),
        migrations.RunPython(snapshot_existing_annotations, migrations.RunPython.noop),
    ]
