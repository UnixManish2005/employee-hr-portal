"""Phase 2 tests: shared validators, form styling and error pages."""
import io

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from core.mixins import BootstrapFormMixin
from core.validators import phone_validator, validate_image_file


def make_image(name="photo.png", fmt="PNG", size=(40, 40)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "navy").save(buffer, format=fmt)
    return SimpleUploadedFile(name, buffer.getvalue(), content_type=f"image/{fmt.lower()}")


class ImageValidatorTests(SimpleTestCase):
    def test_valid_png_and_jpeg_accepted(self):
        validate_image_file(make_image("a.png", "PNG"))
        validate_image_file(make_image("b.jpg", "JPEG"))

    def test_wrong_extension_rejected(self):
        with self.assertRaisesMessage(ValidationError, "Only JPG and PNG"):
            validate_image_file(make_image("a.gif", "GIF"))

    def test_fake_image_rejected(self):
        """A script renamed to .jpg is rejected because Pillow cannot read it."""
        fake = SimpleUploadedFile("evil.jpg", b"<?php echo 'hi'; ?>", content_type="image/jpeg")
        with self.assertRaisesMessage(ValidationError, "not a valid image"):
            validate_image_file(fake)

    def test_mismatched_format_rejected(self):
        """A GIF renamed to .png is rejected by its real format."""
        with self.assertRaisesMessage(ValidationError, "Only JPG and PNG"):
            validate_image_file(make_image("sneaky.png", "GIF"))

    @override_settings(MAX_PROFILE_IMAGE_SIZE_MB=0)
    def test_oversized_image_rejected(self):
        with self.assertRaisesMessage(ValidationError, "MB or smaller"):
            validate_image_file(make_image())


class PhoneValidatorTests(SimpleTestCase):
    def test_valid_numbers(self):
        for number in ("9876543210", "+919876543210"):
            phone_validator(number)

    def test_invalid_numbers(self):
        for number in ("12345", "98765-43210", "abcdefghij", "+12345678901234567"):
            with self.assertRaises(ValidationError, msg=number):
                phone_validator(number)


class BootstrapFormMixinTests(SimpleTestCase):
    class DemoForm(BootstrapFormMixin, forms.Form):
        name = forms.CharField()
        kind = forms.ChoiceField(choices=[("a", "A")])
        agree = forms.BooleanField()

    def test_widget_classes(self):
        form = self.DemoForm()
        self.assertIn("form-control", form.fields["name"].widget.attrs["class"])
        self.assertIn("form-select", form.fields["kind"].widget.attrs["class"])
        self.assertIn("form-check-input", form.fields["agree"].widget.attrs["class"])

    def test_invalid_fields_marked(self):
        form = self.DemoForm(data={"kind": "a"})
        self.assertFalse(form.is_valid())
        self.assertIn("is-invalid", form.fields["name"].widget.attrs["class"])
        self.assertNotIn("is-invalid", form.fields["kind"].widget.attrs["class"])


class ErrorPageTests(TestCase):
    def test_custom_404_page(self):
        response = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "Page not found", status_code=404)
