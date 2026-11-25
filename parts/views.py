import json
import os
from datetime import date
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.utils import timezone
from core.models import log_activity
from projects.models import Project
from projects.utils import ensure_project_subfolder, sanitize_folder_name, cleanup_empty_dirs
from .models import Part, Category
from .forms import PartForm, CommonPartForm, CategoryForm, PartRowForm


def _number_from_file(number, f):
    if not number and f:
        return os.path.splitext(f.name)[0]
    return number or ''


def _file_date(f):
    try:
        if hasattr(f, 'temporary_file_path'):
            tp = f.temporary_file_path()
            if tp and os.path.exists(tp):
                return date.fromtimestamp(os.path.getmtime(tp))
    except Exception:
        pass
    return timezone.now().date()


def _format_size(size_bytes):
    if not size_bytes:
        return ''
    size_bytes = int(size_bytes)
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size_bytes < 1024:
            return f'{size_bytes:.1f} {unit}' if unit != 'B' else f'{size_bytes} B'
        size_bytes /= 1024
    return f'{size_bytes:.1f} TB'


def _ensure_part_folders(project, uploaded_files):
    """Recreate the project subfolders needed by the uploaded files."""
    if not project or not project.number:
        return
    safe_number = sanitize_folder_name(project.number)
    has_model = any(f and os.path.splitext(f.name)[1].lower() in Part.MODEL_EXTENSIONS for f in uploaded_files)
    has_drawing = any(f and os.path.splitext(f.name)[1].lower() not in Part.MODEL_EXTENSIONS for f in uploaded_files)
    if not uploaded_files:
        has_drawing = True
    if has_drawing:
        ensure_project_subfolder(project, f'{safe_number}_drawings')
    if has_model:
        ensure_project_subfolder(project, f'{safe_number}_models')


def _part_row_context(part, style='compact', errors=None):
    return {
        'part': part,
        'style': style,
        'show_project': style == 'full',
        'errors': errors or {},
        'categories': Category.objects.all(),
    }


@login_required
def part_common_latest(request):
    from django.utils import timezone
    from datetime import timedelta
    parts = Part.objects.filter(is_active=True, created_at__gte=timezone.now() - timedelta(minutes=10)).select_related('category').order_by('-created_at')[:5]
    return render(request, 'parts/common_latest.html', {'parts': parts})


@login_required
def part_list(request):
    parts = Part.objects.select_related('category', 'project').all()
    parts, sort, order, sort_label = apply_part_sorting(parts, request)
    page_obj = Paginator(parts, PART_PAGE_SIZE).get_page(request.GET.get('page'))
    context = {
        'parts': page_obj.object_list, 'page_obj': page_obj, 'style': 'full',
        'sort_options': PART_SORT_OPTIONS, 'current_sort': sort, 'current_order': order,
        'current_sort_label': sort_label,
        'categories': Category.objects.all(),
    }
    if request.headers.get('HX-Request'):
        return render(request, 'parts/partials/parts_box.html', context)
    return render(request, 'parts/part_list.html', context)


@login_required
def part_projects(request):
    from django.db.models import Q
    from projects.models import Project
    exclude_q = Q()
    for ext in Part.MODEL_EXTENSIONS + Part.DXF_EXTENSIONS:
        exclude_q |= Q(file__iendswith=ext)
    drawing_project_ids = Part.objects.exclude(exclude_q).values_list('project_id', flat=True).distinct()
    projects = Project.objects.filter(id__in=drawing_project_ids)
    return render(request, 'parts/part_projects.html', {'projects': projects})


PART_PAGE_SIZE = 5

PART_SORT_OPTIONS = [
    ('number', 'Number'),
    ('file_ext', 'Extension'),
    ('category__name', 'Category'),
    ('size', 'Size'),
    ('created', 'Date Created'),
    ('updated', 'Date Updated'),
]


def apply_part_sorting(queryset, request):
    sort_params = request.GET.getlist('sort')
    order_params = request.GET.getlist('order')
    sort = sort_params[-1] if sort_params else 'number'
    order = order_params[-1] if order_params else 'asc'
    valid_fields = [f[0] for f in PART_SORT_OPTIONS]
    if sort not in valid_fields:
        sort = 'number'
    if order not in ('asc', 'desc'):
        order = 'asc'
    sort_label = dict(PART_SORT_OPTIONS).get(sort, 'Sort')
    if sort == 'file_ext':
        items = list(queryset)
        items.sort(key=lambda p: (p.file_ext or '', p.pk), reverse=(order == 'desc'))
        return items, sort, order, sort_label
    # Stable secondary key: equal numbers must not move between pages.
    if sort != 'pk':
        queryset = queryset.order_by(sort, 'pk') if order == 'asc' else queryset.order_by(f'-{sort}', 'pk')
    return queryset, sort, order, sort_label


@login_required
def part_page(request, project_slug):
    from django.db.models import Q
    from projects.models import Project
    project = get_object_or_404(Project, slug=project_slug)
    exclude_q = Q()
    for ext in Part.MODEL_EXTENSIONS + Part.DXF_EXTENSIONS:
        exclude_q |= Q(file__iendswith=ext)
    parts = Part.objects.filter(project=project).exclude(exclude_q).select_related('category')
    parts, sort, order, sort_label = apply_part_sorting(parts, request)
    page_obj = Paginator(parts, PART_PAGE_SIZE).get_page(request.GET.get('page'))
    context = {
        'project': project, 'parts': page_obj.object_list, 'page_obj': page_obj,
        'style': 'compact',
        'sort_options': PART_SORT_OPTIONS, 'current_sort': sort, 'current_order': order,
        'current_sort_label': sort_label,
        'categories': Category.objects.all(),
    }
    if request.headers.get('HX-Request'):
        return render(request, 'parts/partials/parts_box.html', context)
    return render(request, 'parts/part_page.html', context)


@login_required
def part_create(request, project_slug):
    from projects.models import Project
    project = get_object_or_404(Project, slug=project_slug)
    form = PartForm(request.POST)
    if form.is_valid():
        if project.number:
            safe_number = sanitize_folder_name(project.number)
            up_files = request.FILES.getlist('file')
            has_model = False
            has_drawing = False
            if up_files:
                for f in up_files:
                    if f:
                        ext = os.path.splitext(f.name)[1].lower()
                        if ext in Part.MODEL_EXTENSIONS:
                            has_model = True
                        else:
                            has_drawing = True
            else:
                has_drawing = True
            if has_drawing:
                ensure_project_subfolder(project, f'{safe_number}_drawings')
            if has_model:
                ensure_project_subfolder(project, f'{safe_number}_models')
        up_files = request.FILES.getlist('file')
        if up_files:
            for f in up_files:
                if f:
                    fd = _file_date(f)
                    Part.objects.create(project=project, number=_number_from_file(form.cleaned_data.get('number'), f), category=form.cleaned_data.get('category'), size=_format_size(f.size), rev=form.cleaned_data.get('rev'), created=fd, updated=fd, file=f)
        else:
            part = form.save(commit=False)
            part.number = _number_from_file(form.cleaned_data.get('number'), None)
            part.project = project
            part.save()
        log_activity(request.user, 'created', 'Part created')
        if request.headers.get('HX-Request'):
            response = HttpResponse('<script>closeSlideOver()</script>')
            response['HX-Refresh'] = 'true'
            return response
        messages.success(request, 'Part added successfully.')
        return redirect('parts:page', project_slug=project.slug)
    return render(request, 'parts/part_form.html', {'form': form, 'project': project, 'title': 'Add Part'})


@login_required
def part_edit(request, pk):
    part = get_object_or_404(Part, pk=pk)
    form = PartForm(request.POST, instance=part)
    if form.is_valid():
        part = form.save()
        log_activity(request.user, 'updated', f'Part {part.number} updated', part)
        if request.headers.get('HX-Request'):
            response = HttpResponse('<script>closeSlideOver()</script>')
            response['HX-Refresh'] = 'true'
            return response
        messages.success(request, 'Part updated successfully.')
        if part.project:
            return redirect('parts:page', project_slug=part.project.slug)
        return redirect('parts:list')
    return render(request, 'parts/part_form.html', {'form': form, 'part': part, 'project': part.project, 'title': 'Edit Part'})


@login_required
def part_delete(request, pk):
    part = get_object_or_404(Part, pk=pk)
    project_slug = part.project.slug if part.project else None
    log_activity(request.user, 'deleted', f'Part {part.number} deleted', part)
    if part.file:
        file_dir = os.path.dirname(part.file.path)
        part.file.delete(save=False)
        cleanup_empty_dirs(file_dir)
    pk = part.pk
    part.delete()
    if request.POST.get('inline') == '1':
        response = HttpResponse(status=204)
        response['HX-Trigger'] = json.dumps({'partDeleted': {'pk': pk}})
        return response
    if request.headers.get('HX-Request'):
        response = HttpResponse('<script>closeSlideOver()</script>')
        response['HX-Refresh'] = 'true'
        return response
    messages.success(request, 'Part deleted.')
    next_url = request.POST.get('next') or request.GET.get('next') or ''
    if next_url.strip():
        return redirect(next_url)
    if project_slug:
        return redirect('parts:page', project_slug=project_slug)
    return redirect('parts:list')


@login_required
def parts_batch_create(request, project_slug=None):
    """Save a whole batch of inline rows in one atomic POST."""
    if request.method != 'POST':
        return HttpResponseNotAllowed(['POST'])
    project = get_object_or_404(Project, slug=project_slug) if project_slug else None
    row_ids = [rid.strip() for rid in request.POST.get('row_ids', '').split(',')]
    row_ids = [rid for rid in row_ids if rid.isdigit()]
    if len(row_ids) > 50:
        return JsonResponse({'errors': {'__all__': ['Too many rows (50 max).']}}, status=422)

    prepared = []
    errors = {}
    for rid in row_ids:
        number = request.POST.get(f'number_{rid}', '')
        category = request.POST.get(f'category_{rid}', '')
        rev = request.POST.get(f'rev_{rid}', '')
        uploaded = request.FILES.get(f'file_{rid}')
        if not (number.strip() or category.strip() or rev.strip() or uploaded):
            continue
        form = PartRowForm(
            {'number': number, 'category': category, 'rev': rev},
            {'file': uploaded},
        )
        if form.is_valid():
            prepared.append(form.cleaned_data)
        else:
            errors[rid] = [
                str(error)
                for form_errors in form.errors.values()
                for error in form_errors
            ]
    if errors:
        return JsonResponse({'errors': errors}, status=422)

    _ensure_part_folders(project, [data['file'] for data in prepared if data.get('file')])
    created = []
    try:
        with transaction.atomic():
            for data in prepared:
                uploaded = data.get('file')
                part = Part(
                    project=project,
                    number=_number_from_file(data.get('number'), uploaded),
                    category=data.get('category'),
                    rev=data.get('rev', ''),
                    created_by=request.user,
                )
                if uploaded:
                    part.file = uploaded
                    part.size = _format_size(uploaded.size)
                    part_date = _file_date(uploaded)
                    part.created = part_date
                    part.updated = part_date
                part.save()
                created.append(part)
            if created:
                log_activity(request.user, 'created', f'{len(created)} part(s) created')
    except Exception:
        # DB is rolled back; remove files that were already written to disk.
        for part in created:
            if part.file:
                part.file.delete(save=False)
        raise
    return JsonResponse({'ok': True, 'created': len(created)}, status=201)


@login_required
def part_row_edit(request, pk):
    """Return a replacement <tr>: editable on GET/422, read-only on success."""
    part = get_object_or_404(Part, pk=pk)
    style = request.GET.get('style') or request.POST.get('style') or 'compact'
    if request.method == 'GET':
        form = PartRowForm(instance=part)
        return render(request, 'parts/partials/part_row_edit.html',
                      {**_part_row_context(part, style), 'form': form})
    if request.method != 'POST':
        return HttpResponseNotAllowed(['GET', 'POST'])

    form = PartRowForm(request.POST, request.FILES, instance=part)
    if not form.is_valid():
        return render(request, 'parts/partials/part_row_edit.html',
                      {**_part_row_context(part, style, form.errors), 'form': form}, status=422)

    old_file = part.file
    uploaded = form.cleaned_data.get('file')
    updated = form.save(commit=False)
    if uploaded:
        updated.file = uploaded
        updated.size = _format_size(uploaded.size)
        part_date = _file_date(uploaded)
        updated.created = part_date
        updated.updated = part_date
    updated.save()
    if uploaded and old_file and old_file.name:
        old_file.delete(save=False)
    log_activity(request.user, 'updated', f'Part {updated.number} updated', updated)
    return render(request, 'parts/partials/part_row.html', _part_row_context(updated, style))


@login_required
def part_row_cancel(request, pk):
    part = get_object_or_404(Part, pk=pk)
    style = request.GET.get('style') or 'compact'
    return render(request, 'parts/partials/part_row.html', _part_row_context(part, style))


@login_required
def project_parts_section(request, project_slug, kind):
    """A single parts section of the project edit page, refreshed after inline add."""
    project = get_object_or_404(Project, slug=project_slug)
    all_parts = list(project.parts.select_related('category').all())
    if kind == 'models':
        parts = [part for part in all_parts if part.is_model]
        title = 'Models'
        page_url = reverse('parts:model_page', args=[project.slug])
    elif kind == 'dxf':
        parts = [part for part in all_parts if part.is_dxf]
        title = 'DXF'
        page_url = reverse('parts:dxf_page', args=[project.slug])
    else:
        parts = [part for part in all_parts if not part.is_model and not part.is_dxf]
        title = 'Drawings'
        page_url = reverse('parts:page', args=[project.slug])
    return render(request, 'parts/partials/project_parts_section.html', {
        'project': project, 'kind': kind, 'title': title,
        'parts': parts[:4], 'parts_count': len(parts), 'page_url': page_url,
        'batch_url': reverse('parts:batch_create_project', args=[project.slug]),
        'section_url': reverse('parts:project_section', args=[project.slug, kind]),
        'categories': Category.objects.all(),
    })


@login_required
def common_save(request):
    form = CommonPartForm(request.POST)
    if form.is_valid():
        project = form.cleaned_data.get('project')
        if project and project.number:
            safe_number = sanitize_folder_name(project.number)
            up_files = request.FILES.getlist('file')
            has_model = False
            has_drawing = False
            if up_files:
                for f in up_files:
                    if f:
                        ext = os.path.splitext(f.name)[1].lower()
                        if ext in Part.MODEL_EXTENSIONS:
                            has_model = True
                        else:
                            has_drawing = True
            else:
                has_drawing = True
            if has_drawing:
                ensure_project_subfolder(project, f'{safe_number}_drawings')
            if has_model:
                ensure_project_subfolder(project, f'{safe_number}_models')
        up_files = request.FILES.getlist('file')
        if up_files:
            for f in up_files:
                if f:
                    fd = _file_date(f)
                    Part.objects.create(number=_number_from_file(form.cleaned_data.get('number'), f), category=form.cleaned_data.get('category'), size=_format_size(f.size), rev=form.cleaned_data.get('rev'), created=fd, updated=fd, file=f)
        else:
            part = form.save(commit=False)
            part.number = _number_from_file(form.cleaned_data.get('number'), None)
            part.save()
        log_activity(request.user, 'created', 'Part created')
        if request.headers.get('HX-Request'):
            return HttpResponse('<script>closeSlideOver(); refreshSection("parts")</script>')
        messages.success(request, 'Part added successfully.')
        return redirect('parts:list')
    return render(request, 'parts/part_common_form.html', {'form': form, 'title': 'Add Part'})


@login_required
def common_delete(request, pk):
    part = get_object_or_404(Part, pk=pk)
    log_activity(request.user, 'deleted', f'Part {part.number} deleted', part)
    if part.file:
        file_dir = os.path.dirname(part.file.path)
        part.file.delete(save=False)
        cleanup_empty_dirs(file_dir)
    part.delete()
    if request.headers.get('HX-Request'):
        response = HttpResponse('<script>closeSlideOver()</script>')
        response['HX-Refresh'] = 'true'
        return response
    messages.success(request, 'Part deleted.')
    return redirect('parts:list')


@login_required
def model_projects(request):
    from projects.models import Project
    projects = Project.objects.filter(parts__isnull=False, parts__file__isnull=False).distinct()
    return render(request, 'parts/model_projects.html', {'projects': projects})


@login_required
def model_page(request, project_slug):
    from django.db.models import Q
    from projects.models import Project
    project = get_object_or_404(Project, slug=project_slug)
    model_ext_q = Q()
    for ext in Part.MODEL_EXTENSIONS:
        model_ext_q |= Q(file__iendswith=ext)
    parts = Part.objects.filter(project=project).filter(model_ext_q).select_related('category')
    parts, sort, order, sort_label = apply_part_sorting(parts, request)
    page_obj = Paginator(parts, PART_PAGE_SIZE).get_page(request.GET.get('page'))
    context = {
        'project': project, 'parts': page_obj.object_list, 'page_obj': page_obj,
        'style': 'compact',
        'sort_options': PART_SORT_OPTIONS, 'current_sort': sort, 'current_order': order,
        'current_sort_label': sort_label,
        'categories': Category.objects.all(),
    }
    if request.headers.get('HX-Request'):
        return render(request, 'parts/partials/parts_box.html', context)
    return render(request, 'parts/model_page.html', context)


@login_required
def dxf_page(request, project_slug):
    from django.db.models import Q
    from projects.models import Project
    project = get_object_or_404(Project, slug=project_slug)
    dxf_ext_q = Q()
    for ext in Part.DXF_EXTENSIONS:
        dxf_ext_q |= Q(file__iendswith=ext)
    parts = Part.objects.filter(project=project).filter(dxf_ext_q).select_related('category')
    parts, sort, order, sort_label = apply_part_sorting(parts, request)
    page_obj = Paginator(parts, PART_PAGE_SIZE).get_page(request.GET.get('page'))
    context = {
        'project': project, 'parts': page_obj.object_list, 'page_obj': page_obj,
        'style': 'compact',
        'sort_options': PART_SORT_OPTIONS, 'current_sort': sort, 'current_order': order,
        'current_sort_label': sort_label,
        'categories': Category.objects.all(),
    }
    if request.headers.get('HX-Request'):
        return render(request, 'parts/partials/parts_box.html', context)
    return render(request, 'parts/dxf_page.html', context)


@login_required
def category_list(request):
    categories = Category.objects.all()
    return render(request, 'parts/category_list.html', {'categories': categories})


@login_required
def category_detail(request, pk):
    category = get_object_or_404(Category, pk=pk)
    parts = Part.objects.filter(category=category).select_related('project')
    return render(request, 'parts/category_detail.html', {'category': category, 'parts': parts})


@login_required
def category_save(request):
    form = CategoryForm(request.POST)
    if form.is_valid():
        category = form.save()
        log_activity(request.user, 'created', f'Category {category.name} created', category)
        if request.headers.get('HX-Request'):
            return render(request, 'parts/partials/categories_box.html', {
                'categories': Category.objects.all(), 'error': '',
            })
        messages.success(request, 'Category created.')
        return redirect('parts:category_list')
    if request.headers.get('HX-Request'):
        return render(request, 'parts/partials/categories_box.html', {
            'categories': Category.objects.all(),
            'error': form.errors.get('name', ['Invalid category name.'])[0],
        }, status=422)
    return render(request, 'parts/category_form.html', {'form': form, 'title': 'Add Category'})


@login_required
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    log_activity(request.user, 'deleted', f'Category {category.name} deleted', category)
    category.delete()
    if request.headers.get('HX-Request'):
        response = HttpResponse('<script>closeSlideOver()</script>')
        response['HX-Refresh'] = 'true'
        return response
    messages.success(request, 'Category deleted.')
    return redirect('parts:category_list')
