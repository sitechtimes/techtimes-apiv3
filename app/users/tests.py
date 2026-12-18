from datetime import timedelta
from unittest.mock import patch

from django.test import Client
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from users.models import User


class FullAuthFlowTests(APITestCase):
    def setUp(self):
        # auth paths
        self.signup_url = reverse("auth-signup")
        self.send_verification_url = reverse("auth-send-verification")
        self.csrf_url = reverse("auth-csrf")
        self.login_url = reverse("auth-signin")
        self.username = "ale2x"
        self.email = "al2ex@nycstudents.net"
        self.password = "StrongPass123!"

    # provides a fake function and fake email function
    # we wouldn't want to send emails during testing now do we?
    @patch("users.views._send_verification_email")
    def testCompleteAuthLifecycle(self, mock_send_email):
        # fake data for when sending a verification email
        # instead of generating from the function
        def fake_send_email(user):
            user.verification_code = "real-signed-token-123"
            user.verification_sent_at = timezone.now()
            user.save(update_fields=["verification_code", "verification_sent_at"])

        mock_send_email.side_effect = fake_send_email
        # grab csrf token and attach it
        self.client = APIClient(enforce_csrf_checks=True)
        csrf_res = self.client.get(self.csrf_url)
        self.assertEqual(csrf_res.status_code, status.HTTP_200_OK)
        self.client.credentials(HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value)
        # signup
        signUpRes = self.client.post(
            self.signup_url,
            {
                "username": self.username,
                "email": self.email,
                "password": self.password,
            },
            format="json",
        )
        self.assertEqual(signUpRes.status_code, status.HTTP_201_CREATED, signUpRes.data)
        user = User.objects.get(email=self.email)
        self.assertFalse(user.verified)
        self.assertEqual(mock_send_email.call_count, 1)

        # check the cooldown of the email sending
        cooldownRes = self.client.post(
            self.send_verification_url,
            {"email": self.email},
            format="json",
        )
        self.assertEqual(cooldownRes.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

        # after testing advance past cooldown and resend verification email
        user.verification_sent_at = timezone.now() - timedelta(hours=2)
        user.save(update_fields=["verification_sent_at"])

        resendRes = self.client.post(
            self.send_verification_url,
            {
                "email": self.email,
            },
            format="json",
        )
        self.assertEqual(resendRes.status_code, status.HTTP_200_OK)
        self.assertEqual(mock_send_email.call_count, 2)
        # "click" the link
        user.refresh_from_db()
        with patch("users.views.read_token", return_value=user.pk):
            verify_url = reverse(
                "auth-verify", kwargs={"token": user.verification_code}
            )
            verify_res = self.client.get(verify_url)

        self.assertEqual(verify_res.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.verified)
        self.assertIsNone(user.verification_code)

        # grab csrf token and log in
        csrfClient = Client(enforce_csrf_checks=True)
        csrfRes = csrfClient.get(self.csrf_url)
        self.assertEqual(csrfRes.status_code, status.HTTP_200_OK)
        csrf_token = csrfClient.cookies["csrftoken"].value

        login_res = csrfClient.post(
            self.login_url,
            {"email": self.email, "password": self.password},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertIn("sessionid", csrfClient.cookies)

    # check if sending email would return error if failed
    @patch(
        "users.views._send_verification_email", side_effect=RuntimeError("SMTP error")
    )
    def test_send_verification_returns_500_on_email_failure(self, mock_send_email):
        User.objects.create_user(
            username=self.username,
            email=self.email,
            password=self.password,
            verified=False,
        )

        res = self.client.post(
            self.send_verification_url, {"email": self.email}, format="json"
        )
        self.assertEqual(res.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertEqual(res.data, {"message": "failed to send email"})

    # checks if function is going to reject a used token
    def testReusingUsedVerificationToken(self):
        user = User.objects.create_user(
            username=self.username,
            email=self.email,
            password=self.password,
            verified=False,
        )
        user.verification_code = "active-token"
        user.save(update_fields=["verification_code"])

        with patch("users.views.read_token", return_value=user.pk):
            bad_url = reverse("auth-verify", kwargs={"token": "wrong-token"})
            res = self.client.get(bad_url)

        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        user.refresh_from_db()
        self.assertFalse(user.verified)

    # tests if login fails without csrf
    def testLoginFailsWithoutCsrf(self):
        User.objects.create_user(
            username=self.username,
            email=self.email,
            password=self.password,
            verified=True,
        )
        # enforces CsrfViewMiddleware
        csrf_client = Client(enforce_csrf_checks=True)

        res = csrf_client.post(
            self.login_url,
            {"email": self.email, "password": self.password},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, status.HTTP_403_FORBIDDEN)
    
    def testUnverifiedUserCannotLogin(self):
        User.objects.create_user(
            username=self.username,
            email=self.email,
            password=self.password,
            verified=False,
        )
        csrf_client = Client(enforce_csrf_checks=True)
        
        csrf_client.get(self.csrf_url)
        csrf_token = csrf_client.cookies["csrftoken"].value

        res = csrf_client.post(
            self.login_url,
            {"email": self.email, "password": self.password},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertIn(
            res.status_code, [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN]
        )
