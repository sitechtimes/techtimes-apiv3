import logging
from datetime import timedelta
from typing import Any, cast

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.core.mail import send_mail
from django.http import HttpRequest
from django.middleware.csrf import get_token
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.decorators import method_decorator
from django.utils.html import strip_tags
from django.views.decorators.csrf import csrf_protect
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import Serializer
from rest_framework.throttling import ScopedRateThrottle

from .models import User
from .serializers import SignInSerializer, SignUpSerializer, UserSerializer
from .verification import make_token, read_token

logger = logging.getLogger(__name__)

EMAIL_COOLDOWN = 60  # seconds


# helper function to send email
def _send_verification_email(user: User) -> None:
    token = make_token(user)
    user.verification_code = token
    user.verification_sent_at = timezone.now()
    user.save(update_fields=["verification_code", "verification_sent_at"])

    link = f"{settings.SITE_URL}/auth/verify/{token}/"
    html = (
        "Hello there, click the following link to verify your email: "
        f'<a href="{link}">Verify Email</a>'
    )
    send_mail(
        subject="TechTimes Email confirmation",
        message=strip_tags(html),
        from_email=None,  # DEFAULT_FROM_EMAIL
        recipient_list=[user.email],
        html_message=html,
    )


@method_decorator(csrf_protect, name="dispatch")
class AuthViewSet(viewsets.GenericViewSet):
    queryset = User.objects.all()
    serializer_class = Serializer
    permission_classes = [
        AllowAny
    ]  # public by default; protected actions override below
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "auth"

    def get_serializer_class(self):
        if self.action == "signup":
            return SignUpSerializer
        if self.action == "signin":
            return SignInSerializer
        return Serializer

    # prevents csrf attacks
    @action(detail=False, methods=["get"])
    def csrf(self, request: Request) -> Response:
        # sets the csrftoken cookie; the frontend sends its value back as X-CSRFToken as a header
        return Response({"csrfToken": get_token(cast(HttpRequest, request))})

    @action(detail=False, methods=["post"])
    def signup(self, request: Request) -> Response:
        # unverified accounts older than 30 minutes are cleaned up when someone signs up
        # TODO: add a cron job to do this automatically
        User.objects.filter(
            verified=False, date_joined__lt=timezone.now() - timedelta(minutes=30)
        ).delete()

        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            errors = cast(dict[str, Any], serializer.errors)
            if any(e.code == "unique" for e in errors.get("email", [])):
                return Response({"message": "error"}, status=status.HTTP_409_CONFLICT)
            return Response(errors, status=status.HTTP_400_BAD_REQUEST)

        user = serializer.save()

        try:
            _send_verification_email(user)
            sent = True
        except Exception:
            logger.exception("verification email failed")
            sent = False  # the user can retry through send-verification
        # sends a error or sucess code if it works
        return Response({"status": sent},status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"])
    def signin(self, request: Request) -> Response:
        serializer = self.get_serializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"message": "Invalid credentials"}, status=status.HTTP_401_UNAUTHORIZED
            )

        # kwarg is named username, but Django maps it to USERNAME_FIELD (email);
        # it also rejects inactive users
        user = authenticate(
            request,
            username=serializer.validated_data["email"],
            password=serializer.validated_data["password"],
        )
        # checks if user exists, and is even a user, and is verified
        if user is None:
            return Response({"message": "error"}, status=status.HTTP_401_UNAUTHORIZED)
        if not isinstance(user, User):
            return Response({"message": "error"}, status=status.HTTP_401_UNAUTHORIZED)
        if not user.verified:
            return Response({"message": "error"}, status=status.HTTP_403_FORBIDDEN)
        login(request, user)
        return Response({"user": UserSerializer(user).data,
                         "csrfToken": get_token(cast(HttpRequest, request))
                         })

    @action(detail=False, methods=["post"], permission_classes=[IsAuthenticated])
    def signout(self, request: Request) -> Response:
        logout(
            cast(HttpRequest, request)
        )  # deletes the session row and clears the cookie
        return Response(status=status.HTTP_204_NO_CONTENT)

    # returns who the user is so when changing perms on a account
    # would update quicker compared to a jwt
    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated])
    def me(self, request: Request) -> Response:
        return Response(UserSerializer(request.user).data)

    @action(
        detail=False,
        methods=["post"],
        url_path="send-verification",
        permission_classes=[AllowAny],
    )

    # Intial account creation
    def send_verification(self, request: Request) -> Response:
        # checks if request is valid and user is valid
        if not isinstance(request.data, dict):
            return Response(status=status.HTTP_400_BAD_REQUEST)
        email = request.data.get("email")
        if not isinstance(email, str) or not email.strip():
            return Response(status=status.HTTP_400_BAD_REQUEST)
        user = User.objects.filter(email__iexact=email.strip()).first()
        if user is None:
            return Response(status=status.HTTP_400_BAD_REQUEST)

        # if user is none or verified return ok
        if user.verified or user is None:
            return Response(status=status.HTTP_200_OK)
        # return bad request if no email
        if not isinstance(user.email, str) or not user.email.strip():
            return Response(
                {"message": "email is required"}, status=status.HTTP_400_BAD_REQUEST
            )
        # sends a verification email and checks if it on cool down
        sent = user.verification_sent_at
        if sent and (timezone.now() - sent).total_seconds() < EMAIL_COOLDOWN:
            retry_at = int(
                (sent + timedelta(seconds=EMAIL_COOLDOWN)).timestamp() * 1000
            )
            return Response(
                {"message": "email machine on cooldown", "time": retry_at},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        # otherwise try to send the email
        # with a token in the link
        try:
            _send_verification_email(user)
        except Exception:
            logger.exception("verification email failed")
            return Response(
                {"message": "failed to send email"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        # return ok
        return Response(status=status.HTTP_200_OK)

    # when the link is clicked it verfies the token in the link and sets the account to be verified
    @action(detail=False, methods=["get"], url_path=r"verify/(?P<token>[^/]+)")
    def verify(self, request: Request, token: str) -> Response:
        invalid = Response(
            {"message": "invalid or expired link"}, status=status.HTTP_400_BAD_REQUEST
        )

        uid = read_token(token)
        user = User.objects.filter(pk=uid).first() if uid is not None else None
        if user is None:
            return invalid
        if user.verified:
            return Response({"message": "verified"})
        # must match the latest link sent, which also makes links single-use
        if not user.verification_code or not constant_time_compare(
            user.verification_code, token
        ):
            return invalid

        user.verified = True
        user.verification_code = None
        user.save(update_fields=["verified", "verification_code"])
        return Response({"message": "verified"})
