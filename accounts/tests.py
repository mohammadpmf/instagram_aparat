from io import BytesIO
from tempfile import TemporaryDirectory

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from rest_framework.test import APITestCase

from instagram.models import UserProfile

from .models import CustomUser


class RegisterTests(APITestCase):
    registration = {
        "username": "sample_author",
        "phone_number": "09123456789",
        "password": "Rainy-Harbor_47-example",
    }

    def test_registered_user_can_sign_in_and_submit_a_post_for_review(self):
        response = self.client.post(
            reverse("register"), {**self.registration, "is_superuser": True}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        user = CustomUser.objects.get(pk=response.data["id"])
        self.assertEqual(response.data, {"id": user.pk, "username": user.username})
        self.assertEqual(user.profile.username, user.username)
        self.assertTrue(user.check_password(self.registration["password"]))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        response = self.client.post(
            reverse("token_obtain_pair"),
            {key: self.registration[key] for key in ("username", "password")},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")

        buffer = BytesIO()
        Image.new("RGB", (4, 4), "blue").save(buffer, "PNG")
        photo = SimpleUploadedFile("test.png", buffer.getvalue(), "image/png")
        with TemporaryDirectory() as media, override_settings(MEDIA_ROOT=media):
            response = self.client.post(
                reverse("posts-list"), {"images": [photo]}, format="multipart"
            )
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data["is_approved"])
        self.client.credentials()
        post_url = reverse("posts-detail", args=[response.data["id"]])
        self.assertEqual(self.client.get(post_url).status_code, 404)

    def test_rejects_weak_password_and_conflicting_profile_or_phone(self):
        client = self.client
        url = reverse("register")
        request = {"format": "json", "REMOTE_ADDR": "192.0.2.2"}
        response = client.post(url, {**self.registration, "password": "12345678"}, **request)
        self.assertEqual(response.status_code, 400)
        self.assertIn("password", response.data)
        self.assertFalse(CustomUser.objects.exists())

        user = CustomUser.objects.create_user(username="legacy", phone_number="09112223344")
        UserProfile.objects.create(user=user, username=self.registration["username"])
        response = client.post(
            url, {**self.registration, "phone_number": user.phone_number}, **request
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"username", "phone_number"})
        self.assertEqual(CustomUser.objects.count(), 1)
