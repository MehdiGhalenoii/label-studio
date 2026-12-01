from organizations.models import Organization
from projects.models import Project
from rest_framework.test import APITestCase
from tasks.models import Annotation, AnnotationHistory, Task
from users.models import User

RESULT_A = [{'id': 'c1', 'from_name': 'sentiment', 'to_name': 'text', 'type': 'choices', 'value': {'choices': ['A']}}]
RESULT_B = [{'id': 'c1', 'from_name': 'sentiment', 'to_name': 'text', 'type': 'choices', 'value': {'choices': ['B']}}]


class TestAnnotationSubmissionHistory(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create(email='history@example.com', username='history')
        cls.user.set_password('password')
        cls.user.save()
        cls.organization = Organization.create_organization(created_by=cls.user, title='History Org')
        cls.user.active_organization = cls.organization
        cls.user.save(update_fields=['active_organization'])
        cls.project = Project.objects.create(
            title='History',
            organization=cls.organization,
            created_by=cls.user,
            label_config='<View><Text name="text" value="$text"/></View>',
        )
        cls.task = Task.objects.create(project=cls.project, data={'text': 'hello'})

    def setUp(self):
        self.client.force_authenticate(user=self.user)

    def _create(self, result=None, **extra):
        payload = {'result': result if result is not None else RESULT_A, **extra}
        response = self.client.post(f'/api/tasks/{self.task.id}/annotations/', payload, format='json')
        self.assertEqual(response.status_code, 201, response.content)
        return response.json()

    def test_submit_stores_a_snapshot(self):
        created = self._create()
        history = list(AnnotationHistory.objects.filter(annotation_id=created['id']))
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0].action, 'submitted')
        self.assertEqual(history[0].result, RESULT_A)
        self.assertEqual(history[0].task_id, self.task.id)

    def test_updates_keep_the_last_five_for_the_task(self):
        created = self._create(RESULT_A)
        annotation_id = created['id']
        for index in range(6):
            result = [{'id': 'c1', 'from_name': 'sentiment', 'to_name': 'text', 'type': 'choices', 'value': {'choices': [str(index)]}}]
            response = self.client.patch(
                f'/api/annotations/{annotation_id}/',
                {'result': result},
                format='json',
            )
            self.assertEqual(response.status_code, 200, response.content)

        stored = list(AnnotationHistory.objects.filter(task_id=self.task.id).order_by('-created_at', '-id'))
        self.assertEqual(len(stored), 5)
        # newest patch is index 5; the original submit and the first patch were pruned
        self.assertEqual(stored[0].result[0]['value']['choices'], ['5'])
        self.assertTrue(all(row.action == 'updated' for row in stored))

    def test_history_endpoint_is_newest_first_and_names_the_author(self):
        created = self._create(RESULT_A)
        annotation_id = created['id']
        response = self.client.patch(
            f'/api/annotations/{annotation_id}/',
            {'result': RESULT_B},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.content)

        history = self.client.get(f'/api/tasks/{self.task.id}/annotations/{annotation_id}/history')
        self.assertEqual(history.status_code, 200, history.content)
        body = history.json()
        self.assertEqual([item['action'] for item in body], ['updated', 'submitted'])
        self.assertEqual(body[0]['result'], RESULT_B)
        self.assertEqual(body[1]['result'], RESULT_A)
        self.assertEqual(body[0]['annotation_id'], annotation_id)
        self.assertEqual(body[0]['created_by']['email'], self.user.email)

    def test_ground_truth_only_patch_does_not_add_history(self):
        created = self._create()
        response = self.client.patch(
            f'/api/annotations/{created["id"]}/',
            {'ground_truth': True},
            format='json',
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(AnnotationHistory.objects.filter(annotation_id=created['id']).count(), 1)

    def test_skip_is_stored_as_skipped(self):
        created = self._create(result=[], was_cancelled=True)
        history = AnnotationHistory.objects.get(annotation_id=created['id'])
        self.assertEqual(history.action, 'skipped')
        self.assertTrue(history.was_cancelled)

    def test_missing_annotation_is_404(self):
        response = self.client.get(f'/api/tasks/{self.task.id}/annotations/999999/history')
        self.assertEqual(response.status_code, 404)

    def test_cap_is_shared_across_annotations_on_the_same_task(self):
        first = self._create(RESULT_A)
        second = self._create(RESULT_B)
        for index in range(4):
            result = [{'id': 'c1', 'from_name': 'sentiment', 'to_name': 'text', 'type': 'choices', 'value': {'choices': [f'second-{index}']}}]
            response = self.client.patch(f'/api/annotations/{second["id"]}/', {'result': result}, format='json')
            self.assertEqual(response.status_code, 200, response.content)

        stored = AnnotationHistory.objects.filter(task_id=self.task.id)
        self.assertEqual(stored.count(), 5)
        self.assertFalse(stored.filter(annotation_id=first['id']).exists())

    def test_direct_create_does_not_record_until_the_api_saves(self):
        annotation = Annotation.objects.create(
            task=self.task,
            project=self.project,
            completed_by=self.user,
            result=RESULT_A,
        )
        self.assertEqual(AnnotationHistory.objects.filter(annotation=annotation).count(), 0)
