"""Validate image uploads and store every CMS image as WebP.

Editors may upload JPG, PNG, GIF, BMP, TIFF, AVIF or WebP; before anything reaches storage the
image is checked (a real, undamaged image, not just a renamed file) and converted to WebP:
phone-camera rotation applied, anything larger than MAX_IMAGE_EDGE scaled down, encoded at
WEBP_QUALITY. A WebP that is already within those limits is kept byte for byte.

SVG is only accepted where a field allows it (`allow_svg`): venue seating maps, whose blocks the
storefront colours inside the SVG. It is stored as SVG (never rasterised), after a safety check:
no DTD/entities, no scripts, embedded objects, event handlers or javascript: links.
"""
import re
from io import BytesIO
from pathlib import Path, PurePosixPath

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageOps, UnidentifiedImageError

# Raster formats accepted from editors (Pillow format names).
ACCEPTED_FORMATS = {'JPEG', 'PNG', 'GIF', 'WEBP', 'BMP', 'TIFF', 'AVIF', 'MPO'}
ACCEPTED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.tif', '.tiff', '.avif'}
ACCEPT_ATTR = 'image/jpeg,image/png,image/gif,image/webp,image/avif,image/bmp,image/tiff'
ACCEPT_ATTR_WITH_SVG = ACCEPT_ATTR + ',image/svg+xml,.svg'
# Longest side kept (heroes are designed at 2400 px wide); larger images are scaled down.
MAX_IMAGE_EDGE = 2400
WEBP_QUALITY = 82
# A WebP at or under this size and within MAX_IMAGE_EDGE is stored as uploaded (no re-encode).
KEEP_WEBP_BYTES = 600 * 1024

_UNSUPPORTED = 'Upload a JPG, PNG, WebP, GIF or AVIF image (it is stored as WebP automatically).'
SVG_MAX_BYTES = 8 * 1024 * 1024
_SVG_UNSAFE_TAGS = {'script', 'foreignobject', 'iframe', 'object', 'embed', 'audio', 'video'}


def is_svg_name(name) -> bool:
    return Path(name or '').suffix.lower() == '.svg'


def validated_svg(upload, name=None):
    """The upload as a checked SVG file (`image/svg+xml`, original name), or ValidationError."""
    import xml.etree.ElementTree as ET
    name = name or getattr(upload, 'name', '') or 'map.svg'
    position = upload.tell() if hasattr(upload, 'tell') else 0
    try:
        upload.seek(0)
        data = upload.read(SVG_MAX_BYTES + 1)
    finally:
        upload.seek(position)
    if len(data) > SVG_MAX_BYTES:
        raise ValidationError('This SVG is larger than 8 MB.')
    text = data.decode('utf-8', 'ignore')
    if re.search(r'<!(DOCTYPE|ENTITY)', text, re.I):
        raise ValidationError('SVG files with a DOCTYPE or entities are not accepted; export a plain SVG.')
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise ValidationError('Upload a valid, undamaged SVG file.') from exc
    if root.tag.rsplit('}', 1)[-1].lower() != 'svg':
        raise ValidationError('Upload a valid SVG file.')
    for element in root.iter():
        tag = str(element.tag).rsplit('}', 1)[-1].lower()
        if tag in _SVG_UNSAFE_TAGS:
            raise ValidationError(f'SVG files containing <{tag}> are not accepted.')
        for attribute, value in element.attrib.items():
            local = attribute.rsplit('}', 1)[-1].lower()
            if local.startswith('on'):
                raise ValidationError('SVG files with script event handlers are not accepted.')
            if local == 'href' and value.strip().lower().startswith(('javascript:', 'data:text/html')):
                raise ValidationError('SVG files with script links are not accepted.')
    return SimpleUploadedFile(Path(name).name, data, content_type='image/svg+xml')


def _open_checked(upload, name=None):
    """The decoded image; ValidationError unless it is a real image in an accepted format."""
    suffix = Path(name or getattr(upload, 'name', '') or '').suffix.lower()
    if suffix == '.svg':
        raise ValidationError('SVG files are not supported. ' + _UNSUPPORTED)
    if suffix and suffix not in ACCEPTED_EXTENSIONS:
        raise ValidationError(_UNSUPPORTED)
    position = upload.tell() if hasattr(upload, 'tell') else 0
    try:
        upload.seek(0)
        # Pillow owns this independent buffer; closing the decoded image must not
        # close Django's upload before the form saves it.
        image = Image.open(BytesIO(upload.read()))
        if image.format not in ACCEPTED_FORMATS:
            image.close()
            raise ValidationError(_UNSUPPORTED)
        image.load()
        return image
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValidationError('Upload a valid, undamaged image. ' + _UNSUPPORTED) from exc
    finally:
        upload.seek(position)


def validate_image(upload, name=None, allow_svg=False):
    """Form/field validator: a real image in an accepted format (converted to WebP on save); an SVG
    only where `allow_svg` (checked, stored as SVG)."""
    if allow_svg and is_svg_name(name or getattr(upload, 'name', '')):
        validated_svg(upload, name)
        return
    _open_checked(upload, name).close()


# Kept for existing imports: uploads are no longer rejected for not being WebP, they're converted.
validate_webp = validate_image


def webp_bytes(image):
    """`image` encoded as WebP (rotation applied, scaled to MAX_IMAGE_EDGE). Animated GIFs stay animated."""
    # Only GIF / WebP / APNG frames are animation. A multi-picture JPEG (MPO, saved by some phones)
    # also reports several frames, but they're extra pictures of other sizes: keep the main one.
    animated = (
        image.format in ('GIF', 'WEBP', 'PNG')
        and getattr(image, 'is_animated', False)
        and getattr(image, 'n_frames', 1) > 1
    )
    out = BytesIO()
    if animated:
        image.save(out, 'WEBP', save_all=True, quality=WEBP_QUALITY, method=4)
        return out.getvalue()
    frame = ImageOps.exif_transpose(image)
    if frame.mode not in ('RGB', 'RGBA'):
        has_alpha = frame.mode in ('LA', 'PA') or (frame.mode == 'P' and 'transparency' in frame.info)
        frame = frame.convert('RGBA' if has_alpha else 'RGB')
    if max(frame.size) > MAX_IMAGE_EDGE:
        frame.thumbnail((MAX_IMAGE_EDGE, MAX_IMAGE_EDGE), Image.LANCZOS)
    frame.save(out, 'WEBP', quality=WEBP_QUALITY, method=4)
    return out.getvalue()


def webp_name(name):
    """The same file name or storage key with a .webp extension (always `/`-separated, as S3 keys are)."""
    path = PurePosixPath((name or 'image').replace('\\', '/'))
    return str(path.with_suffix('.webp')) if path.suffix else f'{path}.webp'


def convert_to_webp(upload, name=None, allow_svg=False):
    """The upload as a WebP file ready for storage (`image/webp`, `.webp` name); with `allow_svg`,
    an SVG is returned checked and unchanged instead.

    Raises ValidationError for anything that isn't an accepted, undamaged image.
    """
    name = name or getattr(upload, 'name', '') or 'image'
    if allow_svg and is_svg_name(name):
        return validated_svg(upload, name)
    image = _open_checked(upload, name)
    try:
        size = getattr(upload, 'size', None)
        if image.format == 'WEBP' and max(image.size) <= MAX_IMAGE_EDGE and size is not None and size <= KEEP_WEBP_BYTES:
            upload.seek(0)
            data = upload.read()
        else:
            data = webp_bytes(image)
    finally:
        image.close()
    converted = SimpleUploadedFile(Path(webp_name(name)).name, data, content_type='image/webp')
    return converted


def image_upload_guidance(field_name, instance=None):
    name = field_name.lower()
    role = str(getattr(instance, 'key', '') or '').lower()
    if 'logo' in name or 'icon' in name:
        size = '512 × 512 px; keep logos centred with transparent padding.'
    elif role == 'hero' or 'hero' in name:
        size = '2400 × 900 px; keep the centre clear for the heading and search box.'
    elif 'seo' in name or 'og_' in name:
        size = '1200 × 630 px for search and social sharing.'
    else:
        size = '1200 × 800 px for cards and content; keep space around the subject for cropping.'
    return 'JPG, PNG, GIF or WebP; stored as WebP automatically. Suggested: ' + size + ' Avoid text baked into the image.'
