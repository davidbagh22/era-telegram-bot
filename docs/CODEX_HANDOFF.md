# ERA bot and Mini App handoff

- LIVE tip = `399ce84` (#746 short bot menu + light admin home, after #742–#745). `/health` + `/ready` ok; single Alembic head `0070_user_ui_preferences`.
- Current PR (`cursor/admin-ui-and-leaders-chat-dd6d`, no DB migration): fixes leaders-chat task delivery routing (`tasks` forum topic + explicit delivery failure feedback + safe `retry_delivery` respecting `review_required`), rebuilds `AdminBottomNav` on a fixed 5-column grid without active-pill overflow or label clipping at 320–430px, adds explicit field labels + contained `datetime-local` inputs + inline chat destination chips on task creation forms, and cleans up Admin Analytics (symmetric 2×2 export buttons, Russian date ranges, compact KPI tiles with consolidated methodology disclosure, collapsed source/pulse technical diagnostics).
  - Follow-up in same PR: admin bottom nav is portaled to `body` (page entrance animation no longer displaces it) and every admin page pads its bottom by the measured nav height + safe area; project/workcenter task forms got visible labels; iPhone WebKit spec `admin_scroll_webkit_ios.spec.ts` (CI installs webkit).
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
