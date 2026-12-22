"""Reusable field validators."""
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator

ALLOWED_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png")
ALLOWED_IMAGE_FORMATS = ("JPEG", "PNG")
MAX_IMAGE_PIXELS = 40_000_000  # e.g. 8000 x 5000

phone_validator = RegexValidator(
    regex=r"^\+?[0-9]{10,15}$",
    message="Enter 10 to 15 digits, optionally starting with +.",
)


# File signatures of common image formats we do not accept, so the user is told
# "only JPG and PNG" rather than "not an image". Checked by hand so the file is
# never handed to Pillow's decoders for those formats.
OTHER_IMAGE_SIGNATURES = (b"GIF87a", b"GIF89a", b"II*\x00", b"MM\x00*", b"BM", b"\x00\x00\x01\x00")


def _looks_like_other_image(head):
    return head.startswith(OTHER_IMAGE_SIGNATURES) or (head[:4] == b"RIFF" and head[8:12] == b"WEBP")


def validate_image_file(uploaded_file):
    """
    Accept only real JPEG/PNG images within the size limit.

    The extension is checked first, then Pillow reads the file contents, so a
    renamed script or a fake ".jpg" is rejected.
    """
    max_mb = settings.MAX_PROFILE_IMAGE_SIZE_MB
    if uploaded_file.size > max_mb * 1024 * 1024:
        raise ValidationError(f"Image must be {max_mb} MB or smaller.")

    name = uploaded_file.name.lower()
    if not name.endswith(ALLOWED_IMAGE_EXTENSIONS):
        raise ValidationError("Only JPG and PNG images are allowed.")

    from PIL import Image, UnidentifiedImageError

    try:
        position = uploaded_file.tell()
        uploaded_file.seek(0)
        # formats=: Pillow tries only the JPEG and PNG decoders, so a TIFF or other
        # format renamed to .png never reaches a less-used decoder.
        with Image.open(uploaded_file, formats=ALLOWED_IMAGE_FORMATS) as image:
            image_format = image.format
            width, height = image.size
            image.verify()
        uploaded_file.seek(position)
    except UnidentifiedImageError:
        uploaded_file.seek(0)
        if _looks_like_other_image(uploaded_file.read(16)):
            raise ValidationError("Only JPG and PNG images are allowed.")
        raise ValidationError("The file is not a valid image.")
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValidationError("The file is not a valid image.")

    # A small, highly compressed file can expand to gigabytes when decoded
    # ("decompression bomb"). Real photos are well under this.
    if width * height > MAX_IMAGE_PIXELS:
        raise ValidationError("Image dimensions are too large. Please upload a photo under 40 megapixels.")

    if image_format not in ALLOWED_IMAGE_FORMATS:  # pragma: no cover - formats= above already ensures this
        raise ValidationError("Only JPG and PNG images are allowed.")
