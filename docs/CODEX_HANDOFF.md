# ERA bot and Mini App handoff

- LIVE tip = `399ce84` (#746 short bot menu + light admin home, after #742–#745). `/health` + `/ready` ok; single Alembic head `0070_user_ui_preferences`.
- Current PR (`cursor/admin-sections-dd6d`, no DB migration): admin regrouped into 4 topic tabs — **Аналитика** (start page; «Нужно внимание» on top, then «Сейчас», period blocks, lazily mounted detailed analytics/exports), **События** (create, cards/participants/attendance/remove, moderation, activities, photo proofs, certificates, latest registrations), **Рассылки** (compose, history, chats, greetings, channel, autocontent, surveys), **Люди** (participants, applications, verification, tasks, leaders chat, roles/offices/structure, projects, opportunities). Old `adminSection` deep links redirect; «Все инструменты» lists every function with its section. Shared `AdminSection` components, Russian statuses/dates (`adminFormat.ts`), role labels filtered from interest recommendations, Telegram collapsed-sheet bottom offset. Spec: store `docs/admin-restructure-spec.md`.
- Prior PR #758 (merged): leaders-chat task delivery routing + retry, admin nav portal + measured bottom padding, labelled task forms, iPhone WebKit scroll spec.
- Prior PR (`cursor/admin-command-center-6c4a` / #757, merged on `main`): Admin Command Center on Mini App admin home (5-tab admin shell, quick actions, analytics hub, decision queue) plus bot admin hub quick buttons.
- Shipped on prior tip chain (not VERIFIED unless noted):
  - #725 feedback eligibility (#585)
  - #726 activity proof commit-before-notice (#529)
  - #727 waitlist points (#513)
  - #728 E09 channel approval UI/commands — **DEPLOYED**; real authorized approval workflow acceptance still open → not VERIFIED
  - #729 anniversary activation + GCal adapter OFF + #582 shared-read docs
- #669 / F01 anniversary: OWNER_RENDER_ACTIVATE on Render writes `ACTIVE_KEY` and scheduler delivers initial posts (past reminder slots skipped). Admin `/activate_anniversary2026` + `/anniversary2026_status` available. **DEPLOYED**, not VERIFIED — channel receipts on @era_leaders1 / announcements topic required before VERIFIED.
- #664 Google Calendar: adapter DEPLOYED, default OFF until Render `GOOGLE_CALENDAR_*` secrets; durable outbox on publish/edit/cancel.
- #582: owner-approved shared-read for media-hub; writes area-scoped (documented + tests).
- Still blocked for full VERIFIED: E14 device/role evidence, E13 #364 legal human, #616 expert platform, GCal credentials. Do not invent legal or device acceptance.
- Campaign/media DM flags remain off unless separately enabled.
- Bot + Mini App task list tidy: expired tasks excluded from open lists & claims with deadline-aware `overdue` status; template media tasks resolve and store real event/project titles & dates; grouped paginated lists in Bot (`cabinet:tasks` / `tasks:list:*`) and Mini App (`TasksTab`).
