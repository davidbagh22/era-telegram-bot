from __future__ import annotations

from enum import StrEnum

from app.config import Settings


class Feature(StrEnum):
    SUPPORT_THREADS = "support_threads"
    AUCTIONS = "auctions"
    REWARDS = "rewards"
    ERA_PRO = "era_pro"
    SURVEYS = "surveys"
    VECTOR = "vector"
    REFERRALS = "referrals"
    MEDIA = "media"
    ROLE_RECRUITMENT = "role_recruitment"
    EXPERTS = "experts"
    GOALS_2027 = "goals_2027"
    LITERATURE = "literature"
    OPPORTUNITIES = "opportunities"
    BADGES = "badges"


_FEATURE_ATTR: dict[Feature, str] = {
    Feature.SUPPORT_THREADS: "feature_support_threads",
    Feature.AUCTIONS: "feature_auctions",
    Feature.REWARDS: "feature_rewards",
    Feature.ERA_PRO: "feature_era_pro",
    Feature.SURVEYS: "feature_surveys",
    Feature.VECTOR: "feature_vector",
    Feature.REFERRALS: "feature_referrals",
    Feature.MEDIA: "feature_media",
    Feature.GOALS_2027: "feature_goals_2027",
    Feature.ROLE_RECRUITMENT: "feature_role_recruitment",
    Feature.LITERATURE: "feature_literature",
    Feature.OPPORTUNITIES: "feature_opportunities",
    Feature.BADGES: "feature_badges",
}


def feature_mode(settings: Settings, feature: Feature) -> str:
    return str(getattr(settings, _FEATURE_ATTR[feature], "OFF")).upper()


def feature_enabled(settings: Settings, feature: Feature, telegram_id: int | None = None) -> bool:
    """Return participant visibility for one optional module.

    TESTERS is deliberately independent from admin status. The caller passes a
    Telegram id and an explicit tester list grants visibility. Support uses
    its separate SUPPORT_THREAD_TESTER_IDS to isolate this rollout.
    Experts (#616) uses a dedicated boolean gate defaulting to False.
    """

    if feature == Feature.EXPERTS:
        return bool(getattr(settings, "experts_platform_enabled", False))

    mode = feature_mode(settings, feature)
    if mode == "ALL":
        return True
    if mode == "OFF":
        return False
    testers = settings.support_thread_tester_ids if feature == Feature.SUPPORT_THREADS else settings.feature_tester_ids
    return telegram_id is not None and telegram_id in set(testers)


def visible_features(settings: Settings, telegram_id: int | None = None) -> dict[str, bool]:
    return {
        feature.value: feature_enabled(settings, feature, telegram_id)
        for feature in Feature
    }
