"""
Phase 2 tests: login, logout, throttling, password change, first-login
password change and forgotten-password reset (FR-1.1 to FR-1.8).
"""
import re

from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from accounts import services
from accounts.models import Role

from .helpers import PASSWORD, make_employee, make_hr, make_super_admin


class LoginTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_employee("asha")

    def test_login_page_renders(self):
        """GET /accounts/login/ → 200 with a CSRF-protected form."""
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_login_with_username_succeeds(self):
        """Valid username + password → redirect to dashboard and user is logged in."""
        response = self.client.post(reverse("accounts:login"), {"username": "asha", "password": PASSWORD})
        self.assertRedirects(response, reverse("dashboard:home"), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    def test_login_with_email_case_insensitive_succeeds(self):
        """Email in any letter case works as the login identifier."""
        response = self.client.post(reverse("accounts:login"), {"username": "ASHA@example.com", "password": PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    def test_wrong_password_is_rejected(self):
        """Wrong password → form shown again with an error; no session created."""
        response = self.client.post(reverse("accounts:login"), {"username": "asha", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unknown_user_is_rejected_with_same_message(self):
        """Unknown username gets the same message as a wrong password (no account discovery)."""
        response = self.client.post(reverse("accounts:login"), {"username": "nobody", "password": "x"})
        self.assertContains(response, "Please enter a correct")

    def test_inactive_user_cannot_log_in(self):
        """Deactivated account → login refused."""
        self.user.is_active = False
        self.user.save()
        self.client.post(reverse("accounts:login"), {"username": "asha", "password": PASSWORD})
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_lockout_after_repeated_failures(self):
        """After 5 failed attempts even the correct password is refused for 15 minutes."""
        for _ in range(services.MAX_FAILED_LOGINS):
            self.client.post(reverse("accounts:login"), {"username": "asha", "password": "wrong"})
        response = self.client.post(reverse("accounts:login"), {"username": "asha", "password": PASSWORD})
        self.assertContains(response, "Too many failed attempts")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unavailable_cache_does_not_block_logins(self):
        """Found in Phase 10: a missing cache table made every login fail. Now the lockout is skipped and logged."""
        from unittest import mock

        from django.db import ProgrammingError

        broken = mock.patch.multiple("accounts.services.cache", get=mock.DEFAULT, add=mock.DEFAULT,
                                     delete=mock.DEFAULT)
        with broken as mocks, self.assertLogs("accounts.services", "ERROR"):
            for m in mocks.values():
                m.side_effect = ProgrammingError("Table 'django_cache' doesn't exist")
            self.client.post(reverse("accounts:login"), {"username": "asha", "password": "wrong"})
            response = self.client.post(reverse("accounts:login"), {"username": "asha", "password": PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    def test_successful_login_resets_failure_counter(self):
        """A successful login clears earlier failures."""
        for _ in range(services.MAX_FAILED_LOGINS - 1):
            self.client.post(reverse("accounts:login"), {"username": "asha", "password": "wrong"})
        self.client.post(reverse("accounts:login"), {"username": "asha", "password": PASSWORD})
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": "asha", "password": "wrong"})
        response = self.client.post(reverse("accounts:login"), {"username": "asha", "password": PASSWORD})
        self.assertEqual(response.status_code, 302)

    def test_logged_in_user_visiting_login_is_redirected(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 302)

    def test_next_parameter_is_respected(self):
        """Login keeps the page the user originally asked for."""
        target = reverse("accounts:profile")
        response = self.client.post(
            reverse("accounts:login") + f"?next={target}",
            {"username": "asha", "password": PASSWORD, "next": target},
        )
        self.assertRedirects(response, target, fetch_redirect_response=False)

    def test_external_next_is_ignored(self):
        """An off-site ?next= URL is ignored (open-redirect protection)."""
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "asha", "password": PASSWORD, "next": "https://evil.example.net/"},
        )
        self.assertEqual(response.url, reverse("dashboard:home"))


class LogoutTests(TestCase):
    def setUp(self):
        self.user = make_employee()
        self.client.force_login(self.user)

    def test_logout_via_post(self):
        """POST /accounts/logout/ → session ended, redirect to login."""
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_via_get_not_allowed(self):
        """GET logout is refused (405), so a malicious link cannot log users out."""
        response = self.client.get(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)


class PasswordChangeTests(TestCase):
    def setUp(self):
        self.user = make_employee()
        self.client.force_login(self.user)

    def test_change_password_success(self):
        """Correct old password + valid new password → changed, user stays logged in."""
        response = self.client.post(reverse("accounts:password_change"), {
            "old_password": PASSWORD, "new_password1": "N3w!Secure#Pass", "new_password2": "N3w!Secure#Pass",
        })
        self.assertRedirects(response, reverse("dashboard:home"), fetch_redirect_response=False)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("N3w!Secure#Pass"))
        self.assertIn("_auth_user_id", self.client.session)

    def test_wrong_old_password_rejected(self):
        response = self.client.post(reverse("accounts:password_change"), {
            "old_password": "wrong", "new_password1": "N3w!Secure#Pass", "new_password2": "N3w!Secure#Pass",
        })
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_weak_password_rejected(self):
        """Password validators reject short, common or all-numeric passwords."""
        for weak in ("short", "password123", "12345678901"):
            response = self.client.post(reverse("accounts:password_change"), {
                "old_password": PASSWORD, "new_password1": weak, "new_password2": weak,
            })
            self.assertEqual(response.status_code, 200, weak)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(PASSWORD))

    def test_mismatched_confirmation_rejected(self):
        response = self.client.post(reverse("accounts:password_change"), {
            "old_password": PASSWORD, "new_password1": "N3w!Secure#Pass", "new_password2": "Different#Pass9",
        })
        self.assertEqual(response.status_code, 200)

    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("accounts:password_change"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)


class FirstLoginPasswordChangeTests(TestCase):
    def setUp(self):
        self.user, self.temp_password = services.create_user_account(
            username="newhire", email="newhire@example.com",
            first_name="New", last_name="Hire", role=Role.EMPLOYEE,
        )
        self.client.force_login(self.user)

    def test_temporary_password_works_and_flag_is_set(self):
        self.assertTrue(self.user.must_change_password)
        self.assertTrue(self.user.check_password(self.temp_password))

    def test_other_pages_redirect_to_password_change(self):
        """Until a new password is set, every page redirects to the change form."""
        for url in (reverse("dashboard:home"), reverse("accounts:profile")):
            response = self.client.get(url)
            self.assertRedirects(response, reverse("accounts:password_change"), fetch_redirect_response=False)

    def test_logout_still_allowed(self):
        response = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(response, reverse("accounts:login"))

    def test_changing_password_clears_flag(self):
        self.client.post(reverse("accounts:password_change"), {
            "old_password": self.temp_password,
            "new_password1": "My0wn!Password", "new_password2": "My0wn!Password",
        })
        self.user.refresh_from_db()
        self.assertFalse(self.user.must_change_password)
        response = self.client.get(reverse("accounts:profile"))
        self.assertEqual(response.status_code, 200)


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = make_employee("ravi")

    def test_reset_email_sent_for_known_address(self):
        """Known email → one email containing a reset link."""
        response = self.client.post(reverse("accounts:password_reset"), {"email": "ravi@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("/accounts/password/reset/", mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].to, ["ravi@example.com"])

    def test_unknown_address_shows_same_page_but_sends_nothing(self):
        """Unknown email → same 'check your email' page, no email (no account discovery)."""
        response = self.client.post(reverse("accounts:password_reset"), {"email": "ghost@example.com"})
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_no_email_for_inactive_account(self):
        self.user.is_active = False
        self.user.save()
        self.client.post(reverse("accounts:password_reset"), {"email": "ravi@example.com"})
        self.assertEqual(len(mail.outbox), 0)

    def test_full_reset_flow(self):
        """Follow the emailed link, set a new password, log in with it."""
        self.client.post(reverse("accounts:password_reset"), {"email": "ravi@example.com"})
        link = re.search(r"https?://[^/]+(/accounts/password/reset/[^\s]+)", mail.outbox[0].body).group(1)
        response = self.client.get(link, follow=True)  # Django swaps the token for a session value
        self.assertContains(response, "Set a new password")
        form_url = response.redirect_chain[-1][0]
        response = self.client.post(form_url, {
            "new_password1": "Reset!Pass2026", "new_password2": "Reset!Pass2026",
        })
        self.assertRedirects(response, reverse("accounts:password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Reset!Pass2026"))

    def test_invalid_token_is_rejected(self):
        response = self.client.get("/accounts/password/reset/MQ/invalid-token/", follow=True)
        self.assertContains(response, "invalid or has expired")


class TemporaryPasswordGeneratorTests(TestCase):
    def test_generated_passwords_are_strong_and_unique(self):
        passwords = {services.generate_temporary_password() for _ in range(50)}
        self.assertEqual(len(passwords), 50)
        for password in passwords:
            self.assertEqual(len(password), services.TEMP_PASSWORD_LENGTH)
            self.assertTrue(any(c.isupper() for c in password))
            self.assertTrue(any(c.islower() for c in password))
            self.assertTrue(any(c.isdigit() for c in password))

    def test_user_cannot_deactivate_self(self):
        admin = make_super_admin()
        with self.assertRaises(ValueError):
            services.set_account_active(admin, False, admin)

    def test_create_account_rejects_unknown_role(self):
        with self.assertRaises(ValueError):
            services.create_user_account(
                username="x", email="x@example.com", first_name="X", last_name="Y", role="CEO",
            )

    def test_hr_helper_role(self):
        self.assertEqual(make_hr().role, Role.HR_ADMIN)
