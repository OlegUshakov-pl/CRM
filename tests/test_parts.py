import json

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from parts.models import Category, Part
from projects.models import Project


class PartInlineTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser', password='testpass')
        self.client.login(username='testuser', password='testpass')
        self.project = Project.objects.create(name='Test Project', number='001', created_by=self.user)
        self.category = Category.objects.create(name='Mechanical')

    def _upload(self, name=b'data', filename='drawing.dxf'):
        return SimpleUploadedFile(filename, name)

    # --- pages ---------------------------------------------------------
    def test_pages_render(self):
        for url in [
            reverse('parts:list'),
            reverse('parts:page', args=[self.project.slug]),
            reverse('parts:model_page', args=[self.project.slug]),
            reverse('parts:dxf_page', args=[self.project.slug]),
        ]:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
        part = Part.objects.create(project=self.project, number='P-1', category=self.category)
        response = self.client.get(reverse('parts:category_detail', args=[self.category.pk]))
        self.assertEqual(response.status_code, 200)

    def test_project_edit_page_renders_inline_sections(self):
        part = Part.objects.create(project=self.project, number='P-1', file=self._upload())
        response = self.client.get(reverse('projects:edit', args=[self.project.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'parts-section-models')
        self.assertContains(response, 'parts-section-drawings')
        self.assertContains(response, 'parts-section-dxf')

    def test_project_section_endpoint(self):
        Part.objects.create(project=self.project, number='P-1', file=self._upload(filename='part.stp'))
        response = self.client.get(reverse('parts:project_section', args=[self.project.slug, 'models']))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'P-1')

    # --- batch create --------------------------------------------------
    def _batch(self, rows, project_url=None):
        data = {'row_ids': ','.join(str(row['id']) for row in rows)}
        for row in rows:
            data[f"number_{row['id']}"] = row.get('number', '')
            data[f"category_{row['id']}"] = row.get('category', '')
            data[f"rev_{row['id']}"] = row.get('rev', '')
            if row.get('file'):
                data[f"file_{row['id']}"] = row['file']
        url = project_url or reverse('parts:batch_create')
        return self.client.post(url, data)

    def test_batch_create_success(self):
        response = self._batch([
            {'id': 1, 'number': 'A-1', 'category': str(self.category.pk), 'rev': 'B'},
            {'id': 2, 'number': '', 'file': self._upload(filename='fileName.dxf')},
            {'id': 3, 'number': '', 'rev': ''},
        ])
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Part.objects.count(), 2)
        self.assertEqual(Part.objects.get(number='A-1').category, self.category)
        self.assertEqual(Part.objects.get(number='fileName').file_ext, '.dxf')
        self.assertEqual(Part.objects.get(number='A-1').created_by, self.user)

    def test_batch_create_with_project(self):
        response = self._batch(
            [{'id': 1, 'number': 'P-2'}],
            project_url=reverse('parts:batch_create_project', args=[self.project.slug]),
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Part.objects.get(number='P-2').project, self.project)

    def test_batch_create_error_is_atomic(self):
        response = self._batch([
            {'id': 1, 'number': 'GOOD'},
            {'id': 2, 'number': 'BAD', 'file': self._upload(filename='bad.exe')},
        ])
        self.assertEqual(response.status_code, 422)
        errors = json.loads(response.content)['errors']
        self.assertIn('2', errors)
        self.assertNotIn('1', errors)
        self.assertEqual(Part.objects.count(), 0)

    def test_batch_create_row_limit(self):
        rows = [{'id': i, 'number': f'P-{i}'} for i in range(51)]
        response = self._batch(rows)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(Part.objects.count(), 0)

    # --- inline edit ---------------------------------------------------
    def test_inline_edit_get_and_post(self):
        part = Part.objects.create(project=self.project, number='P-1', rev='A')
        url = reverse('parts:row_edit', args=[part.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-edit-row="1"')

        response = self.client.post(url + '?style=compact', {'number': 'P-2', 'category': '', 'rev': 'C'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'P-2')
        part.refresh_from_db()
        self.assertEqual(part.number, 'P-2')
        self.assertEqual(part.rev, 'C')

    def test_inline_edit_422_keeps_edit_row(self):
        part = Part.objects.create(number='P-1')
        url = reverse('parts:row_edit', args=[part.pk])
        response = self.client.post(url, {'number': 'X' * 256, 'category': '', 'rev': ''})
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, 'data-edit-row="1"', status_code=422)
        part.refresh_from_db()
        self.assertEqual(part.number, 'P-1')

    def test_inline_edit_cancel(self):
        part = Part.objects.create(number='P-1')
        response = self.client.get(reverse('parts:row_cancel', args=[part.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'P-1')
        self.assertNotContains(response, 'data-edit-row')

    def test_category_inline_add(self):
        response = self.client.post(
            reverse('parts:category_save'), {'name': 'Electrical'},
            HTTP_HX_REQUEST='true',
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Electrical')
        self.assertTrue(Category.objects.filter(name='Electrical').exists())

    # --- delete --------------------------------------------------------
    def test_inline_delete(self):
        part = Part.objects.create(number='P-1')
        response = self.client.post(reverse('parts:delete', args=[part.pk]), {'inline': '1'})
        self.assertEqual(response.status_code, 204)
        self.assertIn('partDeleted', response['HX-Trigger'])
        self.assertFalse(Part.objects.filter(pk=part.pk).exists())

    # --- list ----------------------------------------------------------
    def test_pagination_and_stable_sorting(self):
        for number in ['P-7', 'P-3', 'P-5', 'P-1', 'P-6', 'P-2', 'P-4']:
            Part.objects.create(number=number)
        response = self.client.get(reverse('parts:list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context['page_obj'].object_list), 5)
        self.assertContains(response, 'Showing page 1 of 2')
        self.assertEqual(
            [part.number for part in response.context['page_obj'].object_list],
            ['P-1', 'P-2', 'P-3', 'P-4', 'P-5'],
        )
        response = self.client.get(reverse('parts:list') + '?page=2')
        self.assertEqual(len(response.context['page_obj'].object_list), 2)
