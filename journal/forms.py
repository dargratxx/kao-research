from django import forms
from django.core.validators import FileExtensionValidator
from django.utils import timezone

from .models import Issue, Submission


class SubmissionForm(forms.ModelForm):
    languages = forms.MultipleChoiceField(
        label="Язык статьи",
        choices=[("ky", "Кыргызский"), ("ru", "Русский"), ("en", "Английский")],
        widget=forms.CheckboxSelectMultiple,
    )
    file = forms.FileField(
        label="Файл статьи (DOCX)",
        validators=[FileExtensionValidator(["docx"])],
    )

    class Meta:
        model = Submission
        fields = ("issue", "title", "abstract", "keywords", "udk", "direction", "languages", "file")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        today = timezone.localdate()
        self.fields["issue"].queryset = Issue.objects.filter(
            submissions_open__lte=today, submissions_close__gte=today
        )
        self.fields["issue"].required = False
        self.fields["issue"].empty_label = "Без выпуска"
        self.fields["issue"].label = "Выпуск журнала"
        if self.instance.pk:
            self.fields["file"].required = False
            self.initial["languages"] = self.instance.languages.split(",")        

    def clean_languages(self):
        return ",".join(self.cleaned_data["languages"])