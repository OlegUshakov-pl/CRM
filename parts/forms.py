import os
from django import forms
from django.core.exceptions import ValidationError
from .models import Category, Part
from projects.models import Project


PART_ALLOWED_EXTENSIONS = set(
    Part.MODEL_EXTENSIONS + Part.DXF_EXTENSIONS + ['.pdf', '.jpg', '.jpeg', '.png', '.txt']
)
PART_MAX_FILE_SIZE = 50 * 1024 * 1024
PART_INPUT_CLASS = 'w-full px-2 py-1.5 border border-[#e8e8e8] text-[13px] outline-none focus:border-violet-300 transition-colors dark:bg-[#111] dark:text-white'
PART_SELECT_CLASS = 'px-2 py-1.5 border border-[#e8e8e8] text-[13px] outline-none focus:border-violet-300 transition-colors dark:bg-[#111] dark:text-white'


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def clean(self, data, initial=None):
        single_file_clean = super().clean
        if isinstance(data, (list, tuple)):
            result = [single_file_clean(d, initial) for d in data]
        else:
            result = [single_file_clean(data, initial)]
        if result == [None]:
            return None
        return result


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
                'placeholder': 'Category name',
            }),
        }


class PartForm(forms.ModelForm):
    file = MultipleFileField(
        label='File', required=False,
        widget=MultipleFileInput(attrs={
            'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors file:mr-3 file:py-1.5 file:px-3 file:border-0 file:bg-gray-100 file:text-sm file:font-medium hover:file:bg-gray-200',
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['number'].required = False
        self.fields['project'].queryset = Project.objects.filter(is_active=True)

    class Meta:
        model = Part
        fields = ['number', 'category', 'project', 'rev', 'created', 'updated']
        widgets = {
            'number': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
                'placeholder': 'Part / Drawing number',
            }),
            'category': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
            }),
            'project': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
            }),
            'rev': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
                'placeholder': 'Revision',
            }),
            'created': forms.DateInput(attrs={
                'type': 'date',
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
            }),
            'updated': forms.DateInput(attrs={
                'type': 'date',
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
            }),
        }


class PartRowForm(forms.ModelForm):
    """One inline row: number, optional category, revision and one optional file."""

    file = forms.FileField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['number'].required = False
        self.fields['number'].widget.attrs.update({
            'class': PART_INPUT_CLASS, 'placeholder': 'Number',
        })
        self.fields['category'].widget.attrs.update({'class': PART_SELECT_CLASS})
        self.fields['rev'].widget.attrs.update({
            'class': PART_INPUT_CLASS, 'placeholder': 'Rev',
        })
        self.fields['file'].widget.attrs.update({'class': PART_INPUT_CLASS})

    def clean_file(self):
        uploaded = self.cleaned_data.get('file')
        if not uploaded:
            return None
        if uploaded.name != os.path.basename(uploaded.name):
            raise ValidationError('Invalid file name.')
        ext = os.path.splitext(uploaded.name)[1].lower()
        if ext not in PART_ALLOWED_EXTENSIONS:
            raise ValidationError('Unsupported file extension.')
        if uploaded.size > PART_MAX_FILE_SIZE:
            raise ValidationError('File is too large (50 MB max).')
        return uploaded

    class Meta:
        model = Part
        fields = ['number', 'category', 'rev']


class CommonPartForm(forms.ModelForm):
    file = MultipleFileField(
        label='File', required=False,
        widget=MultipleFileInput(attrs={
            'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors file:mr-3 file:py-1.5 file:px-3 file:border-0 file:bg-gray-100 file:text-sm file:font-medium hover:file:bg-gray-200',
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['number'].required = False

    class Meta:
        model = Part
        fields = ['number', 'category', 'rev', 'created', 'updated']
        widgets = {
            'number': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
                'placeholder': 'Part / Drawing number',
            }),
            'category': forms.Select(attrs={
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
            }),
            'rev': forms.TextInput(attrs={
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
                'placeholder': 'Revision',
            }),
            'created': forms.DateInput(attrs={
                'type': 'date',
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
            }),
            'updated': forms.DateInput(attrs={
                'type': 'date',
                'class': 'w-full px-4 py-2.5 border border-[#e8e8e8] text-[14px] outline-none focus:border-violet-300 transition-colors',
            }),
        }
