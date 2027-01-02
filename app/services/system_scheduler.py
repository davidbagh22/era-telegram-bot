from __future__ import annotations

import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import Settings
from app.services.anniversary_campaign_service import run_campaign
from app.services.media_recruitment_service import publish_media_recruitment, publish_media_join_direct_invitation
from app.services.telegram_analytics_service import refresh_sources_job, mark_coverage_gap, source_targets
from app.services.application_review_service import deliver_application_notices
from app.services.project_review_notice_service import deliver_project_review_notices
from app.services.chat_permissions_service import enforce_general_chat_writable
from app.services.community_mission_service import process_task_squad_notifications
from app.services.community_verification_jobs import complete_verification_campaigns_job
from app.services.daily_public_content_service import run_daily_public_content
from app.services.development_notification_service import send_monthly_development_reminders
from app.services.event_custom_reminder_service import send_configured_event_reminders
from app.services.event_topic_lifecycle import close_due_event_topics
from app.services.certificate_service import deliver_requested_certificates
from app.services.post_event_certificate_service import scan_ended_events
from app.services.event_publication_service import deliver_pending_event_announcements
from app.services.google_calendar_sync_service import process_pending_calendar_syncs
from app.services.event_owner_export_service import recover_owner_exports
from app.services.event_registration_notice_service import recover_event_registration_notices
from app.services.event_wizard_sync_service import sync_event_wizard_tasks_job
from app.services.leadership_weekly_service import check_weekly_pulses_job, open_weekly_pulses_job
from app.services.leaders_workcenter_service import sync_leaders_task_cards
from app.services.leaders_mobilization_service import (
    close_completed_working_topics,
    run_leaders_task_reminders,
    send_daily_admin_action_digest,
    send_leaders_monday_summary,
    sync_leaders_hq_pin,
)
from app.services.leaders_topics_service import setup_leaders_topics
from app.services.general_topics_service import setup_general_topics
from app.services.media_topics_service import setup_media_topics
from app.services.weekly_pulse_archive_service import archive_due_cycles
from app.services.media_attachment_service import post_missing_media_task_cards
from app.services.media_pipeline_service import reconcile_media_pipeline_job
from app.services.media_service import process_media_chat_automation, publish_due_channel_content
from app.services.memory_trim_service import release_free_memory
from app.services.participation_lifecycle_service import run_reactivation_cycle
from app.services.participation_mode_notification_service import (
    process_participation_mode_notifications,
)
from app.services.project_scoring_reconciliation_service import reconcile_project_scoring_job
from app.services.system_health_service import run_system_diagnostics, send_daily_system_summary
from app.services.render_live_monitor_service import run_render_live_monitor
from app.services.vacancy_reconciliation_service import reconcile_vacancies_job
from app.services.admin_broadcast_service import resume_broadcasts
from app.services.book_club_service import daily_job as book_club_daily_job
from app.services.book_club_service import run_editorial_queue
from app.services.public_task_catalog_service import launch_catalog_job
from app.services.literature_launch_service import publish_literature_launch
from app.services.literature_channel_announcement import publish_literature_channel_launch
from app.services.literature_analytics_service import send_literature_admin_digest
from app.services.directions_announcement import publish_directions_announcement
from app.services.games_launch_service import publish_games_launch
from app.services.game_room_expiry_service import expire_game_rooms
from app.services.event_attendance_service import deliver_attendance_notifications
from app.services.scheduler_service import deliver_support_answers, send_review_sla_reminders
from app.services.owner_supervision_service import deliver_supervised_admin_notices


def add_system_jobs(
    scheduler: AsyncIOScheduler,
    bot: Bot,
    settings: Settings,
    session_factory,
) -> None:
    """Attach production-health jobs and durable infrastructure maintenance."""
    now = datetime.now(ZoneInfo(settings.timezone))
    if getattr(settings, "goals_2027_reminders_enabled", False) and not settings.dev_auth_enabled:
        from app.services.goals_2027_reminders import send_due
        scheduler.add_job(send_due, "interval", minutes=5, args=(bot, settings, session_factory),
                          id="goals-2027-digest", replace_existing=True, max_instances=1, coalesce=True)
        from app.services.space_reminders import run as remind_tasks
        scheduler.add_job(remind_tasks, "interval", minutes=5, args=(settings, session_factory),
                          id="leader-space-reminders", replace_existing=True, max_instances=1, coalesce=True)
    if getattr(settings, "era_chair_user_id", None) and getattr(settings, "feature_goals_2027", "OFF") != "OFF":
        from app.services.leader_access_2027 import reconcile_job
        scheduler.add_job(reconcile_job, "interval", minutes=5, args=(settings, session_factory),
                          id="leadership-access-2027", replace_existing=True, max_instances=1, coalesce=True,
                          next_run_time=now)
    if getattr(settings, "department_task_delivery_enabled", False) and not settings.dev_auth_enabled:
        from app.services.department_chats import deliver_pending
        scheduler.add_job(deliver_pending, "interval", minutes=1, args=(bot, settings, session_factory),
                          id="department-challenges", replace_existing=True, max_instances=1, coalesce=True)
    if (getattr(settings, "recruitment_2027_delivery_enabled", False)
            or (getattr(settings, "recruitment_2027_chair_delivery_enabled", False)
                and getattr(settings, "feature_goals_2027", "OFF") != "OFF")
            or getattr(settings, "goals_2027_reminders_enabled", False)) and not settings.dev_auth_enabled:
        from app.services.recruitment_2027 import deliver_due
        scheduler.add_job(deliver_due, "interval", minutes=1, args=(session_factory, bot, settings),
                          id="recruitment-2027-outbox", replace_existing=True, max_instances=1, coalesce=True)
    if os.getenv("RENDER_SERVICE_ID") == "srv-d91r1j7avr4c73fs8h00" and date(2026, 12, 24) <= now.date() <= date(2026, 12, 30):
        from app.services.recruitment_second_call import queue_second_call, report_undelivered
        scheduler.add_job(queue_second_call, "interval", minutes=5, args=(settings, session_factory),
                          id="recruitment-2027-second-call", replace_existing=True, max_instances=1, coalesce=True,
                          next_run_time=now, misfire_grace_time=300)
        scheduler.add_job(report_undelivered, "interval", minutes=5, args=(bot, settings, session_factory),
                          id="recruitment-2027-undelivered", replace_existing=True, max_instances=1, coalesce=True,
                          next_run_time=now, misfire_grace_time=300)
    if os.getenv("RENDER_SERVICE_ID") == "srv-d91r1j7avr4c73fs8h00" and now.date() == date(2027, 1, 2):
        from app.services.new_year_2027 import queue_greeting
        scheduler.add_job(queue_greeting, "interval", minutes=2, args=(settings, session_factory),
                          id="new-year-2027", replace_existing=True, max_instances=1, coalesce=True,
                          next_run_time=now, misfire_grace_time=300)
    # Campaign sends stay dormant until ANNIVERSARY_2026_CAMPAIGN / activation gate opens.
    scheduler.add_job(run_campaign, "interval", minutes=1, args=(bot, settings, session_factory), id="anniversary-2026", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    if os.getenv("RENDER_SERVICE_ID") == "srv-d91r1j7avr4c73fs8h00" and date(2026, 11, 19) <= now.date() < date(2026, 11, 23):
        from app.services.moscow_house_november import publish_november_program
        scheduler.add_job(publish_november_program, "interval", minutes=15, args=(bot, settings, session_factory), id="moscow-house-november", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now, misfire_grace_time=300)
    if os.getenv("RENDER_SERVICE_ID") == "srv-d91r1j7avr4c73fs8h00" and date(2026, 11, 20) <= now.date() <= date(2026, 11, 22):
        from app.services.geo_dictation_launch import publish_geo_dictation
        scheduler.add_job(
            publish_geo_dictation, "interval", minutes=5,
            args=(bot, settings, session_factory), id="geographic-dictation-nov22",
            replace_existing=True, max_instances=1, coalesce=True,
            next_run_time=now, misfire_grace_time=120,
        )
    # A restart interrupts verifiable continuous coverage, even when permissions persist.
    for chat_id in source_targets(settings).values():
        mark_coverage_gap(chat_id)
    scheduler.add_job(refresh_sources_job, "interval", minutes=5, args=(bot, settings, session_factory), id="telegram-analytics-sources", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now, misfire_grace_time=120)

    scheduler.add_job(send_review_sla_reminders, 'interval', minutes=15, args=(bot, settings, session_factory), id='review-sla-reminders', replace_existing=True, max_instances=1, coalesce=True)
    scheduler.add_job(deliver_support_answers, 'interval', minutes=1, args=(bot, settings, session_factory), id='support-answer-delivery', replace_existing=True, max_instances=1, coalesce=True)

    for job_id in (
        "general-content-morning",
        "general-content-evening",
        "general-content-recovery",
    ):
        if scheduler.get_job(job_id) is not None:
            scheduler.remove_job(job_id)

    scheduler.add_job(release_free_memory, "interval", minutes=10, id="memory-trim", replace_existing=True, max_instances=1, coalesce=True)
    scheduler.add_job(run_system_diagnostics, "interval", minutes=15, args=(bot, settings, session_factory), kwargs={"run_type": "heartbeat"}, id="system-heartbeat", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(run_system_diagnostics, "interval", hours=4, args=(bot, settings, session_factory), kwargs={"run_type": "full"}, id="system-full-diagnostic", replace_existing=True, max_instances=1, coalesce=True)
    # #565: advisory LIVE-vs-main lag. Admin DMs stay gated by feature_render_live_stale_alerts.
    scheduler.add_job(
        run_render_live_monitor,
        "interval",
        minutes=15,
        args=(bot, settings, session_factory),
        id="render-live-stale-monitor",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        next_run_time=now,
        misfire_grace_time=300,
    )
    if getattr(settings, "feature_management_reports", "OFF") != "OFF":
        scheduler.add_job(send_daily_system_summary, "cron", hour=settings.management_report_hour, minute=settings.management_report_minute, timezone="Europe/Moscow", args=(bot, settings, session_factory), id="system-daily-summary", replace_existing=True, max_instances=1, coalesce=True)
        scheduler.add_job(send_daily_system_summary, "interval", minutes=5, args=(bot, settings, session_factory), id="system-summary-recovery", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    else:
        scheduler.add_job(send_daily_system_summary, "cron", hour=9, minute=30, args=(bot, settings, session_factory), id="system-daily-summary", replace_existing=True, max_instances=1, coalesce=True)
    scheduler.add_job(deliver_project_review_notices, "interval", minutes=1, args=(bot, settings, session_factory), id="project-review-notices", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    if getattr(settings, "owner_supervised_admin_telegram_ids", None):
        scheduler.add_job(deliver_supervised_admin_notices, "interval", minutes=1, args=(bot, settings, session_factory), id="owner-supervised-admin-notices", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(deliver_application_notices, "interval", minutes=1, args=(bot, settings, session_factory), id="application-notices", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(reconcile_vacancies_job, "interval", minutes=30, args=(session_factory,), id="office-vacancy-reconciliation", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(send_configured_event_reminders, "interval", minutes=1, args=(bot, settings, session_factory), id="configured-event-reminders", replace_existing=True, max_instances=1, coalesce=True)
    scheduler.add_job(close_due_event_topics, "interval", minutes=1, args=(bot, settings, session_factory), id="event-topic-auto-close", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(deliver_attendance_notifications, "interval", minutes=1, args=(bot, settings, session_factory), id="event-lifecycle-notifications", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(deliver_requested_certificates, "interval", minutes=1, args=(bot, settings, session_factory), id="event-certificates", max_instances=1, coalesce=True, replace_existing=True)
    scheduler.add_job(scan_ended_events, "interval", minutes=5, args=(bot, settings, session_factory), id="post-event-certificate-review", max_instances=1, coalesce=True, replace_existing=True)
    scheduler.add_job(deliver_pending_event_announcements, "interval", minutes=1, args=(bot, settings, session_factory), id="event-announcement-recovery", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    # #664 OFF until credentials exist; pending AppSetting rows wait safely.
    scheduler.add_job(process_pending_calendar_syncs, "interval", minutes=2, args=(settings, session_factory), id="google-calendar-sync", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(
        recover_event_registration_notices, "interval", minutes=1, args=(bot, settings, session_factory),
        id="event-registration-notice-recovery", replace_existing=True, max_instances=1, coalesce=True,
        next_run_time=now,
    )
    scheduler.add_job(
        recover_owner_exports, "interval", minutes=1, args=(bot, settings, session_factory),
        id="event-owner-participants-xlsx-recovery", replace_existing=True, max_instances=1, coalesce=True,
        next_run_time=now,
    )
    scheduler.add_job(sync_event_wizard_tasks_job, "interval", minutes=1, args=(session_factory, tuple(getattr(settings, 'event_wizard_sync_event_ids', ()))), id="event-wizard-task-sync", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(reconcile_project_scoring_job, "interval", minutes=1, args=(session_factory,), id="project-scoring-reconciliation", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(process_task_squad_notifications, "interval", minutes=1, args=(bot, settings, session_factory), id="task-squad-notifications", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(publish_media_recruitment, "interval", minutes=5, args=(bot, settings, session_factory), id="media-recruitment-opening", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    # Explicit opt-in campaign: fixed recipients and delivery ledger prevent duplicate DMs.
    if getattr(settings, "media_join_dm_campaign_enabled", False):
        scheduler.add_job(publish_media_join_direct_invitation, "interval", minutes=5,
                          args=(bot, settings, session_factory), id="media-recruitment-private-invite",
                          replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(reconcile_media_pipeline_job, "interval", minutes=1, args=(session_factory,), id="media-content-pipeline-reconciliation", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(publish_due_channel_content, "interval", minutes=1, args=(bot, settings, session_factory), id="media-channel-publication", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(post_missing_media_task_cards, "interval", minutes=1, args=(bot, settings, session_factory), id="media-task-cards", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(process_media_chat_automation, "interval", minutes=1, args=(bot, settings, session_factory), id="media-chat-automation", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(run_reactivation_cycle, "interval", hours=1, args=(bot, settings, session_factory), id="participation-reactivation", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    # Pause-end and observer check-ins: service existed but was never wired.
    scheduler.add_job(
        process_participation_mode_notifications,
        "interval",
        minutes=15,
        args=(bot, settings, session_factory),
        id="participation-mode-notifications",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        next_run_time=now,
    )
    scheduler.add_job(complete_verification_campaigns_job, "interval", minutes=5, args=(session_factory,), id="community-verification-expiry", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(send_monthly_development_reminders, "cron", hour=18, minute=0, args=(bot, settings, session_factory), id="my-vector-monthly-reminders", replace_existing=True, max_instances=1, coalesce=True)
    scheduler.add_job(book_club_daily_job, "cron", hour=19, minute=0, timezone="Asia/Yerevan", args=(bot, settings, session_factory), id="book-club-daily", replace_existing=True, max_instances=1, coalesce=True)
    scheduler.add_job(run_editorial_queue, "interval", minutes=5, args=(bot, settings, session_factory), id="book-club-editorial-recovery", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(launch_catalog_job, "interval", minutes=30, args=(bot, settings, session_factory), id="public-catalog-launch", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(publish_literature_launch, "interval", minutes=5, args=(bot, settings, session_factory), id="literature-opening-recovery", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(publish_literature_channel_launch, "interval", minutes=5, args=(bot, settings), id="literature-channel-opening", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(send_literature_admin_digest, "cron", hour=20, minute=0, args=(bot, settings, session_factory), id="literature-admin-digest", replace_existing=True, max_instances=1, coalesce=True)
    scheduler.add_job(resume_broadcasts, "interval", minutes=1, args=(bot, settings, session_factory), id="admin-broadcast-resume", replace_existing=True, max_instances=1, coalesce=True)

    scheduler.add_job(
        run_daily_public_content,
        "interval",
        minutes=5,
        args=(bot, settings, session_factory),
        id="era-daily-public-content",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        next_run_time=now,
    )

    scheduler.add_job(
        enforce_general_chat_writable,
        "interval",
        minutes=5,
        args=(bot, settings, session_factory),
        id="general-chat-writable-access",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        next_run_time=now,
    )

    scheduler.add_job(open_weekly_pulses_job, "interval", minutes=5, args=(bot, settings, session_factory), id="leadership-weekly-pulse-open", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(check_weekly_pulses_job, "interval", minutes=5, args=(bot, settings, session_factory), id="leadership-weekly-pulse-due", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(sync_leaders_task_cards, "interval", minutes=1, args=(bot, settings, session_factory), id="leaders-task-card-sync", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(run_leaders_task_reminders, "interval", minutes=5, args=(bot, settings, session_factory), id="leaders-task-reminders", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(close_completed_working_topics, "interval", minutes=5, args=(bot, settings, session_factory), id="leaders-working-topics-close", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(sync_leaders_hq_pin, "interval", minutes=15, args=(bot, settings, session_factory), id="leaders-hq-pin-sync", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(send_leaders_monday_summary, "cron", day_of_week="mon", hour=9, minute=0, timezone="Asia/Yerevan", args=(bot, settings, session_factory), id="leaders-monday-summary", replace_existing=True, max_instances=1, coalesce=True)
    scheduler.add_job(send_daily_admin_action_digest, "cron", hour=getattr(settings, "management_report_hour", 9), minute=getattr(settings, "management_report_minute", 0), timezone="Asia/Yerevan", args=(bot, settings, session_factory), id="admin-daily-action-digest", replace_existing=True, max_instances=1, coalesce=True)

    scheduler.add_job(setup_general_topics, "interval", minutes=5, args=(bot, settings, session_factory), id="general-forum-setup", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(setup_media_topics, "interval", minutes=5, args=(bot, settings, session_factory), id="media-forum-setup", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(expire_game_rooms, "interval", minutes=1, args=(session_factory, bot), id="era-games-expiry", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(publish_games_launch, "interval", minutes=5, args=(bot, settings, session_factory), id="era-games-launch", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
    scheduler.add_job(publish_directions_announcement, "interval", minutes=5, args=(bot, settings), id="directions-one-time-announcement", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)

    scheduler.add_job(setup_leaders_topics, "interval", minutes=5, args=(bot, settings, session_factory), id="leaders-forum-setup", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)

    scheduler.add_job(archive_due_cycles, "interval", minutes=5, args=(bot, settings, session_factory), id="pulse-weekly-archive", replace_existing=True, max_instances=1, coalesce=True, next_run_time=now)
