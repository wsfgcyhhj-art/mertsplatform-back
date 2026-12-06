import io
import warnings
from pathlib import Path
from PIL import Image, ImageOps
from django.db import transaction
from django.db.models import Q
from admin_panel.models import MediaAsset, PlatformSetting, User

ASSETS_DIR = Path(__file__).resolve().parent.parent / 'assets'
DEFAULT_INSTRUCTION_PDF_PATH = ASSETS_DIR / 'MertsPlatform_Instruction.pdf'
DEFAULT_AUTH_BACKGROUND_VIDEO_PATH = ASSETS_DIR / 'auth-background.mp4'
AUTH_BACKGROUND_VIDEO_ID = 'auth-bg'
AUTH_BACKGROUND_VIDEO_KIND = 'AUTH_BG_VIDEO'
AUTH_VIGNETTE_KIND = 'AUTH_VIGNETTE'
LIMITS = {
    'AVATAR': 2 * 1024**2,
    'BANNER': 5 * 1024**2,
    'ACHIEVEMENT_ICON': 512 * 1024,
    'GENERAL': 5 * 1024**2,
    'DOCUMENT': 15 * 1024**2,
    AUTH_BACKGROUND_VIDEO_KIND: 20 * 1024**2,
    AUTH_VIGNETTE_KIND: 10 * 1024**2,
}
FORMATS = {'JPEG', 'PNG', 'WEBP', 'GIF'}
MAX_PIXELS = 16_000_000


def get_media_limit(kind: str) -> int:
    from admin_panel.services.settings_service import get_setting
    if kind == 'AVATAR':
        return max(1, int(get_setting('avatar_max_mb', 2) or 2)) * 1024 * 1024
    if kind == 'BANNER':
        return max(1, int(get_setting('banner_max_mb', 5) or 5)) * 1024 * 1024
    return LIMITS[kind]


def read_upload(file, kind):
    limit = get_media_limit(kind)
    if file.size > limit:
        raise ValueError('Файл превышает допустимый размер.')
    data = file.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Файл превышает допустимый размер.')
    return data


def read_auth_background_video(file):
    mime_type = (file.content_type or '').split(';', 1)[0].strip().lower()
    signatures = {'video/mp4': (4, b'ftyp'), 'video/webm': (0, b'\x1a\x45\xdf\xa3')}
    if mime_type not in signatures:
        raise ValueError('Разрешены только видео MP4 и WebM.')
    data = read_upload(file, AUTH_BACKGROUND_VIDEO_KIND)
    offset, signature = signatures[mime_type]
    if not data.startswith(signature, offset):
        raise ValueError('Заголовок файла не соответствует заявленному формату видео.')
    return data, mime_type


def validate_image_buffer(buffer, mime_type, kind='GENERAL'):
    clean_mime = (mime_type or '').split(';', 1)[0].strip().lower()
    if clean_mime not in {'image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'image/gif'}:
        raise ValueError('Разрешены только JPEG, PNG, WebP и GIF. SVG запрещён.')
    if kind == AUTH_VIGNETTE_KIND and clean_mime == 'image/gif':
        raise ValueError('Для виньетки разрешены только JPEG, PNG и WebP.')
    if len(buffer) > get_media_limit(kind):
        raise ValueError('Файл превышает допустимый размер.')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(buffer)) as source:
                if source.format not in FORMATS or source.width * source.height > MAX_PIXELS:
                    raise ValueError('Недопустимый формат или размер изображения.')
                if kind == AUTH_VIGNETTE_KIND and source.format not in {'JPEG', 'PNG', 'WEBP'}:
                    raise ValueError('Для виньетки разрешены только JPEG, PNG и WebP.')
                source.verify()
            with Image.open(io.BytesIO(buffer)) as source:
                image = ImageOps.exif_transpose(source).convert('RGBA')
                size = {
                    'AVATAR': (256, 256), 'BANNER': (1600, 400),
                    'ACHIEVEMENT_ICON': (128, 128), AUTH_VIGNETTE_KIND: (900, 1200),
                }.get(kind, (1200, 1200))
                if (source.format == 'WEBP' and source.getexif().get(274, 1) == 1
                        and image.width <= size[0] and image.height <= size[1]):
                    return bytes(buffer)
                if kind in ('AVATAR', 'BANNER'):
                    image = ImageOps.fit(image, size, method=Image.Resampling.LANCZOS)
                else:
                    image.thumbnail(size, resample=Image.Resampling.LANCZOS)
                output = io.BytesIO()
                image.save(output, format='WEBP', lossless=True, quality=100, method=6)
                return output.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise ValueError('Не удалось прочитать безопасное растровое изображение.') from exc


def validate_pdf_buffer(buffer, mime_type='application/pdf') -> bytes:
    clean_mime = (mime_type or '').split(';', 1)[0].strip().lower()
    if clean_mime not in {'application/pdf', 'application/x-pdf'}:
        raise ValueError('Разрешены только PDF-файлы (application/pdf).')
    data = bytes(buffer or b'')
    if not data:
        raise ValueError('PDF-файл пуст.')
    if len(data) > get_media_limit('DOCUMENT'):
        raise ValueError('Файл превышает допустимый размер.')
    if not data.startswith(b'%PDF-'):
        raise ValueError('Некорректный PDF-файл: отсутствует заголовок %PDF-.')
    return data


@transaction.atomic
def save_optimized_media_asset(buffer, mime_type, kind='GENERAL', owner_id=None):
    if kind == 'DOCUMENT':
        payload = validate_pdf_buffer(buffer, mime_type)
        stored_mime = 'application/pdf'
    else:
        payload = validate_image_buffer(buffer, mime_type, kind=kind)
        stored_mime = 'image/webp'
    user = User.objects.select_for_update().get(pk=owner_id) if owner_id else None
    asset = MediaAsset.objects.create(kind=kind, mime_type=stored_mime, data=payload, size_bytes=len(payload), owner_id=owner_id)
    if user and kind in ('AVATAR', 'BANNER'):
        field = 'avatar_url' if kind == 'AVATAR' else 'banner_url'
        User.objects.filter(pk=user.pk).update(**{field: f'/api/v1/media/{asset.pk}'})
        MediaAsset.objects.filter(owner_id=owner_id, kind=kind).exclude(pk=asset.pk).delete()
    return {'id': asset.pk, 'url': f'/api/v1/media/{asset.pk}', 'mimeType': stored_mime, 'sizeBytes': asset.size_bytes}


def get_active_instruction_pdf_asset(*, defer_data: bool = False):
    from admin_panel.services.settings_service import get_setting
    qs = MediaAsset.objects.filter(kind='DOCUMENT', mime_type='application/pdf')
    if defer_data:
        qs = qs.defer('data')
    asset_id = str(get_setting('instruction_pdf_asset_id', '') or '').strip()
    if asset_id:
        asset = qs.filter(pk=asset_id).first()
        if asset is not None:
            return asset
    return qs.order_by('-created_at').first()


@transaction.atomic
def save_instruction_pdf_asset(buffer, mime_type='application/pdf', owner_id=None):
    from admin_panel.services.settings_service import invalidate_settings_cache
    asset = save_optimized_media_asset(buffer, mime_type, kind='DOCUMENT', owner_id=owner_id)
    PlatformSetting.objects.update_or_create(
        key='instruction_pdf_asset_id',
        defaults={
            'value': str(asset['id']),
            'value_type': 'string',
            'category': 'branding',
            'description': 'ID активного MediaAsset (DOCUMENT) с PDF-инструкцией',
            'is_public': False,
        },
    )
    MediaAsset.objects.filter(kind='DOCUMENT').exclude(pk=asset['id']).delete()
    transaction.on_commit(invalidate_settings_cache)
    return asset


def get_auth_vignette_asset(screen, *, defer_data=False):
    from admin_panel.services.settings_service import get_auth_vignette
    asset_id = get_auth_vignette(screen)['asset_id']
    qs = MediaAsset.objects.filter(pk=asset_id, kind=AUTH_VIGNETTE_KIND, mime_type='image/webp')
    return (qs.defer('data') if defer_data else qs).first()


@transaction.atomic
def save_auth_vignette(screen, quote, *, image=None):
    import json
    from admin_panel.services.settings_service import (
        AUTH_VIGNETTES, ensure_default_settings,
        parse_setting_value,
    )

    default_quote = AUTH_VIGNETTES[screen]['quote']
    ensure_default_settings()
    setting = PlatformSetting.objects.select_for_update().get(key=f'auth_vignette_{screen}')
    previous = parse_setting_value(setting.value, 'json')
    old_id = previous.get('asset_id') if isinstance(previous, dict) else None
    asset_id = old_id
    if image is not None:
        asset_id = save_optimized_media_asset(image[0], image[1], kind=AUTH_VIGNETTE_KIND)['id']
    setting.value = json.dumps({'asset_id': asset_id, 'quote': quote.strip() or default_quote}, ensure_ascii=False)
    setting.full_clean()
    setting.save(update_fields=['value', 'updated_at'])

    if image is not None and old_id and old_id != asset_id:
        delete_unused_vignette_asset(old_id)
    return setting


def delete_unused_vignette_asset(asset_id):
    from admin_panel.models import Achievement, AuthVignetteItem, ShopProduct
    from admin_panel.services.settings_service import AUTH_VIGNETTE_KEYS, parse_setting_value

    candidates = MediaAsset.objects.filter(pk=asset_id, kind=AUTH_VIGNETTE_KIND)
    if not candidates.select_for_update().exists():
        return
    if AuthVignetteItem.objects.filter(media_asset_id=asset_id).exists():
        return
    values = PlatformSetting.objects.filter(key__in=AUTH_VIGNETTE_KEYS).values_list('value', flat=True)
    for raw in values:
        value = parse_setting_value(raw, 'json')
        if isinstance(value, dict) and value.get('asset_id') == asset_id:
            return
    old_url = f'/api/v1/media/{asset_id}'
    if not (
        User.objects.filter(Q(avatar_url__contains=old_url) | Q(banner_url__contains=old_url)).exists()
        or Achievement.objects.filter(icon_url__contains=old_url).exists()
        or ShopProduct.objects.filter(image_url__contains=old_url).exists()
    ):
        candidates.delete()
