from admin_panel.serializers import (
    EmptyRequestSerializer,
    ErrorResponseSerializer,
    MediaPresetsCatalogResponseSerializer,
)
import re
from django.http import HttpResponse
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework import status
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, OpenApiParameter, OpenApiResponse
from admin_panel.models import MediaAsset
from admin_panel.services.media_service import (
    AUTH_BACKGROUND_VIDEO_ID,
    DEFAULT_AUTH_BACKGROUND_VIDEO_PATH,
    DEFAULT_INSTRUCTION_PDF_PATH,
    get_active_instruction_pdf_asset,
    get_auth_vignette_asset,
)
from admin_panel.services.media_presets import (
    find_preset_banner,
    find_preset_avatar,
    get_all_media_presets_catalog,
)
from admin_panel.services.settings_service import AUTH_VIGNETTES, get_setting
from admin_panel.achievement_icons import find_preset_icon


class MediaAssetDetailView(APIView):
    serializer_class = EmptyRequestSerializer
    """
    Streams raw image binary (WebP, PNG, JPEG, GIF) stored in PostgreSQL MediaAsset table.
    """
    authentication_classes = ()
    permission_classes = ()

    @extend_schema(
        summary="Получить медиа-ассет по ID (WebP / PNG / JPEG / GIF)",
        description="Возвращает оптимизированное бинарное изображение с кеширующими заголовками.",
        parameters=[
            OpenApiParameter(name="id", location=OpenApiParameter.PATH, description="UUID медиафайла", type=str),
        ],
        responses={
            200: OpenApiResponse(response=OpenApiTypes.BINARY, description="Бинарные данные изображения"),
            404: ErrorResponseSerializer,
            415: ErrorResponseSerializer,
        }
    )
    def get(self, request, id: str):
        clean_id = re.sub(r'\.(webp|svg|png|jpg|jpeg|gif)$', '', id.strip(), flags=re.I)
        try:
            asset = MediaAsset.objects.get(id=clean_id)
        except MediaAsset.DoesNotExist:
            return Response(
                {"statusCode": 404, "error": "Not Found", "message": "Media asset not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        if asset.mime_type not in ('image/webp', 'image/png', 'image/jpeg', 'image/gif'):
            return Response({'message': 'Unsupported legacy media'}, status=415)
        data_bytes = bytes(asset.data)
        response = HttpResponse(data_bytes, content_type=asset.mime_type)
        response['Content-Length'] = len(data_bytes)
        response['Cache-Control'] = 'public, max-age=31536000, immutable'
        response['Cross-Origin-Resource-Policy'] = 'cross-origin'
        return response


class MediaPresetsCatalogView(APIView):
    serializer_class = EmptyRequestSerializer
    """
    Returns curated catalog of default Dark Zinc & Amber banners, avatars, and achievement icons.
    """
    authentication_classes = ()
    permission_classes = ()

    @extend_schema(
        summary="Каталог предустановленных медиа-ассетов",
        description="Возвращает списки готовых баннеров, аватарок и иконок достижений со встроенными dataUri и URL.",
        responses={200: MediaPresetsCatalogResponseSerializer},
    )
    def get(self, request):
        catalog = get_all_media_presets_catalog(request=request)
        return Response(catalog)


class PresetBannerDetailView(APIView):
    serializer_class = EmptyRequestSerializer
    authentication_classes = ()
    permission_classes = ()

    @extend_schema(
        summary="Получить SVG-баннер по slug",
        responses={
            200: OpenApiResponse(response=OpenApiTypes.BINARY, description="SVG-изображение"),
            404: ErrorResponseSerializer,
        },
    )
    def get(self, request, slug: str):
        preset = find_preset_banner(slug)
        if not preset:
            return Response(
                {"statusCode": 404, "error": "Not Found", "message": "Banner preset not found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        response = HttpResponse(preset['svg'], content_type='image/svg+xml; charset=utf-8')
        response['Cache-Control'] = 'public, max-age=86400'
        response['Cross-Origin-Resource-Policy'] = 'cross-origin'
        response['Content-Security-Policy'] = "default-src 'none'; sandbox"
        return response


class PresetAvatarDetailView(APIView):
    serializer_class = EmptyRequestSerializer
    authentication_classes = ()
    permission_classes = ()

    @extend_schema(
        summary="Получить SVG-аватар по slug",
        responses={
            200: OpenApiResponse(response=OpenApiTypes.BINARY, description="SVG-изображение"),
            404: ErrorResponseSerializer,
        },
    )
    def get(self, request, slug: str):
        preset = find_preset_avatar(slug)
        if not preset:
            return Response(
                {"statusCode": 404, "error": "Not Found", "message": "Avatar preset not found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        response = HttpResponse(preset['svg'], content_type='image/svg+xml; charset=utf-8')
        response['Cache-Control'] = 'public, max-age=86400'
        response['Cross-Origin-Resource-Policy'] = 'cross-origin'
        response['Content-Security-Policy'] = "default-src 'none'; sandbox"
        return response


class PresetIconDetailView(APIView):
    serializer_class = EmptyRequestSerializer
    authentication_classes = ()
    permission_classes = ()

    @extend_schema(
        summary="Получить SVG-иконку ачивки по slug",
        responses={
            200: OpenApiResponse(response=OpenApiTypes.BINARY, description="SVG-изображение"),
            404: ErrorResponseSerializer,
        },
    )
    def get(self, request, slug: str):
        preset = find_preset_icon(slug)
        if not preset:
            return Response(
                {"statusCode": 404, "error": "Not Found", "message": "Icon preset not found"},
                status=status.HTTP_404_NOT_FOUND,
            )
        response = HttpResponse(preset['svg'], content_type='image/svg+xml; charset=utf-8')
        response['Cache-Control'] = 'public, max-age=86400'
        response['Cross-Origin-Resource-Policy'] = 'cross-origin'
        response['Content-Security-Policy'] = "default-src 'none'; sandbox"
        return response


class InstructionPdfView(APIView):
    serializer_class = EmptyRequestSerializer
    authentication_classes = ()
    permission_classes = [AllowAny]

    @extend_schema(
        summary="Скачать PDF-инструкцию платформы (MertsPlatform_Instruction.pdf)",
        description="Отдаёт активный PDF-файл инструкции из MediaAsset (instruction_pdf_asset_id или последний DOCUMENT) либо встроенный дефолтный PDF.",
        responses={
            200: OpenApiResponse(response=OpenApiTypes.BINARY, description="PDF-файл инструкции"),
            404: ErrorResponseSerializer,
        },
    )
    def get(self, request):
        asset = get_active_instruction_pdf_asset()
        if asset is not None:
            data_bytes = bytes(asset.data)
        elif DEFAULT_INSTRUCTION_PDF_PATH.is_file():
            data_bytes = DEFAULT_INSTRUCTION_PDF_PATH.read_bytes()
        else:
            return Response(
                {"statusCode": 404, "error": "Not Found", "message": "PDF-инструкция ещё не загружена"},
                status=status.HTTP_404_NOT_FOUND,
            )

        response = HttpResponse(data_bytes, content_type='application/pdf')
        response['Content-Length'] = len(data_bytes)
        response['Content-Disposition'] = 'attachment; filename="MertsPlatform_Instruction.pdf"'
        response['Cache-Control'] = 'no-cache'
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cross-Origin-Resource-Policy'] = 'cross-origin'
        return response


def auth_vignette_image_response(asset):
    if asset is None:
        return Response(
            {'statusCode': 404, 'error': 'Not Found', 'message': 'Фото виньетки ещё не загружено'},
            status=status.HTTP_404_NOT_FOUND,
        )
    data = bytes(asset.data)
    return HttpResponse(data, content_type='image/webp', headers={
        'Content-Length': str(len(data)),
        'Cache-Control': 'public, max-age=86400',
        'Cross-Origin-Resource-Policy': 'cross-origin',
    })


class AuthVignetteView(APIView):
    serializer_class = EmptyRequestSerializer
    authentication_classes = ()
    permission_classes = [AllowAny]

    def perform_content_negotiation(self, request, force=False):
        return super().perform_content_negotiation(request, force=True)

    @extend_schema(
        summary='Получить фото виньетки входа или регистрации',
        parameters=[
            OpenApiParameter('screen', str, OpenApiParameter.PATH, enum=list(AUTH_VIGNETTES)),
            OpenApiParameter('Cache-Control', str, OpenApiParameter.HEADER, response=[200]),
            OpenApiParameter('Cross-Origin-Resource-Policy', str, OpenApiParameter.HEADER, response=[200]),
        ],
        responses={
            (200, 'image/webp'): OpenApiTypes.BINARY,
            404: ErrorResponseSerializer,
        },
    )
    def get(self, request, screen):
        asset = get_auth_vignette_asset(screen) if screen in AUTH_VIGNETTES else None
        return auth_vignette_image_response(asset)


class AuthVignetteItemView(AuthVignetteView):
    @extend_schema(
        summary='Получить фото карточки виньетки',
        parameters=[
            OpenApiParameter('item_id', str, OpenApiParameter.PATH),
            OpenApiParameter('Cache-Control', str, OpenApiParameter.HEADER, response=[200]),
            OpenApiParameter('Cross-Origin-Resource-Policy', str, OpenApiParameter.HEADER, response=[200]),
        ],
        responses={(200, 'image/webp'): OpenApiTypes.BINARY, 404: ErrorResponseSerializer},
    )
    def get(self, request, item_id):
        from admin_panel.services.media_service import AUTH_VIGNETTE_KIND

        asset = MediaAsset.objects.filter(
            authvignetteitem__pk=item_id, authvignetteitem__is_active=True,
            kind=AUTH_VIGNETTE_KIND, mime_type='image/webp',
        ).first()
        return auth_vignette_image_response(asset)


class AuthBackgroundVideoView(APIView):
    serializer_class = EmptyRequestSerializer
    authentication_classes = ()
    permission_classes = [AllowAny]

    def perform_content_negotiation(self, request, force=False):
        # HttpResponse sets the video MIME type independently of the renderer.
        return super().perform_content_negotiation(request, force=True)

    @extend_schema(
        summary="Получить фоновое видео для входа и регистрации",
        description="Возвращает видео из Django Admin или встроенный MP4. Поддерживает один байтовый диапазон.",
        parameters=[
            OpenApiParameter('Range', str, OpenApiParameter.HEADER, description='Например, bytes=0-1 или bytes=-1024.'),
            OpenApiParameter('Accept-Ranges', str, OpenApiParameter.HEADER, response=[200, 206, 416], enum=['bytes']),
            OpenApiParameter('Content-Range', str, OpenApiParameter.HEADER, response=[206, 416]),
            OpenApiParameter('Cache-Control', str, OpenApiParameter.HEADER, response=[200, 206]),
            OpenApiParameter('Cross-Origin-Resource-Policy', str, OpenApiParameter.HEADER, response=[200, 206]),
        ],
        responses={
            (200, 'video/mp4'): OpenApiTypes.BINARY,
            (200, 'video/webm'): OpenApiTypes.BINARY,
            (206, 'video/mp4'): OpenApiTypes.BINARY,
            (206, 'video/webm'): OpenApiTypes.BINARY,
            404: OpenApiResponse(response=ErrorResponseSerializer, description='Видео отключено или отсутствует.'),
            416: OpenApiResponse(description='Байтовый диапазон невыполним.'),
        },
    )
    def get(self, request):
        enabled = get_setting('auth_background_video_enabled', True)
        asset = MediaAsset.objects.filter(pk=AUTH_BACKGROUND_VIDEO_ID).first() if enabled else None
        if asset is not None:
            data, mime_type = asset.data, asset.mime_type
        elif enabled and DEFAULT_AUTH_BACKGROUND_VIDEO_PATH.is_file():
            data, mime_type = DEFAULT_AUTH_BACKGROUND_VIDEO_PATH.read_bytes(), 'video/mp4'
        else:
            return Response(
                {'statusCode': 404, 'error': 'Not Found', 'message': 'Фоновое видео недоступно'},
                status=status.HTTP_404_NOT_FOUND,
            )

        size = len(data)
        headers = {
            'Accept-Ranges': 'bytes',
            'Cache-Control': 'public, max-age=86400',
            'Cross-Origin-Resource-Policy': 'cross-origin',
        }
        byte_range = re.fullmatch(r'bytes=([0-9]{0,20})-([0-9]{0,20})', request.headers.get('Range', '').strip(), re.I)
        if request.method == 'GET' and byte_range and 'If-Range' not in request.headers:
            first, last = byte_range.groups()
            start = int(first) if first else max(0, size - int(last or 0))
            end = min(size - 1, int(last)) if first and last else size - 1
            if start > end:
                return HttpResponse(status=416, headers={
                    'Accept-Ranges': 'bytes', 'Content-Range': f'bytes */{size}', 'Content-Length': '0',
                })
            headers['Content-Range'] = f'bytes {start}-{end}/{size}'
            headers['Content-Length'] = str(end - start + 1)
            return HttpResponse(data[start:end + 1], status=206, content_type=mime_type, headers=headers)

        headers['Content-Length'] = str(size)
        return HttpResponse(data, content_type=mime_type, headers=headers)
