"""Persist the last N submitted annotation versions for each task."""

import copy

from django.conf import settings
from django.db import transaction


def submission_history_limit() -> int:
    return int(getattr(settings, 'ANNOTATION_SUBMISSION_HISTORY_LIMIT', 5))


def prune_task_annotation_history(task_id, limit=None) -> None:
    from tasks.models import AnnotationHistory

    limit = submission_history_limit() if limit is None else int(limit)
    qs = AnnotationHistory.objects.filter(task_id=task_id)
    if limit < 1:
        qs.delete()
        return

    keep_ids = list(qs.order_by('-created_at', '-id').values_list('id', flat=True)[:limit])
    if not keep_ids:
        return
    qs.exclude(id__in=keep_ids).delete()


def _user_id(user):
    user_id = getattr(user, 'pk', None)
    if not user_id:
        return None
    return user


def record_annotation_submission(annotation, user, action):
    """Store one submission snapshot and drop versions beyond the per-task cap."""
    from tasks.models import Annotation, AnnotationHistory, Task

    if annotation is None or not annotation.task_id:
        return None

    actor = _user_id(user)
    with transaction.atomic():
        Task.objects.select_for_update().filter(id=annotation.task_id).exists()
        history = AnnotationHistory.objects.create(
            annotation=annotation,
            task_id=annotation.task_id,
            project_id=annotation.project_id,
            result=copy.deepcopy(annotation.result),
            action=action,
            created_by=actor,
            was_cancelled=bool(annotation.was_cancelled),
            lead_time=annotation.lead_time,
        )
        Annotation.objects.filter(id=annotation.id).update(last_action=action, last_created_by=actor)
        prune_task_annotation_history(annotation.task_id)
        return history


def record_annotation_submissions(annotations, user, action) -> None:
    for annotation in annotations or []:
        record_annotation_submission(annotation, user or getattr(annotation, 'completed_by', None), action)
