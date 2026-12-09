from admin_panel.views.hackathon_views import (
    HackathonDetailView, HackathonListView, HackathonRegisterTeamView, HackathonSubmitView,
)
from admin_panel.views.roadmap_views import LessonCompletionView, RoadmapView
from admin_panel.views.tutor_views import TutorAskView, TutorQuotaView
from admin_panel.views.portfolio_views import PublicPortfolioView
from admin_panel.admin import burnout_nudge_view
from admin_panel.views.shop_views import MyShopOrdersView, ShopBalanceView, ShopOrdersView, ShopProductsView
from admin_panel.views.auth_views import CsrfTokenView, SwitchRoleView
from admin_panel.views.curriculum_views import TaskAiCheckView
from admin_panel.views.workspace_views import (
    WorkspaceGroupDetailView, WorkspaceGroupsView, WorkspaceMentorsView, WorkspaceOverviewView, WorkspaceSubmissionsView,
)
from admin_panel.views.geekcoin_views import (
    GeekCoinTransferView, MentorAccountView, MentorPayoutView, StudentCurrentGeekCoinView,
)
from admin_panel.views.tabel_views import (
    DiscountRegulationDetailView, DiscountRegulationListView, TabelAttendanceView,
    TabelControlWorksView, TabelStandUpView, TabelView,
)
from admin_panel.views.schedule_help_views import (
    HelpRequestClaimView, HelpRequestListView, HelpRequestResolveView,
    ScheduleDetailView, ScheduleListView, ScheduleQrCheckinView,
)
from admin_panel.views.community_views import (
    AssistantChatsView, AssistantMessagesView, ChatMessagesView, ChatsListView,
    FeedbackDetailView, FeedbackListView, LessonQuizSubmitView, LessonQuizView,
    NotificationReadView, NotificationsListView, NotificationsReadAllView,
    ProfileDocumentsView, ReferralApplyView, ReferralApproveView, ReferralsView,
)
from admin_panel.views.subscription_views import PasswordResetView
from django.conf import settings
from django.contrib import admin
from django.http import HttpResponseRedirect
from django.templatetags.static import static
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularJSONAPIView,
)
from admin_panel.views import (
    RegisterView,
    LoginView,
    RefreshTokenView,
    LogoutView,
    TelegramWebAppAuthView,
    TelegramWebAppLinkView,
    CurrentUserView,
    ChangePasswordView,
    AvatarUploadView,
    BannerUploadView,
    EasterEggView,
    ClaimEasterEggAliasView,
    UserAchievementsListView,
    TelegramConnectView,
    TelegramDisconnectView,
    LessonsListView,
    TasksListView,
    TaskDetailView,
    TaskSubmissionsView,
    ApplyTaskDeadlineBoostView,
    SubmissionsView,
    ValidateGitHubSubmissionView,
    SubmissionDetailView,
    AchievementsCatalogView,
    AchievementDetailView,
    LeaderboardView,
    GroupLeaderboardView,
    AdminUsersListView,
    AdminUserRoleView,
    AdminScoreAdjustmentView,
    AdminStatsView,
    SystemConfigView,
    HealthCheckView,
    AuthBackgroundVideoView,
    AuthVignetteView,
    AuthVignetteItemView,
    InstructionPdfView,
    MediaAssetDetailView,
    MediaPresetsCatalogView,
    PresetBannerDetailView,
    PresetAvatarDetailView,
    PresetIconDetailView,
    TelegramWebhookView,
)


def favicon_redirect(request):
    return HttpResponseRedirect(static('admin_panel/favicon.ico'))


urlpatterns = [
    path('api/v1/auth/csrf', CsrfTokenView.as_view()),
    path('api/v1/auth/reset-password', PasswordResetView.as_view()),
    # Static & Admin
    path('favicon.ico', favicon_redirect, name='favicon'),
    path(f'{settings.ADMIN_URL_PATH}i18n/', include('django.conf.urls.i18n')),
    path(f'{settings.ADMIN_URL_PATH}burnout-nudge/<str:user_id>/', admin.site.admin_view(burnout_nudge_view), name='admin_burnout_nudge'),
    path(settings.ADMIN_URL_PATH, admin.site.urls),

    # OpenAPI 3.0.3 Documentation
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/docs/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/docs-json/', SpectacularJSONAPIView.as_view(), name='schema-json'),

    # System & Health
    path('api/v1/system/config', SystemConfigView.as_view(), name='system-config'),
    path('api/v1/health', HealthCheckView.as_view(), name='health-check'),

    # Authentication
    path('api/v1/auth/register', RegisterView.as_view(), name='auth-register'),
    path('api/v1/auth/login', LoginView.as_view(), name='auth-login'),
    path('api/v1/auth/refresh', RefreshTokenView.as_view(), name='auth-refresh'),
    path('api/v1/auth/logout', LogoutView.as_view(), name='auth-logout'),
    path('api/v1/auth/telegram-webapp', TelegramWebAppAuthView.as_view(), name='auth-telegram-webapp'),
    path('api/v1/auth/telegram-webapp/link', TelegramWebAppLinkView.as_view(), name='auth-telegram-webapp-link'),

    # Current User Profile & Settings
    path('api/v1/public/portfolio/<str:login>', PublicPortfolioView.as_view(), name='public-portfolio'),
    path('api/v1/users/me', CurrentUserView.as_view(), name='users-me'),
    path('api/v1/users/me/password', ChangePasswordView.as_view(), name='users-me-password'),
    path('api/v1/users/me/avatar', AvatarUploadView.as_view(), name='users-me-avatar'),
    path('api/v1/users/me/banner', BannerUploadView.as_view(), name='users-me-banner'),
    path('api/v1/users/me/easter-egg', EasterEggView.as_view(), name='users-me-easter-egg'),
    path('api/v1/me/claim-easter-egg', ClaimEasterEggAliasView.as_view(), name='me-claim-easter-egg'),
    path('api/v1/users/me/achievements', UserAchievementsListView.as_view(), name='users-me-achievements'),
    path('api/v1/users/me/telegram/connect', TelegramConnectView.as_view(), name='users-me-tg-connect'),
    path('api/v1/users/me/telegram/disconnect', TelegramDisconnectView.as_view(), name='users-me-tg-disconnect'),

    # Media Storage & Presets
    path('api/v1/media/presets', MediaPresetsCatalogView.as_view(), name='media-presets'),
    path('api/v1/media/presets/banners/<str:slug>', PresetBannerDetailView.as_view(), name='media-preset-banner'),
    path('api/v1/media/presets/avatars/<str:slug>', PresetAvatarDetailView.as_view(), name='media-preset-avatar'),
    path('api/v1/media/presets/icons/<str:slug>', PresetIconDetailView.as_view(), name='media-preset-icon'),
    path('api/v1/media/instruction', InstructionPdfView.as_view(), name='media-instruction'),
    path('api/v1/media/auth-bg', AuthBackgroundVideoView.as_view(), name='media-auth-bg'),
    path('api/v1/media/auth-vignette/<str:screen>', AuthVignetteView.as_view(), name='media-auth-vignette'),
    path('api/v1/media/auth-vignettes/<str:item_id>', AuthVignetteItemView.as_view(), name='media-auth-vignette-item'),
    path('api/v1/media/<str:id>', MediaAssetDetailView.as_view(), name='media-detail'),

    # Curriculum: Lessons & Tasks
    path('api/v1/tutor/quota', TutorQuotaView.as_view(), name='tutor-quota'),
    path('api/v1/lessons/<str:lesson_id>/tutor/ask', TutorAskView.as_view(), name='lesson-tutor-ask'),
    path('api/v1/hackathons', HackathonListView.as_view(), name='hackathon-list'),
    path('api/v1/hackathons/<str:hackathon_id>', HackathonDetailView.as_view(), name='hackathon-detail'),
    path('api/v1/hackathons/<str:hackathon_id>/register-team', HackathonRegisterTeamView.as_view(), name='hackathon-register'),
    path('api/v1/hackathons/<str:hackathon_id>/submit', HackathonSubmitView.as_view(), name='hackathon-submit'),
    path('api/v1/roadmap', RoadmapView.as_view(), name='roadmap'),
    path('api/v1/lessons/<str:lesson_id>/complete', LessonCompletionView.as_view(), name='lesson-complete'),
    path('api/v1/lessons', LessonsListView.as_view(), name='lessons-list'),
    path('api/v1/tasks', TasksListView.as_view(), name='tasks-list'),
    path('api/v1/tasks/<str:id>', TaskDetailView.as_view(), name='task-detail'),
    path('api/v1/tasks/<str:id>/submissions', TaskSubmissionsView.as_view(), name='task-submissions'),
    path('api/v1/tasks/<str:id>/apply-deadline-boost', ApplyTaskDeadlineBoostView.as_view(), name='task-apply-deadline-boost'),

    # Submissions (Homework)
    path('api/v1/submissions', SubmissionsView.as_view(), name='submissions-list'),
    path('api/v1/submissions/validate-github', ValidateGitHubSubmissionView.as_view(), name='submissions-validate-github'),
    path('api/v1/submissions/<str:id>', SubmissionDetailView.as_view(), name='submission-detail'),

    # Gamification: Achievements & Leaderboard
    path('api/v1/achievements', AchievementsCatalogView.as_view(), name='achievements-catalog'),
    path('api/v1/achievements/<str:id>', AchievementDetailView.as_view(), name='achievement-detail'),
    path('api/v1/leaderboard', LeaderboardView.as_view(), name='leaderboard'),
    path('api/v1/leaderboard/groups', GroupLeaderboardView.as_view(), name='leaderboard-groups'),

    path('api/v1/shop/balance', ShopBalanceView.as_view(), name='shop-balance'),
    path('api/v1/shop/products', ShopProductsView.as_view(), name='shop-products'),
    path('api/v1/shop/orders', ShopOrdersView.as_view(), name='shop-orders'),
    path('api/v1/shop/orders/my', MyShopOrdersView.as_view(), name='shop-orders-my'),

    # Mentor & Admin Management
    path('api/v1/admin/users', AdminUsersListView.as_view(), name='admin-users'),
    path('api/v1/admin/users/<str:id>/role', AdminUserRoleView.as_view(), name='admin-user-role'),
    path('api/v1/admin/score-adjustments', AdminScoreAdjustmentView.as_view(), name='admin-score-adjustments'),
    path('api/v1/admin/stats', AdminStatsView.as_view(), name='admin-stats'),

    # Telegram Bot Webhook
    path('api/v1/telegram/webhook', TelegramWebhookView.as_view(), name='telegram-webhook'),

    # Geeks Wave 1: Roles, Workspace, GeekCoins, P1-P3 Modules
    path('api/v1/auth/switch-role', SwitchRoleView.as_view(), name='auth-switch-role'),
    path('api/v1/workspace/overview', WorkspaceOverviewView.as_view(), name='workspace-overview'),
    path('api/v1/workspace/groups', WorkspaceGroupsView.as_view(), name='workspace-groups'),
    path('api/v1/workspace/groups/<str:id>', WorkspaceGroupDetailView.as_view(), name='workspace-group-detail'),
    path('api/v1/workspace/mentors', WorkspaceMentorsView.as_view(), name='workspace-mentors'),
    path('api/v1/workspace/submissions', WorkspaceSubmissionsView.as_view(), name='workspace-submissions'),

    path('api/v1/geekcoin/student/current', StudentCurrentGeekCoinView.as_view(), name='geekcoin-student-current'),
    path('api/v1/geekcoin/mentor/account', MentorAccountView.as_view(), name='geekcoin-mentor-account'),
    path('api/v1/geekcoin/transfer', GeekCoinTransferView.as_view(), name='geekcoin-transfer'),
    path('api/v1/geekcoin/mentor/<str:mentor_id>/payout', MentorPayoutView.as_view(), name='geekcoin-mentor-payout'),

    path('api/v1/tabel', TabelView.as_view(), name='tabel'),
    path('api/v1/tabel/attendance', TabelAttendanceView.as_view(), name='tabel-attendance'),
    path('api/v1/tabel/standup', TabelStandUpView.as_view(), name='tabel-standup'),
    path('api/v1/tabel/control-works', TabelControlWorksView.as_view(), name='tabel-control-works'),
    path('api/v1/discount-regulation', DiscountRegulationListView.as_view(), name='discount-regulation-list'),
    path('api/v1/discount-regulation/<str:id>', DiscountRegulationDetailView.as_view(), name='discount-regulation-detail'),

    path('api/v1/schedule', ScheduleListView.as_view(), name='schedule-list'),
    path('api/v1/schedule/qr-checkin', ScheduleQrCheckinView.as_view(), name='schedule-qr-checkin'),
    path('api/v1/schedule/<str:id>', ScheduleDetailView.as_view(), name='schedule-detail'),

    path('api/v1/help-requests', HelpRequestListView.as_view(), name='help-requests-list'),
    path('api/v1/help-requests/<str:id>/claim', HelpRequestClaimView.as_view(), name='help-request-claim'),
    path('api/v1/help-requests/<str:id>/resolve', HelpRequestResolveView.as_view(), name='help-request-resolve'),
    path('api/v1/tasks/<str:id>/ai-check', TaskAiCheckView.as_view(), name='task-ai-check'),

    path('api/v1/assistant/chats', AssistantChatsView.as_view(), name='assistant-chats'),
    path('api/v1/assistant/chats/<str:id>/messages', AssistantMessagesView.as_view(), name='assistant-messages'),
    path('api/v1/notifications', NotificationsListView.as_view(), name='notifications-list'),
    path('api/v1/notifications/read-all', NotificationsReadAllView.as_view(), name='notifications-read-all'),
    path('api/v1/notifications/<str:id>/read', NotificationReadView.as_view(), name='notification-read'),
    path('api/v1/chats', ChatsListView.as_view(), name='chats-list'),
    path('api/v1/chats/<str:id>/messages', ChatMessagesView.as_view(), name='chat-messages'),
    path('api/v1/lessons/<str:lesson_id>/quiz', LessonQuizView.as_view(), name='lesson-quiz'),
    path('api/v1/lessons/<str:lesson_id>/quiz/submit', LessonQuizSubmitView.as_view(), name='lesson-quiz-submit'),
    path('api/v1/profile/documents', ProfileDocumentsView.as_view(), name='profile-documents'),
    path('api/v1/referrals', ReferralsView.as_view(), name='referrals-list'),
    path('api/v1/referrals/apply', ReferralApplyView.as_view(), name='referrals-apply'),
    path('api/v1/referrals/<str:id>/approve', ReferralApproveView.as_view(), name='referrals-approve'),
    path('api/v1/feedback', FeedbackListView.as_view(), name='feedback-list'),
    path('api/v1/feedback/<str:id>', FeedbackDetailView.as_view(), name='feedback-detail'),
]
