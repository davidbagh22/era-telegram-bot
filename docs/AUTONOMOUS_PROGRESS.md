# CURRENT AUTONOMOUS STATE — 2026-12-02 18:34 Asia/Yerevan

Run ID: 2026-12-02-literature-audit-771-merge
Updated: 2026-12-02 18:34 Asia/Yerevan
Main SHA: df0cc21a3a1722a6014963be63124823df73213b
Main Bot checks: run 46904550863 — 2/5 SUCCESS, 3/5 IN_PROGRESS (test, e2e, postgres-migration); do not treat as green yet.
Render LIVE SHA: cd207982091858dfdede46a180237a4c8722ee11, deploy dep-dc81q8ajnfac73b13e6g LIVE. Automatic checksPass deploy for df0cc is pending; no manual deploy.
Готовность: 3/41 VERIFIED = 7,3%; человеческая и device-приёмка не добавлена.
Ветка / PR: docs/refresh-bot-miniapp-audit-20261202 / #762. The live GitHub PR head is authoritative; this file deliberately does not repeat its own head SHA.

## Последний подтверждённый результат
- #771 merged with expected head 8fd6c7dd55eebbca4969754106b1cf2d80866819 → main df0cc21a3a1722a6014963be63124823df73213b. PR CI 6/6 SUCCESS; Codex review had no findings on the exact PR head. Participant Literature home now says «запланирован» only when `would_public_send` is true; otherwise it shows the exact blocker and archive fallback. No scheduler, approvals, deliveries, subscriptions, roles, DB rows or Telegram sends changed.
- #771 main Bot checks are still running. Render continues serving cd207 until checksPass for df0cc completes.

## Литература — причина и предел доказательств
- Scheduler registration is present: `book-club-daily` at 19:00 Asia/Yerevan and `book-club-editorial-recovery` every 5 minutes. Bounded Render logs recorded `daily_job` invoked/completed at 19:00 on 26 Nov–1 Dec; this proves invocation, not a Telegram send.
- With the default start date 2026-10-10, the 48-day series reaches issue 48 on 2026-11-26. From 2026-11-27, `publication_number()` returns `None`; the job intentionally does not catch up missed days. On 2026-12-02 the default calendar is day 54. This explains why no new daily-series issue is scheduled after 26 Nov.
- Earlier gaps remain possible: each daily issue needs an exact date + general-chat + rendered-text digest approval. If the editorial queue is enabled (even paused or empty), `run_editorial_queue` takes precedence and skips the 48-issue job. Topic unavailability or an uncertain/conflicting delivery receipt also stops delivery. The production start-date override and editorial flag are not readable from the current connector.
- Main already has `/literature_admin`: preview of date/text/chat/topic, active subscriber count and status; exact-version/day approval and revoke for the 48-issue series; separate exact date/chat/content/rendered-text approval for editorial posts. Editing a draft changes its revision and requires re-approval. This is source-level evidence, not live Telegram acceptance.
- Actual production `book_club_start_date`, approval rows, editorial settings, general-chat/topic binding, eligible subscription count, last successful message ID and `NotificationDelivery` receipts remain BLOCKED by the existing PostgreSQL IP allowlist. Do not change it. No send, backfill, retry, approval, topic binding or production data mutation was attempted.
- `series_status()` currently reports «Серия завершена» after issue 48, but that completed-series branch does not expose the issue-48 delivery receipt/message ID to the editor. Safe follow-up after the active literature PR settles: add a read-only last-issue receipt to the completed status and a regression test. Do not touch the overlapping literature service/editor files while #734 is active.

## Активные PR и блокеры
- #734: 48-laws content preparation, publish flag default OFF; overlaps `book_club_service.py` and `literature_editor.py`. Do not edit those files in parallel and do not enable/publish the new series.
- #768: manual reconciliation of an existing `creating` general-topic claim; keep DRAFT until an authorized human supplies the real Literature thread ID from its Telegram link. The command has not been run in production.
- Production DB read-only inspection remains blocked by the existing PostgreSQL IP allowlist. Telegram Desktop is not authenticated; distinct real roles and iOS/Android acceptance remain BLOCKED.
- No test users, registrations, points, real messages, retries, queue edits, secret changes or database writes.

## Следующее конкретное действие
1. Wait for main run 46904550863 to finish. If all required checks succeed, confirm automatic Render LIVE on exact SHA df0cc21a3a1722a6014963be63124823df73213b and verify /health + /ready.
2. Then re-read #734/#768 exact heads and CI/review. After #734 no longer owns the overlapping literature files, add the completed-series receipt display/test described above. Keep all real-delivery facts BLOCKED until a permitted read-only DB path or authenticated editor evidence exists.

## Historical checkpoint — 2026-12-02 14:36 Asia/Yerevan (superseded)

# CURRENT AUTONOMOUS STATE — 2026-12-02 14:36 Asia/Yerevan

Run ID: 2026-12-02-spyfall-regression-and-literature-audit
Updated: 2026-12-02 14:36 Asia/Yerevan
Main SHA: c427f8732a2da4db800769cb3d873af87ef37661
Main CI: run 46863420658 — in_progress; 3/5 jobs SUCCESS, 2 IN_PROGRESS.
Render LIVE SHA: dad8d92b1bf24745aa4462ec070136e7b81a34be (deploy dep-dc7unh4ipgvc73e1mgq0, LIVE; this is the previous main, not c427f873).
/ready: Render request logs show repeated GET /ready 200 OK from 2026-12-02 10:48:02Z through 10:48:42Z on instance srv-d91r1j7avr4c73fs8h00-hrglf, serving the prior LIVE SHA dad8d92. This does not verify /ready on c427f873 until its deploy is LIVE.
Готовность: 3/41 VERIFIED = 7,3% (latest accepted registry baseline); this run adds no human/device acceptance.
Ветка / PR: docs/refresh-bot-miniapp-audit-20261202 / #762. Latest surface-map content commit before this checkpoint was 30b92b5a902d3b7138a79e9843fe2e9d00c2de83; do not treat embedded SHA as the live PR head. Always re-read GitHub PR metadata before CI/review/merge gates.
Кнопки: docs/BOT_BUTTON_SURFACE_MAP.md сверена с main c427f873. Реальный router name — emergency_navigation; 32 legacy labels имеют зарегистрированный handler по тесту, 11 точных соответствий закреплены отдельно. Полная семантическая матрица 32/32 и Telegram old-message acceptance остаются IN PROGRESS/BLOCKED.

Последний результат: #767 merged with expected head 1deba314e642946c1d46340b373ec92d7d859249 -> main c427f8732a2da4db800769cb3d873af87ef37661. Test-only additions: host departure transfers lobby ownership, final player closes lobby, <4 players cannot start/DM roles, stale room token cannot mutate replacement room. PR Bot checks 5/5 SUCCESS, Tests 1/1 SUCCESS, Codex review clean on exact head. No production users/games/roles/points/messages changed.
Литература:
- main source registers book-club-daily at 19:00 Asia/Yerevan and book-club-editorial-recovery every 5 minutes.
- The 48-day series from 2026-10-10 reaches issue 48 on 2026-11-26; from 2026-11-27 publication_number() returns None and no catch-up occurs. Before the end, each send also requires exact date + general chat + rendered-content digest approval; enabled editorial queue can take precedence even while paused/empty.
- Exact last successful message_id, first actual missed issue, production start-date/approval/editorial settings, topic binding, subscribers and delivery receipts remain BLOCKED: read-only PostgreSQL access is denied by the existing IP allowlist. Fresh Render logs now confirm APScheduler invoked daily_job at 19:00 Asia/Yerevan on Nov 25–Dec 1 and reported "executed successfully"; that proves invocation only, not a Telegram send, because the function has no branch-specific business log. No allowlist, settings, subscriptions, receipts, queues or messages changed.
- #734 remains open and overlaps the literature service/content. Do not edit those files in parallel; no new series/publication without explicit owner approval.
Игры / навигация:
- #763–#766 are merged on main; #767 adds regression coverage only. Static/source tests do not establish a completed real Telegram game.
- Real Telegram roles and iOS/Android acceptance remain BLOCKED until an authenticated Telegram session and distinct real roles/devices are available.
Безопасность:
- #739 remains an existing open P0 authorization fix. Its branch is stale relative to current main and overlaps app/api/v1/leader.py and app/services/task_service.py; do not merge or overwrite. Reconcile that same branch with a three-way conflict-safe update, then rerun exact-head CI and independent review.
Активные блокеры:
- Main CI run 46863420658 must finish successfully before checksPass can deploy c427f873.
- PostgreSQL allowlist and Render log retrieval block factual production literature receipts.
- Telegram Desktop QR login blocks real role/device acceptance.
Следующее конкретное действие: finish CI and Codex review on the live #762 HEAD returned by GitHub; in parallel verify main CI 46863420658 for c427f8732a2da4db800769cb3d873af87ef37661. If main checks pass, verify automatic Render LIVE on the same SHA and /health + /ready; then continue existing #739 with a three-way-safe restack.
Неизменные ограничения: no production sends/backfill, no DB writes, no allowlist or secrets changes, no test users/points/registrations, no Mafia, no replays of uncertain deliveries.


---

## Historical audit snapshots

The entries below are retained for traceability. Their embedded SHA values, statuses and next steps are point-in-time records, not current state. Always read live GitHub PR/main metadata and Render deploy history before acting.

## Historical checkpoint — 2026-12-02 early run (superseded by the current block above)

Run ID: 2026-12-02-literature-navigation-audit
Updated: 2026-12-02
Main SHA: ad435da80b966b2d5037b575c263f011572094c7
Render LIVE SHA: 2ce6e86c9d9cf2ca7fc309b01569d62afb7fe070 (deploy dep-dc65qkoae00c73ff46bg, status LIVE; Render auto-deploy trigger checksPass)
/ready: не перепроверен в этом запуске; LIVE SHA не совпадает с main.
Готовность: 3/41 VERIFIED = 7,3% по последней синхронизации реестра ниже; в этом запуске новых VERIFIED нет.
Выпущено: latest confirmed Render deploy #757; main includes #748 and later changes but is not LIVE.
В разработке: #734 literature content prep; #761 main E2E repair; #762 docs/navigation/checkpoint audit; #763 Spyfall callback integrity.
Заблокировано: main Bot checks E2E failure; production DB read-only via Render MCP blocked by PostgreSQL IP allowlist; real Telegram/iOS/Android acceptance blocked by unauthenticated Telegram Desktop QR.
Текущая задача: установить причину остановки ежедневной литературы и не допустить небезопасного backfill/повторной отправки.
Ветка / PR: docs/refresh-bot-miniapp-audit-20261202 / #762; последний наблюдавшийся до этой записи HEAD 59d73d05d34cf23ffa2b2d7820ebd9207574ec93 — ИСТОРИЧЕСКИЙ. Эта контрольная запись сама продвигает ветку; перед любым merge/check gate обязательно заново читать live head из GitHub PR metadata.
Последнее действие: проверены текущие scheduler/service/editor источники, Render deploy history, main CI и открытые PR; сохранён аудит-комментарий в #649; обновлены README и карта кнопок в #762.
Результат тестов: #762 Bot checks/Tests выполнялись на HEAD 59d73d0; Codex review завершён с P2 finding о self-reference SHA в checkpoint. Эта запись помечает SHA историческим; после commit требуется новый CI/review на live HEAD. #763 — 6 checks queued/in progress на HEAD 17fde309; Codex review summary пока показывает старый HEAD 8b8a718, хотя запрос на 17fde309 отправлен. #761 — 6/6 PR checks SUCCESS на HEAD 9e2bf1b, но Codex review finding о UTC task.deadline.date() был на более раннем HEAD 761b025 и требует повторной проверки/закрытия. #734 — 6/6 checks SUCCESS и чистый Codex review на HEAD b72368b, но ветка diverged: 3 ahead / 17 behind main; не редактировать и не restack без Cursor-исполнителя.
Следующее конкретное действие: после commit этой контрольной записи заново получить live HEAD #762 из GitHub, дождаться CI и Codex review на этом exact SHA; merge не выполнять, пока main E2E blocker #761 не закрыт.
Активные блокеры:
- Main Bot checks run 46522117592 FAILED (E2E); Render auto-deploy остаётся на checksPass, поэтому main SHA не выпущен. Production read-only smoke 46645573895 и backup 46702115752 успешны.
- PR #761 head 9e2bf1b1a90e5324815b2c2d606e6d995cb2be58: 6/6 checks SUCCESS; finding о нормализации UTC task deadlines нужно проверить на актуальном HEAD до merge.
- PR #734 head b72368bbaf5135d12e17e2edfc3559eaee61f9c8: 3 ahead / 17 behind main; активная Cursor-работа по литературе, не создавать конкурирующую реализацию.
- PostgreSQL era-postgres read-only query отклонён из-за IP allowlist. Не менять allowlist и не использовать внешнее подключение; фактические AppSetting approvals, editorial config, topic binding, subscription count и NotificationDelivery receipts пока не подтверждены.
- Telegram Desktop показывает QR вход; реальные ролевые/mobile сценарии не VERIFIED.
Литература:
- book-club-daily зарегистрирован в app/services/system_scheduler.py на 19:00 Asia/Yerevan; book-club-editorial-recovery — каждые 5 минут.
- daily_job требует approval точных даты, чата и digest выпуска; missed days не догоняются. Если editorial queue enabled (включая paused/empty), она перехватывает daily slot.
- #649 merged 2026-11-02 21:05 UTC. Следующий календарный слот был 2026-11-03 19:00 Asia/Yerevan (№25 при старте 2026-10-10); это первая возможная точка пропуска по коду, но факт пропуска/последний receipt не подтверждён из-за недоступности production DB и отсутствия бизнес-событий в выбранных Render log windows.
- Main уже содержит /literature_admin, preview, точный approve/revoke и status. PR #734 добавляет отдельный preview следующего 48-law analysis и publish flag OFF; не включать и не публиковать без отдельного разрешения.
- В этом запуске не менялись production settings, роли, подписки, баллы, очереди, сообщения или пользовательские данные.
Игры:
- Статическая проверка Spyfall нашла дефект: private callback spy:answer не проверял status комнаты, поэтому старый DM-кнопочный callback мог переписать уже завершённый результат; также принимался отрицательный индекс. В PR #763 добавлены блокировка/refresh строки, active-state guard, проверка формы/index и регрессионные тесты.
- GAME_CARDS показывал 3–8 игроков, при том что runtime MIN_PLAYERS/MAX_PLAYERS = 4–12; исправлено в #763.
- PR #763 branch fix/spyfall-stale-guess-callback-20261202, HEAD 17fde3097257e92139b292aff7ccf82caf974916; CI и review ещё не завершены. Production не менялся; live Telegram flow остаётся BLOCKED.

Навигация / кнопки:
- Проверено: Mini App реально монтируется на /app/ в app/webapp.py; Vite base /app/; App.tsx поддерживает актуальные hash routes и query/startapp deep links.
- Persistent reply keyboard — ровно «🔥 Открыть ЭРА» и «❓ Помощь»; роль-зависимые пункты находятся в inline Help/Admin hubs.
- LEGACY_REPLY_BUTTON_TEXTS — инвентарь 32 старых подписей, не гарантия одного общего handler. persistent_navigation_router ловит только MENU_BUTTONS и Help aliases; полная матрица 32 подписей остаётся IN PROGRESS.
- #762 обновляет README и docs/BOT_BUTTON_SURFACE_MAP.md; реальная Telegram/role/device приёмка остаётся BLOCKED.
Незавершённые безопасные задачи: завершить #762 CI/review на live HEAD; завершить #763 CI/review и выпустить только после обязательных проверок; затем статически сопоставить 32 legacy labels с handlers и продолжить аудит игровых callback/DM/group flow; отдельно проверить #734 после restack Cursor.
Требуется решение владельца: предоставить авторизованную Telegram Desktop сессию и тестовые аккаунты нужных ролей для реальной приёмки; не требуется и не запрашивается изменение DB allowlist.

---
# ТЗ ЭРА — довести бота и Mini App до «ПОЛНОСТЬЮ ГОТОВ»
Утверждено владельцем 15.11.2026. Работать по этому ТЗ и существующему реестру, без нового параллельного проекта.

## Результат и критерий остановки
Статус «ПОЛНОСТЬЮ ГОТОВ» разрешён только когда каждый согласованный сценарий реализован, выпущен и подтверждён проверкой, а открытых блокеров готовности нет. Закрытие старого PR, успешный CI и HTTP 200 сами по себе не являются приёмкой функции. При блокере фиксировать точную причину и продолжать независимую безопасную работу. Не обещать непрерывную работу между запусками; существующая почасовая задача продолжает с этой контрольной точки.

## Объём
1. Регистрация и возобновление заявки, согласование, авторизация, роли и приватность.
2. Мероприятия: создание/редактирование/фото/видимость, публикация, запись, вместимость, очередь, отмена, QR, посещаемость и однократные баллы.
3. Mini App: русские тексты, понятное меню, задачи на главном экране, аккуратное портфолио, PDF в чат; iPhone/Android, пустые состояния и ошибки.
4. Задачи/проверка/возврат/файлы/сроки, медиа и восемь тем, календарь, материалы, панель руководителей, Пульс и Мой вектор.
5. Аналитика по реальным данным, сертификаты, проекты, FAQ, игры без мафии, литературный клуб, согласованные цитаты и рассылки.
6. Согласованные ранее годовщина/гостевая запись/напоминания (#669), интеграция Google Calendar (#664) и экспертная платформа (#616). Не считать частичный payload-builder законченной интеграцией.
7. PostgreSQL, Redis, планировщик, очередь доставки, резервное копирование и изолированное восстановление. Очистка только доказанно ненужного кода/воспроизводимого мусора.

## Порядок выполнения
- Сначала блокирующий CI и P0 безопасности/потери/дублирования данных, затем готовые безопасные PR, надёжность очередей, основные функции, интерфейс и оставшиеся согласованные интеграции.
- Для каждого блока: текущий main/PR/блокировки → минимальное исправление → точечный тест → commit/push в существующий PR → полный CI на точном HEAD → review → merge с expected SHA → CI main → автоматический Render LIVE того же SHA → health/ready/связанные сценарии.
- Во время CI выполнять независимую задачу. Конфликт разрешать с сохранением актуального main, истории и чужих изменений. Не создавать повторных реализаций и PR для одного отчёта.
- Каждому требованию присвоить один статус: NOT STARTED / IN PROGRESS / CODE COMPLETE / DEPLOYED / VERIFIED / BLOCKED. Хранить ссылку на тест/PR/SHA/фактическое подтверждение и следующую конкретную задачу.
- Существующий реестр и согласованные дополнительные эпики — единый объём приёмки; не выдавать старые проценты за текущую готовность.

## Проверка перед финальным статусом
- Все обязательные CI успешны, активный production соответствует проверенному main.
- Пройдены сценарии участника, руководителя и администратора, включая отказ в чужом доступе, повторный запрос/QR, закрытую запись, ожидание/отмену, повторный callback и сбой сети.
- Подтверждены реальные Telegram и мобильные сценарии разрешёнными действиями; тестовые аккаунты, баллы, регистрации и рассылки в production не создавать.
- Нет необработанных исключений в ограниченной выборке журналов; затем подтверждено согласованное окно наблюдения. Планировщик и хранилища доступны, восстановление резервной копии проверено отдельно.
- Для неопределённых доставок есть безопасный статус и понятное ручное разбирательство; автоматической повторной отправки нет.
- Все зависимости от согласий, реальных ролей, учётных записей внешних сервисов и правовой приёмки явно закрыты. Если доступ недоступен — BLOCKED, не VERIFIED.

## Неизменные ограничения
Не удалять реальные данные, очереди, retry/dead-letter, баллы, роли, регистрации и историю. Не менять секреты, критические настройки, защиту веток; не обходить CI/review. Не повторять uncertain-доставки. Публиковать только конкретно согласованные материалы; запрет на повторную публикацию «Траектории открытий» 31.10.2026 сохраняется. Не включать мафию. Не подменять документы/согласия/доказательства вымышленными.

## Контрольная точка и отчёт
Этот файл + существующая почасовая задача 6adcbd42ede08191a5c0a946e4147b52. После результата сохранять текущий SHA, PR, тесты, LIVE, блокер и следующий шаг. Итог до 10 строк: что исправлено/выпущено/проверено, что осталось и точное продолжение. «ПОЛНОСТЬЮ ГОТОВ» — только после выполнения всех критериев выше.

## Продолжение 17.11.2026
- Готово в main: ranks/afisha UX, product waves 1–4, certs/media, portfolio PDFs, project covers, portfolio visual v2.
- ERA 2.0 stack CODE COMPLETE on tip: #676 UX + #677 auto-archive/media/certs + #679 welcome chats + PRO/RU cleanup — restacked onto latest main.
- Блокеры: Telegram acceptance (E14); need CI after force-push.
- Следующая: CI green → merge #679 (includes downstack) → LIVE verify.

## Продолжение 16.11.2026
- C06: уточнён текст на включительных границах 24 и 3 часа. Существующий 3h opt-in сохранён. Приёмка доставки в реальном media-чате открыта.
- Базовый main и Render LIVE: ab0c628, Bot checks [43764677578](https://github.com/davidbagh22/era-telegram-bot/actions/runs/43764677578), production smoke [43913145798](https://github.com/davidbagh22/era-telegram-bot/actions/runs/43913145798) успешны.

- #672: исправление текста C06 выпущено, CI PR 6/6, main 5/5, Render LIVE 42a3cd0, /health и /ready 200.
- E11 / #484: публичная афиша использует явный allowlist статусов и общий fail-closed MIME-фильтр; DRAFT/PENDING/CANCELLED/unknown остаются 404 (согласовано с #486). Следом CI и ревью точного HEAD #484.

## Продолжение 15.11.2026
- #500 merged after exact 6/6 and independent review -> main 30edfeb2b91df72d8789b339f4ea07a66d31ed51. Main CI / automatic LIVE pending.
- #491 source + all six CI passed on bcb4e67; independent review clean. Reconciled progress conflict with #500; require new-head CI. Four extracted accounting cases and syntax compile PASS.
- Real Telegram acceptance blocked: native app displays QR login, no authenticated session. No real users/messages/registrations changed.

## CI repair — 2026-11-15 22:52 Asia/Yerevan
- Full CI found an unrelated aiogram compatibility failure: test_group_commands_accept_bot_mention mock lacks Bot.usernames(). Add empty async usernames to preserve foreign-bot rejection. No production command filter changed. #653 run 43747336912: 2606 passed, one fixture failure; all other jobs passed. Apply the same fixture repair on #500/#653; exact-head full CI must rerun. Main #605 automatic rollout remains gated.

## FAST CLEANUP — 2026-11-15 (run cleanup-500-653-20261115)
- Closed 34 obsolete checkpoint-only PRs and duplicate #661; branches/commits retained. #580 kept because it contains a separate reconciliation procedure.
- #605 reviewed at 8f890855, all 6 checks successful, merged with expected SHA -> main 72c9ccfbd69611334d780c2d44ed7e97281ed4ee. Owner UTC decision is recorded in PR description. Main CI and automatic LIVE verification pending.
- Last confirmed Render LIVE: 747b33b2685b5a7c24ec573eaa58e9f241f88ef2. Scheduled smoke 43730856640 PASS including health/ready. PostgreSQL and persistent Redis available, scheduler jobs successful; ERROR sample 17:30–18:32 UTC empty. Old free Redis suspended; do not delete.
- #653 conflict resolved against main; malformed GitHub check collections now produce UNVERIFIED instead of crashing. Commit 40e9468095b98e8002876deea2a72b95370438b0; local 2 tests / 8 malformed inputs PASS; CI in progress. Schedule integration and independent review remain.
- #500 reconciled with current main: malformed reminder configuration skipped as a whole, never salvaged into partial sends. Valid integer thresholds retain semantics; no arbitrary one-year cap. Reject values exceeding PostgreSQL receipt Integer. Existing delivery keys/receipts untouched. Isolated extracted parser: 6 unittest tests PASS; full app CI pending.
- Remaining PR blockers: #670/#660/#578/#589/#491/#486/#484/#468/#467 conflict with main and have delivery/privacy/acceptance gates; #665 is only a payload builder, missing authorized Calendar adapter/outbox; #364 legal acceptance; #580 historical reconciliation procedure review.
- Existing enabled hourly automation 6adcbd42ede08191a5c0a946e4147b52 retained, no duplicate. Local dirty workflow edits preserved. No production data, queues, secrets or settings changed.
- Next: finish exact-head CI/review #500 and #653, confirm #605 main CI + automatic exact LIVE, then guarded release of safe fixes. Telegram/mobile role acceptance still unverified.

# ЭРА — автономная разработка

Актуальная контрольная точка — [CODEX_HANDOFF.md](CODEX_HANDOFF.md).

## Состояние (обновлено: 2026-11-06)
- main SHA: 45622639484eea9babae748f50d90600600c9975 (#537 merged with expected HEAD 7e7347b) | последний подтверждённый Render LIVE: 4695807fad3dadd52826bfe5e839644b8d65d908.
- Запуск: в процессе, независимая задача исправления обновления базы знаний после изменения материала.
- #537: финальный HEAD 7e7347bd40281c71ebc8a2cfee052c3ced6efbe7 прошёл 6/6, включая PostgreSQL с 8 обработчиками; проверены source и отсутствие unresolved threads. Предыдущий main 4695807 прошёл 5/5 и был LIVE. Guarded merge выполнен. Новый main run 42202034867 ещё выполняется; автоматический deploy нового SHA пока не подтверждён.
- Политика повреждённых уведомлений: оставить записи неизменными, предупреждать по ключу; не преобразовывать string recipient IDs, не исправлять/удалять записи автоматически, не повторять uncertain/conflict. Ручная коррекция реальных записей требует отдельного разрешения.
- Проверки нового исправления: npm ci и npm run build (tsc + Vite) PASS, diff --check PASS. Локальный Playwright не запустил Chromium: socket() Operation not permitted; это ограничение среды, не успешный E2E. Полный E2E требуется в CI.
- Новое исправление: после успешного изменения материала старый список сразу инвалидируется; при ошибке повторной загрузки устаревшие карточки не показываются. Кнопка повторяет GET, а не PATCH. Добавлен браузерный regression test.
- Следующий шаг: завершить main 5/5 и автоматический LIVE #537, проверить health/ready и короткую выборку ошибок; затем финальные 6/6 нового PR базы знаний.
- #551: legacy NULL/missing-area и реальная ERA/KSOORS приёмка открыты; #542 резервный админ-доступ; #589 политика видимости; #605 исторические локальные даты. Не менять эти политики молча.
- Автозадача 6adcbd42ede08191a5c0a946e4147b52 содержит полное ТЗ; расписание сохранено.
- Нужно от владельца: пакетная реальная приёмка ролей и мобильных клиентов; CI и LIVE не равны ПРОВЕРЕНО.

## Реестр готовности (приёмка 3/41 ≈ 7,3%)

Evidenced VERIFIED/ПРОВЕРЕНО remains **3** (C01, C02, E12). Denominator **41** = A01–E14 + F01. Many rows are CODE COMPLETE/DEPLOYED/ВЫПУЩЕНО — that is **not** acceptance; do not raise the 3/41 figure without new real-evidence receipts. LIVE tip `d2a8112` / prior tip `af43751`.

| ID | Requirement | Status | Remaining evidence / action |
|---|---|---|---|
| A01 | Registration and authorization full cycle | ВЫПУЩЕНО | Real fresh/resumed application, photo, approval and login |
| A02 | Roles and access boundaries | IN PROGRESS | Configured-admin guard and release evidence in [#542](https://github.com/davidbagh22/era-telegram-bot/pull/542). Real admin/leader/employee/participant matrix is BLOCKED: HUMAN ACCEPTANCE. |
| A03 | Convenient main menu | CODE COMPLETE | #701 bot shell: admin hub + ticket RSVP + soft invites; device/legacy keyboard acceptance still open |
| A04 | Remove «Мой путь» from profile | ВЫПУЩЕНО | Main ProfileScreen no longer renders «Мой путь»; real participant/mobile profile acceptance not confirmed |
| A05 | Buttons, typography and logo | В РАЗРАБОТКЕ | Mobile visual review against agreed design |
| A06 | iPhone and Android Mini App | В РАЗРАБОТКЕ | #620 iOS ICS calendar import, real Telegram iPhone/Android clients, not only Playwright |
| B01 | Event create/publish/edit | ВЫПУЩЕНО | #620 calendar export UX; real authorized scenario, no test announcement |
| B02 | Edit published event poster | ВЫПУЩЕНО | #587 published poster editor from admin participants panel; real admin acceptance open |
| B03 | Hide/remove events from general poster listing | ВЫПУЩЕНО | #589 public listing visibility + hide; device/admin acceptance still open |
| B04 | Publication latency and duplicate prevention | ВЫПУЩЕНО | #447 + #467 durable legacy broadcast + #491 incomplete receipts; uncertain receipts stay manual |
| B05 | Registration, waitlist, capacity and deadlines | DEPLOYED | Capacity #663, commit-before-notice #507/#726 (#529), policy parity #514, waitlist UX #704, waitlist/registration points #727 (#513) on LIVE tip chain. Real Telegram acceptance still open — not VERIFIED. |
| B06 | QR attendance | ВЫПУЩЕНО | Real scoped confirmation and repeated-scan acceptance |
| B07 | Event points | ВЫПУЩЕНО | Actual attendance-to-ledger evidence, no test balance edits |
| B08 | Actual production event list | В РАЗРАБОТКЕ | Authenticated read unavailable; do not invent the list |
| C01 | Media chat and all eight topics | ПРОВЕРЕНО | 2026-11-02 LIVE b285de0: repeated 17:01/17:04/17:09 UTC 'Media forum ready: topics=8 navigation_message_id=8455'; setup_media_topics checks Telegram get_chat forum and bot admin topic/pin rights, 8 distinct ready thread IDs, reopen results and confirmed pinned navigation links. Does not claim each human member's private access. |
| C02 | Agreed media recruitment notification | ПРОВЕРЕНО | #429; Oct26 18:09:42Z sent message26588; receipt reuse, no resend |
| C03 | Media content plan and calendar | В РАЗРАБОТКЕ | #551 malformed metadata/scoped privacy; role acceptance |
| C04 | Media tasks and staff | В РАЗРАБОТКЕ | Complete assignment/review and scoped membership acceptance |
| C05 | Media materials and knowledge | ВЫПУЩЕНО | Knowledge base shipped; real upload/edit/access scenarios |
| C06 | Media notices, rights and damaged records | В РАЗРАБОТКЕ | #468 reminders; navigation rebinding receipt review |
| D01 | Simple manager assignments | ВЫПУЩЕНО | #488 three fields and /team_tasks; real user cycle |
| D02 | Complete/review/return tasks | ВЫПУЩЕНО | Different people, no self-review or double points |
| D03 | Task files, deadlines and reminders | В РАЗРАБОТКЕ | Real files and scoped 24h/3h delivery acceptance |
| D04 | Task statuses and manager notifications | ВЫПУЩЕНО | Actual acknowledgements and visibility by role |
| D05 | Pulse complete cycle and reports | В РАЗРАБОТКЕ | #446 concurrency fix shipped; real questionnaire/report |
| D06 | Repair leaders panel | В РАЗРАБОТКЕ | #520 shipped; actual existing panel repair unconfirmed |
| E01 | Points and duplicate award protection | ВЫПУЩЕНО | Full ledger/review/retry acceptance |
| E02 | Projects and portfolio | ВЫПУЩЕНО | Real lifecycle and privacy, upload/view/delete policy |
| E03 | Analytics from real data | ВЫПУЩЕНО | Verify period/scope totals against authorized source |
| E04 | Monthly projects PDF | ВЫПУЩЕНО | Layout tested historically; real complete month delivery |
| E05 | Games and team mechanics | В РАЗРАБОТКЕ | Content/round/result acceptance; Mafia excluded |
| E06 | Literature club | ВЫПУЩЕНО | Real issue, subscription, discussion and reporting |
| E07 | FAQ and support | ВЫПУЩЕНО | Scoped handling, replies and privacy acceptance |
| E08 | My Vector | В РАЗРАБОТКЕ | Methods/check-ins/goals/history/privacy and earlier backlog |
| E09 | Daily quotes | DEPLOYED | #728 durable admin approval UI/commands for exact text/day/target shipped on LIVE tip chain. Historical Nov 1–2 channel posts and Mini App quote API evidenced earlier. Real authorized approval→publish workflow acceptance still open — **not VERIFIED**. No unapproved auto-posts permitted. |
| E10 | Broadcasts and notifications | В РАЗРАБОТКЕ | #491 incomplete receipts; no uncertain replay |
| E11 | Security and data protection | DEPLOYED | Webhook #662 + admin boundary #542 + #691/#705 CANCELLED existence oracles + #725 feedback eligibility (#585) shipped on LIVE tip chain. Anniversary/referral/portfolio downloads reviewed OK. Real device/role security acceptance remains under E14 — not VERIFIED. |
| E12 | Backup and restore | ПРОВЕРЕНО | 2026-11-02 scheduled backup run 41407674271 SUCCESS: real production OIDC snapshot, isolated PostgreSQL 18 restore and migrations, encrypted/checksum round-trip, stored private artifact 13123694669 (expires 2026-11-09). External S3 copy optional and not configured; retention improvement remains advisable. |
| E13 | Legal/content organizational acceptance | BLOCKED | #364 draft requires responsible human legal approval — do not invent acceptance. |
| E14 | Final multi-role production acceptance | NOT STARTED | BLOCKED without authenticated Telegram/Mini App device sessions and distinct real roles. Do not invent VERIFIED. |

## Human blockers and non-negotiable constraints

- Authenticated Telegram/Mini App session and distinct real roles not available.
  Panel repair needs existing bot panel in the configured leaders topic and an
  authorized admin: /leaders_repair important as a reply, after verifying it.
  Do not manufacture panel receipts, messages, accounts or successful acceptance.
- PostgreSQL external allowlist is empty by design. Connector SQL cannot reach it;
  do not open it. Real event list needs an authorized application/secure internal read.
- Do not publish or resume «Траектория открытий», 31 October 2026, without new
  explicit user permission. Do not publish new ERA messages without concrete prior
  authorization. No mass tests or uncertain retries. No Mafia.
- No destructive migrations, deletion of user data or real points/participation
  changes for testing. No secrets in output. Respect dirty worktrees.
- Merge only reviewed exact HEAD with all required CI, then main CI and automatic
  Render checksPass. No manual deploy/bypass. CI/HTTP health != user acceptance.
- If a run hits platform limits, persist the next action and stop; never bypass
  limits. The next available hourly run continues here. No continuous execution
  between runs is promised.

## Журнал
- Текущий запуск: #537 — PostgreSQL regression probe, восемь обработчиков, malformed JSON/array/null/recipients/attempts; неизменность плохих записей, одна sent-транзакция для здоровой, ноль отправок. Добавлена защита от несовпадающего ключа/event_id/phase. CI ещё требуется.
- 2026-11-04: автозадача обновлена пользовательским ТЗ, расписание сохранено. main и Render LIVE совпадают: 4695807.
- 2026-11-02: #652 merged -> 4695807, автоматический Render LIVE подтверждён; новые реальные роли не проверялись.
- 2026-11-02: #523 merged -> 7ca1c75; EVENT_WIZARD_SYNC_EVENT_IDS остаётся default-empty. Включение реальных event IDs не разрешено этим выпуском.
- 2026-11-02: #651 календарь — durable safe_send_once, неизвестные результаты не повторяются; реальная iPhone-приёмка не подтверждена.
- 2026-11-02: #650 — активная регистрация требуется при начале и отправке activity proof.
- 2026-11-02: #648/#649 — точное согласование плановых публикаций, пользовательская приёмка workflow остаётся открытой.
- 2026-11-02: #646/#647 — согласование плановых публикаций и fail-closed при неизвестной доставке.
- Старые подробности доступны в git-истории этого файла; не перечитывать без конкретной причины.

## Отчётность
Один существенный суточный отчёт 09:00–19:00 Asia/Yerevan; вне окна только критический блокер. Последняя подтверждённая реальная приёмка: **3/41 ≈ 7,3%** (C01, C02, E12). CODE COMPLETE/DEPLOYED counts are higher and are tracked per-row — they do **not** raise acceptance. CI и LIVE не равны приёмке.

## Owner addition — anniversary RSVP (2026-11-13)
- Mandatory requirement F01: direct bot guest registration for 12 December 2026, 17:30, cinema hall, name/surname/organization and private organizer list. Shipped via #670 + activated by #729 (OWNER_RENDER_ACTIVATE on Render `ACTIVE_KEY`).
- Register denominator is **41**; evidenced acceptance remains **3/41 (≈7.3%)**. F01 / #669 is **DEPLOYED** on LIVE tip `d2a8112` / prior tip `af43751` — **not VERIFIED** until confirmed channel receipts on @era_leaders1 / announcements topic and real guest/admin acceptance.
- #664 GCal adapter remains DEPLOYED default OFF; #582 shared-read docs shipped with #729.

## Registry sync — shipped wave #725–#729 (2026-11-26)
- Docs-only: align registry/handoff with LIVE tip `d2a8112` / prior `af43751`.
- #725 (#585) feedback eligibility → E11 DEPLOYED (not VERIFIED).
- #726 (#529) activity proof commit-before-notice + #727 (#513) waitlist points → B05 DEPLOYED (not VERIFIED).
- #728 E09 approval UI/commands → E09 DEPLOYED (authorized workflow acceptance open).
- #729 anniversary + GCal OFF + #582 docs → F01/#669 DEPLOYED (channel receipts open).
- E13 #364 remains BLOCKED (human legal). E14 remains NOT STARTED / BLOCKED without device roles.
- No new VERIFIED invented; acceptance stays 3/41.


---

## Контрольная точка — 2026-12-02, после merge #769

- **Main:** `cd207982091858dfdede46a180237a4c8722ee11` — guarded squash merge #769 (expected PR head `4dec81c5c9e1f8e480f4899fcf10504574ebcc8d`). #769: Tests 1/1 + Bot checks 5/5 SUCCESS; Codex review clean on exact head; no unresolved review threads.
- **Main CI:** run `46888221514` на `cd207982091858dfdede46a180237a4c8722ee11` ещё IN_PROGRESS (на последней проверке test/e2e/PostgreSQL jobs выполнялись). Render `checksPass`; последний подтверждённый LIVE остаётся `c427f8732a2da4db800769cb3d873af87ef37661` / `dep-dc7vl1ijnfac73atkvcg`. Не объявлять `cd207982` LIVE до автоматического deploy того же SHA.
- **#770:** существующая ветка restacked на новый main без конкурирующего PR; текущий HEAD `d6ca0adc2324f89aae6f02d2bdd016096d926dde`. Исправлено расхождение Mini App/API: истёкшая активность больше не получает submit deep link; общая функция deadline трактует legacy naive datetime как UTC. Регрессии покрывают aware и naive expired deadline. CI и повторный Codex review требуются на этом точном HEAD; PR не merged и не deployed.
- **Литература:** #649 exact date/chat/rendered digest approval, #711 editor preview/approve/revoke/status и #736 Yerevan day/topic health остаются в исходниках main. APScheduler invocation `daily_job` не доказывает отправку Telegram. При start date 2026-10-10 выпуск #48 приходится на 26.11; с 27.11 конечная серия не имеет следующего номера и catch-up не предусмотрен. Реальная сохранённая дата старта, approvals, editorial settings, topic binding, eligible subscriptions и NotificationDelivery receipts не подтверждены.
- **DB blocker:** read-only Render Postgres query отклонён существующим IP allowlist; allowlist, settings, очереди, receipts, подписки и Telegram не менялись. Не открывать БД наружу. Открытый Cursor PR #734 пересекает `book_club_service.py` и редактор литературы — не создавать параллельные изменения этих файлов.
- **Приёмка:** Telegram Desktop не авторизован; реальные роли и iPhone/Android сценарии остаются BLOCKED. CI, source checks и HTTP health не заменяют пользовательскую приёмку.
- **Следующий шаг:** дождаться полного CI и независимого review #770 на HEAD `d6ca0adc2324f89aae6f02d2bdd016096d926dde`; затем guarded merge с expected SHA только при всех обязательных зелёных проверках. Параллельно подтвердить main CI #769 и automatic Render LIVE `cd207982`.
