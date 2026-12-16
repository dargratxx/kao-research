from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import User


@override_settings(LOGIN_MAX_ATTEMPTS=5, LOGIN_MAX_ATTEMPTS_PER_IP=20, LOGIN_LOCKOUT_SECONDS=900)
class LoginLockoutTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("author", password="correct-pass-123")
        self.other = User.objects.create_user("other", password="other-pass-123")

    def login(self, username, password, ip="10.0.0.1"):
        return self.client.post(reverse("login"), {"username": username, "password": password}, REMOTE_ADDR=ip)

    def test_correct_password_logs_in(self):
        response = self.login("author", "correct-pass-123")
        self.assertEqual(response.status_code, 302)

    def test_account_is_locked_after_five_wrong_passwords(self):
        for _ in range(5):
            self.assertEqual(self.login("author", "wrong").status_code, 200)
        response = self.login("author", "correct-pass-123")
        self.assertEqual(response.status_code, 429)
        self.assertContains(response, "Слишком много неудачных попыток", status_code=429)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lock_does_not_depend_on_letter_case_or_ip(self):
        for i in range(5):
            self.login("AUTHOR", "wrong", ip=f"10.0.0.{i}")
        self.assertEqual(self.login("author", "correct-pass-123", ip="10.9.9.9").status_code, 429)

    def test_other_users_are_not_affected(self):
        for _ in range(5):
            self.login("author", "wrong")
        self.assertEqual(self.login("other", "other-pass-123", ip="10.0.0.2").status_code, 302)

    def test_one_ip_cannot_try_many_accounts(self):
        for i in range(20):
            self.login(f"user{i}", "wrong", ip="10.1.1.1")
        self.assertEqual(self.login("other", "other-pass-123", ip="10.1.1.1").status_code, 429)

    def test_successful_login_resets_counter(self):
        for _ in range(4):
            self.login("author", "wrong")
        self.login("author", "correct-pass-123")
        self.client.logout()
        for _ in range(4):
            self.login("author", "wrong")
        self.assertEqual(self.login("author", "correct-pass-123").status_code, 302)

    def test_lock_expires(self):
        for _ in range(5):
            self.login("author", "wrong")
        cache.clear()
        self.assertEqual(self.login("author", "correct-pass-123").status_code, 302)

    @override_settings(TRUST_X_FORWARDED_FOR=True)
    def test_behind_nginx_each_visitor_has_own_counter(self):
        def via_nginx(username, password, visitor, spoofed=""):
            forwarded = f"{spoofed}, {visitor}" if spoofed else visitor
            return self.client.post(reverse("login"), {"username": username, "password": password},
                                    REMOTE_ADDR="127.0.0.1", HTTP_X_FORWARDED_FOR=forwarded)

        for i in range(20):
            via_nginx(f"user{i}", "wrong", visitor="203.0.113.5", spoofed=f"1.1.1.{i}")
        self.assertEqual(via_nginx("other", "other-pass-123", visitor="203.0.113.5").status_code, 429)
        self.assertEqual(via_nginx("other", "other-pass-123", visitor="198.51.100.7").status_code, 302)

    def test_external_redirect_after_login_is_ignored(self):
        response = self.client.post(
            reverse("login") + "?next=https://evil.example/phish",
            {"username": "author", "password": "correct-pass-123"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(response.url.startswith("http"))


@override_settings(REGISTRATION_MAX_PER_IP=3)
class RegistrationTests(TestCase):
    def setUp(self):
        cache.clear()

    def register(self, username, email, ip="10.0.0.1", **extra):
        data = {
            "username": username, "email": email, "password1": "Strong-pass-2026",
            "password2": "Strong-pass-2026", **extra,
        }
        return self.client.post(reverse("register"), data, REMOTE_ADDR=ip)

    def test_new_user_is_always_author(self):
        self.register("newbie", "newbie@example.kg", role="admin", is_staff="on", is_superuser="on")
        user = User.objects.get(username="newbie")
        self.assertEqual((user.role, user.is_staff, user.is_superuser), (User.Role.AUTHOR, False, False))

    def test_email_is_required(self):
        response = self.register("newbie", "")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_email_must_be_unique(self):
        self.register("first", "Same@Example.kg")
        response = self.register("second", "same@example.kg")
        self.assertContains(response, "уже зарегистрирован")
        self.assertFalse(User.objects.filter(username="second").exists())

    def test_short_password_is_rejected(self):
        response = self.client.post(reverse("register"), {
            "username": "newbie", "email": "n@example.kg", "password1": "Ab1!xyz", "password2": "Ab1!xyz",
        })
        self.assertContains(response, "at least 10")
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_mass_registration_from_one_ip_is_limited(self):
        for i in range(3):
            self.register(f"user{i}", f"user{i}@example.kg")
            self.client.logout()
        response = self.register("user3", "user3@example.kg")
        self.assertEqual(response.status_code, 429)
        self.assertFalse(User.objects.filter(username="user3").exists())
        self.assertEqual(self.register("user4", "user4@example.kg", ip="10.0.0.2").status_code, 302)


@override_settings(LOGIN_MAX_ATTEMPTS=5, LOGIN_MAX_ATTEMPTS_PER_IP=20, LOGIN_LOCKOUT_SECONDS=900)
class AdminLoginLockoutTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_superuser("root", password="root-pass-123")
        self.url = reverse("admin:login")

    def login(self, password, ip="10.0.0.1"):
        return self.client.post(self.url, {"username": "root", "password": password}, REMOTE_ADDR=ip)

    def test_admin_login_is_locked_after_failures(self):
        for _ in range(5):
            self.login("wrong")
        response = self.login("root-pass-123", ip="10.9.9.9")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Слишком много неудачных попыток")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_admin_and_site_login_share_counter(self):
        for _ in range(5):
            self.client.post(reverse("login"), {"username": "root", "password": "wrong"})
        self.assertContains(self.login("root-pass-123"), "Слишком много неудачных попыток")

    def test_admin_login_works_before_limit(self):
        for _ in range(4):
            self.login("wrong")
        self.assertEqual(self.login("root-pass-123").status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)
