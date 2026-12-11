import io
import shutil
import tempfile
import zipfile
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils.timezone import localtime

from accounts.models import User

from .docx import NotDocx, count_pages
from .models import Payment, Submission
from .payments import Invoice, PaymentProvider

S = Submission.Status
TEMP_MEDIA = tempfile.mkdtemp()


def make_docx(pages=9, name="a.docx"):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<w:document/>")
        if pages is not None:
            archive.writestr("docProps/app.xml", (
                '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
                f"<Pages>{pages}</Pages></Properties>"
            ))
    return SimpleUploadedFile(name, buffer.getvalue())


class CountPagesTests(TestCase):
    def test_reads_pages(self):
        self.assertEqual(count_pages(make_docx(9)), 9)

    def test_no_pages_in_file(self):
        self.assertIsNone(count_pages(make_docx(None)))

    def test_not_docx(self):
        with self.assertRaises(NotDocx):
            count_pages(SimpleUploadedFile("a.docx", b"not a zip"))


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class SubmissionCycleTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)

    def setUp(self):
        def make(name, role):
            return User.objects.create_user(name, password="pass12345", role=role)

        self.author = make("author", User.Role.AUTHOR)
        self.secretary = make("secretary", User.Role.EXECUTIVE_SECRETARY)
        self.chief = make("chief", User.Role.CHIEF_EDITOR)
        self.reviewer = make("reviewer", User.Role.REVIEWER)
        self.other_reviewer = make("reviewer2", User.Role.REVIEWER)
        self.editor = make("editor", User.Role.EDITOR)

    def form_data(self, pages=9, **extra):
        data = {
            "title": "Статья", "abstract": "Аннотация", "keywords": "наука",
            "languages": ["ru"], "file": make_docx(pages), "action": "send",
        }
        data.update(extra)
        return data

    def send_new(self, **extra):
        self.client.force_login(self.author)
        return self.client.post(reverse("submit"), self.form_data(**extra))

    def press(self, user, submission, action, **fields):
        self.client.force_login(user)
        self.client.post(reverse("editor_review", args=[submission.pk]), {"action": action, **fields})
        submission.refresh_from_db()

    def queue(self, user):
        self.client.force_login(user)
        return list(self.client.get(reverse("editor_queue")).context["submissions"])



    def test_pages_outside_8_to_10_are_not_sent(self):
        for pages in (7, 11):
            response = self.send_new(pages=pages)
            self.assertContains(response, f"В файле {pages} стр.")
        self.assertFalse(Submission.objects.exists())

    def test_pages_typed_by_author_are_ignored(self):
        self.client.force_login(self.author)
        self.client.post(reverse("submit"), {**self.form_data(pages=7), "pages": 9})
        self.assertFalse(Submission.objects.exists())

    def test_pages_are_taken_from_file(self):
        self.send_new(pages=9)
        self.assertEqual(Submission.objects.get().pages, 9)

    def test_file_without_pages_is_sent_for_secretary(self):
        self.send_new(pages=None)
        s = Submission.objects.get()
        self.assertEqual((s.status, s.pages), (S.SECRETARY_CHECK, None))

    def test_broken_file_is_not_accepted(self):
        response = self.send_new(file=SimpleUploadedFile("a.docx", b"not a zip"))
        self.assertContains(response, "Файл повреждён")
        self.assertFalse(Submission.objects.exists())

    def test_edit_without_new_file_keeps_pages(self):
        self.send_new(pages=10, action="draft")
        s = Submission.objects.get()
        self.client.post(reverse("submission_edit", args=[s.pk]), self.form_data(file=""))
        s.refresh_from_db()
        self.assertEqual((s.status, s.pages), (S.SECRETARY_CHECK, 10))

    def test_new_file_on_edit_is_checked(self):
        self.send_new(pages=9, action="draft")
        s = Submission.objects.get()
        response = self.client.post(reverse("submission_edit", args=[s.pk]), self.form_data(pages=12))
        self.assertContains(response, "В файле 12 стр.")
        s.refresh_from_db()
        self.assertEqual((s.status, s.pages), (S.DRAFT, 9))

    def test_pages_8_and_10_are_sent(self):
        for pages in (8, 10):
            self.send_new(pages=pages)
        self.assertEqual(Submission.objects.filter(status=S.SECRETARY_CHECK).count(), 2)

    def test_draft_can_be_saved_with_any_pages(self):
        self.send_new(pages=3, action="draft")
        self.assertEqual(Submission.objects.get().status, S.DRAFT)


    def test_full_cycle(self):
        self.send_new()
        s = Submission.objects.get()
        self.assertEqual(s.status, S.SECRETARY_CHECK)
        self.assertEqual(self.queue(self.secretary), [s])
        self.assertEqual(self.queue(self.chief), [])

        self.press(self.secretary, s, "accept")
        self.assertEqual(s.status, S.ANTIPLAGIARISM)

        self.press(self.secretary, s, "accept")
        self.assertEqual(s.status, S.ANTIPLAGIARISM)
        self.press(self.secretary, s, "accept", originality=87)
        self.assertEqual((s.status, s.originality), (S.REVIEWER_ASSIGNMENT, 87))

        self.press(self.chief, s, "accept", reviewer=self.reviewer.pk)
        self.assertEqual((s.status, s.reviewer), (S.PEER_REVIEW, self.reviewer))
        self.assertEqual(self.queue(self.reviewer), [s])
        self.assertEqual(self.queue(self.other_reviewer), [])

        self.press(self.reviewer, s, "revision", text="Уточните выводы.")
        self.assertEqual(s.status, S.REVISION)

        self.client.force_login(self.author)
        self.client.post(reverse("submission_edit", args=[s.pk]), self.form_data(file=""))
        s.refresh_from_db()
        self.assertEqual(s.status, S.REVISION_CHECK)

        self.press(self.secretary, s, "accept")
        self.assertEqual(s.status, S.EDITING)
        self.press(self.editor, s, "accept")
        self.assertEqual(s.status, S.FINAL_CHECK)
        self.press(self.secretary, s, "accept")
        self.assertEqual(s.status, S.CHIEF_APPROVAL)
        self.press(self.chief, s, "accept", price="5000")
        self.assertEqual(s.status, S.AWAITING_PAYMENT)

        self.client.force_login(self.author)
        self.client.post(reverse("submission_pay", args=[s.pk]))
        s.refresh_from_db()
        self.assertEqual(s.status, S.PAID)
        self.assertIn(s, self.queue(self.secretary))
        self.press(self.secretary, s, "publish")
        self.assertEqual(s.status, S.PUBLISHED)

    def act(self, user, submission, action, **fields):
        self.client.force_login(user)
        url = reverse("editor_review", args=[submission.pk])
        return self.client.post(url, {"action": action, **fields}, follow=True)

    def test_secretary_stays_on_page_when_next_step_is_his(self):
        self.send_new()
        s = Submission.objects.get()
        response = self.act(self.secretary, s, "accept")
        self.assertRedirects(response, reverse("editor_review", args=[s.pk]))
        self.assertContains(response, "Дальше: введите процент оригинальности.")

    def test_goes_to_queue_when_next_step_is_someone_else(self):
        self.send_new()
        s = Submission.objects.get()
        Submission.objects.filter(pk=s.pk).update(status=S.ANTIPLAGIARISM)
        response = self.act(self.secretary, s, "accept", originality=90)
        self.assertRedirects(response, reverse("editor_queue"))
        self.assertNotContains(response, "Дальше:")

    def test_secretary_returns_on_first_check_and_it_comes_back_to_first_check(self):
        self.send_new()
        s = Submission.objects.get()
        self.press(self.secretary, s, "revision", text="Исправьте.")
        self.assertEqual(s.status, S.REVISION)
        self.client.force_login(self.author)
        self.client.post(reverse("submission_edit", args=[s.pk]), self.form_data(file=""))
        s.refresh_from_db()
        self.assertEqual(s.status, S.SECRETARY_CHECK)

    def test_secretary_can_return_revision_again(self):
        self.send_new()
        s = Submission.objects.get()
        Submission.objects.filter(pk=s.pk).update(status=S.REVISION_CHECK, reviewer=self.reviewer)
        self.press(self.secretary, s, "revision", text="Исправьте.")
        self.assertEqual(s.status, S.REVISION)

    def test_wrong_role_cannot_move_submission(self):
        self.send_new()
        s = Submission.objects.get()
        for user in (self.chief, self.editor, self.reviewer):
            self.press(user, s, "accept")
            self.assertEqual(s.status, S.SECRETARY_CHECK)

    def test_other_reviewer_cannot_open_submission(self):
        self.send_new()
        s = Submission.objects.get()
        Submission.objects.filter(pk=s.pk).update(status=S.PEER_REVIEW, reviewer=self.reviewer)
        self.client.force_login(self.other_reviewer)
        response = self.client.get(reverse("editor_review", args=[s.pk]))
        self.assertEqual(response.status_code, 404)

    def test_pages_problem_mark(self):
        self.send_new(pages=9)
        s = Submission.objects.get()
        url = reverse("editor_review", args=[s.pk])
        cases = [(7, "меньше 8"), (11, "больше 10"), (None, "не определено"), (9, None)]
        for pages, text in cases:
            Submission.objects.filter(pk=s.pk).update(pages=pages)
            for user in (self.secretary, self.chief):
                self.client.force_login(user)
                response = self.client.get(url)
                if text:
                    self.assertContains(response, text)
                else:
                    self.assertNotContains(response, "color:#c0392b")

    def test_editor_does_not_see_pages_mark(self):
        self.send_new(pages=9)
        s = Submission.objects.get()
        Submission.objects.filter(pk=s.pk).update(pages=7, status=S.EDITING)
        self.client.force_login(self.editor)
        response = self.client.get(reverse("editor_review", args=[s.pk]))
        self.assertNotContains(response, "меньше 8")

    def put(self, status, **fields):
        self.send_new()
        s = Submission.objects.get()
        Submission.objects.filter(pk=s.pk).update(status=status, **fields)
        s.refresh_from_db()
        return s

    def test_return_and_reject_need_comment(self):
        cases = [
            (S.SECRETARY_CHECK, self.secretary, "revision"),
            (S.SECRETARY_CHECK, self.secretary, "reject"),
            (S.REVISION_CHECK, self.secretary, "revision"),
            (S.PEER_REVIEW, self.reviewer, "revision"),
            (S.CHIEF_APPROVAL, self.chief, "revision"),
            (S.CHIEF_APPROVAL, self.chief, "reject"),
        ]
        for status, user, action in cases:
            with self.subTest(status=status, action=action):
                Submission.objects.all().delete()
                s = self.put(status, reviewer=self.reviewer)
                response = self.act(user, s, action, text="   ")
                self.assertContains(response, "Напишите комментарий для автора")
                s.refresh_from_db()
                self.assertEqual(s.status, status)
                self.assertFalse(s.comments.exists())

    def test_accept_does_not_need_comment(self):
        s = self.put(S.SECRETARY_CHECK)
        self.press(self.secretary, s, "accept")
        self.assertEqual(s.status, S.ANTIPLAGIARISM)

    def test_author_sees_comment_with_role_and_date(self):
        s = self.put(S.SECRETARY_CHECK)
        self.press(self.secretary, s, "revision", text="Добавьте УДК.")
        comment = s.comments.get()
        self.assertEqual((comment.role, comment.author), (User.Role.EXECUTIVE_SECRETARY, self.secretary))
        self.client.force_login(self.author)
        response = self.client.get(reverse("submission_detail", args=[s.pk]))
        self.assertContains(response, "Ответственный секретарь")
        self.assertContains(response, "Добавьте УДК.")
        self.assertContains(response, localtime(comment.created_at).strftime("%d.%m.%Y %H:%M"))

    def test_reviewer_comment_is_scientific_and_anonymous(self):
        self.reviewer.first_name, self.reviewer.last_name = "Иван", "Рецензентов"
        self.reviewer.save()
        s = self.put(S.PEER_REVIEW, reviewer=self.reviewer)
        self.client.force_login(self.reviewer)
        page = self.client.get(reverse("editor_review", args=[s.pk]))
        self.assertContains(page, "Научный комментарий для автора")
        self.press(self.reviewer, s, "revision", text="Нет обзора литературы.")
        self.client.force_login(self.author)
        response = self.client.get(reverse("submission_detail", args=[s.pk]))
        self.assertContains(response, "Рецензент · научный комментарий")
        self.assertContains(response, "Нет обзора литературы.")
        self.assertNotContains(response, "Рецензентов")

    def test_chief_returns_to_author_and_it_goes_to_revision_check(self):
        s = self.put(S.CHIEF_APPROVAL, reviewer=self.reviewer)
        self.press(self.chief, s, "revision", text="Сократите введение.")
        self.assertEqual(s.status, S.REVISION)
        self.client.force_login(self.author)
        self.client.post(reverse("submission_edit", args=[s.pk]), self.form_data(file=""))
        s.refresh_from_db()
        self.assertEqual(s.status, S.REVISION_CHECK)

    def test_author_cannot_open_queue(self):
        self.client.force_login(self.author)
        self.assertEqual(self.client.get(reverse("editor_queue")).status_code, 403)

    def test_reject_by_secretary_and_chief(self):
        self.send_new()
        s = Submission.objects.get()
        self.press(self.secretary, s, "reject", text="Не по теме.")
        self.assertEqual(s.status, S.REJECTED)

        Submission.objects.filter(pk=s.pk).update(status=S.CHIEF_APPROVAL)
        self.press(self.chief, s, "reject", text="Не утверждаю.")
        self.assertEqual(s.status, S.REJECTED)


class NeverPaidProvider(PaymentProvider):
    name = "never"

    def start(self, payment):
        return Invoice(external_id="X", qr_text="")

    def is_paid(self, payment):
        return False


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class PaymentRulesTests(TestCase):
    def setUp(self):
        def make(name, role):
            return User.objects.create_user(name, password="pass12345", role=role)

        self.author = make("author", User.Role.AUTHOR)
        self.other_author = make("other", User.Role.AUTHOR)
        self.secretary = make("secretary", User.Role.EXECUTIVE_SECRETARY)
        self.chief = make("chief", User.Role.CHIEF_EDITOR)
        self.submission = Submission.objects.create(
            author=self.author, title="Статья", abstract="А", keywords="к", languages="ru",
            file=make_docx(9), pages=9, status=S.CHIEF_APPROVAL,
        )
        self.pay_url = reverse("submission_pay", args=[self.submission.pk])

    def approve(self, price):
        self.client.force_login(self.chief)
        self.client.post(reverse("editor_review", args=[self.submission.pk]), {"action": "accept", "price": price})
        self.submission.refresh_from_db()

    def test_cannot_approve_without_correct_price(self):
        for price in ("", "0", "-100", "abc"):
            with self.subTest(price=price):
                self.approve(price)
                self.assertEqual(self.submission.status, S.CHIEF_APPROVAL)
                self.assertIsNone(self.submission.price)

    def test_approve_with_price(self):
        self.approve("4500.50")
        self.assertEqual((self.submission.status, self.submission.price), (S.AWAITING_PAYMENT, Decimal("4500.50")))

    def test_browser_does_not_ask_price_for_return_and_reject(self):
        self.client.force_login(self.chief)
        html = self.client.get(reverse("editor_review", args=[self.submission.pk])).content.decode()
        buttons = {key: html.split(f'value="{key}"')[1].split(">")[0] for key in ("accept", "revision", "reject")}
        self.assertNotIn("formnovalidate", buttons["accept"])
        self.assertIn("formnovalidate", buttons["revision"])
        self.assertIn("formnovalidate", buttons["reject"])

    def test_approve_after_failed_return_is_not_blocked_by_comment(self):
        self.client.force_login(self.chief)
        url = reverse("editor_review", args=[self.submission.pk])
        response = self.client.post(url, {"action": "revision", "text": ""})
        html = response.content.decode()
        textarea = html.split('name="text"')[1].split(">")[0]
        self.assertNotIn("required", textarea)
        self.approve("3000")
        self.assertEqual(self.submission.status, S.AWAITING_PAYMENT)

    def test_return_and_reject_do_not_need_price(self):
        self.client.force_login(self.chief)
        self.client.post(reverse("editor_review", args=[self.submission.pk]), {"action": "reject", "text": "Нет."})
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, S.REJECTED)

    def test_payment_amount_is_price_from_chief(self):
        self.approve("3000")
        self.client.force_login(self.author)
        response = self.client.get(self.pay_url + "?amount=1")
        self.assertContains(response, "3000 сом")
        self.client.post(self.pay_url, {"amount": "1"})
        payment = Payment.objects.get()
        self.assertEqual((payment.amount, payment.status), (Decimal("3000"), Payment.Status.PAID))

    def test_only_author_can_pay(self):
        self.approve("3000")
        for user in (self.other_author, self.secretary, self.chief):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(self.client.get(self.pay_url).status_code, 404)
                self.assertEqual(self.client.post(self.pay_url).status_code, 404)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, S.AWAITING_PAYMENT)
        self.assertFalse(Payment.objects.exists())

    def test_guest_is_sent_to_login(self):
        response = self.client.get(self.pay_url)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_cannot_pay_in_other_statuses(self):
        self.client.force_login(self.author)
        for status in (S.DRAFT, S.CHIEF_APPROVAL, S.REVISION, S.REJECTED, S.PUBLISHED):
            with self.subTest(status=status):
                Submission.objects.filter(pk=self.submission.pk).update(status=status, price=Decimal("3000"))
                self.client.post(self.pay_url)
                self.submission.refresh_from_db()
                self.assertEqual(self.submission.status, status)
        self.assertFalse(Payment.objects.exists())

    def test_author_sees_price_and_pay_button(self):
        self.approve("3000")
        self.client.force_login(self.author)
        response = self.client.get(reverse("submission_detail", args=[self.submission.pk]))
        self.assertContains(response, "3000 сом")
        self.assertContains(response, self.pay_url)

    def test_repeated_check_does_not_pay_twice(self):
        self.approve("3000")
        self.client.force_login(self.author)
        self.client.get(self.pay_url)
        self.client.get(self.pay_url)
        self.client.post(self.pay_url)
        self.client.post(self.pay_url)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(Payment.objects.get().status, Payment.Status.PAID)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, S.PAID)
        response = self.client.get(self.pay_url)
        self.assertContains(response, "Оплачено")

    @override_settings(PAYMENT_PROVIDER="journal.tests.NeverPaidProvider")
    def test_not_paid_by_provider_keeps_status(self):
        self.approve("3000")
        self.client.force_login(self.author)
        response = self.client.post(self.pay_url, follow=True)
        self.assertContains(response, "Оплата пока не поступила")
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, S.AWAITING_PAYMENT)
        self.assertEqual(Payment.objects.get().status, Payment.Status.PENDING)

    def test_secretary_publishes_after_payment(self):
        self.approve("3000")
        self.client.force_login(self.author)
        self.client.post(self.pay_url)
        self.client.force_login(self.secretary)
        self.client.post(reverse("editor_review", args=[self.submission.pk]), {"action": "publish"})
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, S.PUBLISHED)

