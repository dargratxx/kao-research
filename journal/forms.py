from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.core.validators import FileExtensionValidator
from django.utils import timezone

from accounts.models import User

from .docx import NotDocx, count_pages
from .models import Comment, Issue, Submission


class SubmissionForm(forms.ModelForm):
    languages = forms.MultipleChoiceField(
        label="Язык статьи",
        choices=[("ky", "Кыргызский"), ("ru", "Русский"), ("en", "Английский")],
        widget=forms.CheckboxSelectMultiple,
    )
    file = forms.FileField(
        label="Файл статьи (DOCX)",
        validators=[FileExtensionValidator(["docx"])],
        help_text=f"Число страниц считается по файлу: нужно от {Submission.MIN_PAGES} до {Submission.MAX_PAGES}.",
    )

    class Meta:
        model = Submission
        fields = (
            "issue", "title", "abstract", "keywords", "udk", "direction",
            "languages", "file",
        )

    def __init__(self, *args, sending=False, **kwargs):
        self.sending = sending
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

    def clean_file(self):
        file = self.cleaned_data.get("file")
        if isinstance(file, UploadedFile):
            try:
                self.instance.pages = count_pages(file)
            except NotDocx:
                raise forms.ValidationError("Файл повреждён или это не документ Word (DOCX).")
        return file

    def clean(self):
        cleaned_data = super().clean()
        pages = self.instance.pages
        if self.sending and "file" not in self.errors and pages is not None:
            if not Submission.MIN_PAGES <= pages <= Submission.MAX_PAGES:
                self.add_error("file", (
                    f"В файле {pages} стр., а нужно от {Submission.MIN_PAGES} "
                    f"до {Submission.MAX_PAGES}. Загрузите исправленный файл."
                ))
        return cleaned_data


class OriginalityForm(forms.ModelForm):
    """Секретарь вводит процент оригинальности (шаг «Антиплагиат»)."""

    class Meta:
        model = Submission
        fields = ("originality",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["originality"].required = True


class ReviewerForm(forms.ModelForm):
    """Главный редактор назначает рецензента."""

    class Meta:
        model = Submission
        fields = ("reviewer",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reviewer"].required = True
        self.fields["reviewer"].queryset = User.objects.filter(role=User.Role.REVIEWER, is_active=True)
        self.fields["reviewer"].empty_label = "Выберите рецензента"


class PriceForm(forms.ModelForm):
    class Meta:
        model = Submission
        fields = ("price",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["price"].required = True
        self.fields["price"].help_text = "Нужна, только если одобряете статью."


class CommentForm(forms.ModelForm):
    use_required_attribute = False

    class Meta:
        model = Comment
        fields = ("text",)
        widgets = {"text": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, scientific=False, required=False, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields["text"]
        field.label = "Научный комментарий для автора" if scientific else "Комментарий для автора"
        field.help_text = "Обязателен, если возвращаете заявку автору или отклоняете её."
        field.required = required
        field.error_messages["required"] = "Напишите комментарий для автора: без него заявку нельзя вернуть или отклонить."

