# ERA bot and Mini App handoff

- Main = `df0cc21` (#771 merged); Bot checks run `46904550863` is in progress (2/5 SUCCESS, 3/5 pending). Render still LIVE on `cd207982` via `dep-dc81q8ajnfac73b13e6g`; automatic checksPass deploy of `df0cc21` is pending. Do not manually deploy.
- Current PR (`cursor/main-e2e-fix-200e`, no DB migration): event "today" follows Yerevan (`event_local_today()`), not UTC `date.today()`. Between 00:00–04:00 Yerevan the Афиша/bot listing kept yesterday's events, sorted them first, and the Mini App showed them «Завершено» without a registration button (this failed `layout_matrix` in CI). Same day used for the calendar horizon, history split, draft default date and the selfie day check. Task deadlines (UTC instants) are converted to Yerevan before calendar/history dates. WebKit pause E2E now waits for the pending pause to commit before sampling.
- Prior PR #748 (merged): iPhone Home «Орбита» motion recovery, clear Играет/Пауза/Статика toggle, reduced-motion notice, WebKit E2E project.
- Prior PR #759 (`cursor/admin-sections-dd6d`, merged): admin regrouped into 4 topic tabs — **Аналитика** (start page; «Нужно внимание» on top, then «Сейчас», period blocks, lazily mounted detailed analytics/exports), **События** (create, cards/participants/attendance/remove, moderation, activities, photo proofs, certificates, latest registrations), **Рассылки** (compose, history, chats, greetings, channel, autocontent, surveys), **Люди** (participants, applications, verification, tasks, leaders chat, roles/offices/structure, projects, opportunities). Old `adminSection` deep links redirect; «Все инструменты» lists every function with its section. Shared `AdminSection` components, Russian statuses/dates (`adminFormat.ts`), role labels filtered from interest recommendations, Telegram collapsed-sheet bottom offset. Spec: store `docs/admin-restructure-spec.md`.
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


## Current Literature audit — 2026-12-02
- The daily scheduler is registered for 19:00 Asia/Yerevan; bounded Render logs show it invoked/completed through 1 Dec, but do not prove Telegram delivery. The default 48-day series from 10 Oct ended on 26 Nov; after that `publication_number()` returns `None` and no missed days are replayed.
- Exact day/chat/rendered-content approval, preview, approve/revoke and editor status already exist in `/literature_admin`; editorial posts use a separate exact revision/date/target approval. #771 is merged and prevents the participant screen from claiming a blocked issue is scheduled.
- Actual start-date override, approval rows, editorial enabled/paused state, topic binding, subscriber count and last delivery receipt/message ID remain BLOCKED by the production PostgreSQL IP allowlist. Do not change the allowlist or perform sends/backfill/retries. #734 remains publish-gated OFF and owns overlapping literature files; #768 requires a human-confirmed real topic ID.
- After #734 settles, expose the issue-48 receipt/message ID in the completed-series editor status and add a read-only regression test.