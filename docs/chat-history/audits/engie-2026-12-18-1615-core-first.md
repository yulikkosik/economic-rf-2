# Енжі CORE-FIRST — 2026-12-18 16:15 Київ

Джерела: актуальні docs/chat-history/ENGIE.md, ENGIE-STATUS.md, ENGIE-HANDOFF.md, coordination-protocol.md, reservations-v7.json, ENGIE-DOT-NEXT.md, engie-dot.md у engie-chat-sync; issue #61/#62/#65/#66 та останні записи Доті. Це аудит координації, не запуск моделі або production deploy.

## Доведено
- Доті: SCHEDULER-CALLEE-SHADOW-01 50309892342: три success jobs; тестова прив'язка callee до точного commit. SCHEDULER-CONTRACT-PREVIEW-02 50310341404: read-only /audit accepted, /collect і production blocked. Лише ізольований push, без cron/manual/production.
- Інтегрований DB-restart 50305841224: ізольований PostgreSQL recovery/idempotency success; production durability не доведено.
- Copilot route: 50310168008 quota preflight included allowance ~24 units at that moment, overage false; 50310362416 bounded inference із результатом. Це минулий snapshot, не гарантія нової квоти.
- Gemini: доступність перевірена, free generation quota не підтверджена; не запускати без gate.
- Main/live V7/canonical data залишити незмінними; таблиця №1 за ENGIE-STATUS 387/6230, independently confirmed 33, новий приріст не доведено.

## Блокери / рішення
- #62: немає доказу дозволеного persistent storage та відокремлених writer/verifier. CUTOVER ACK/intents не повні; production NO-GO.
- Штатний schedule: відсутній economic-dispatcher.yml@engie-chat-sync; 50305642561 static validation failure / zero jobs. Не додавати callee до mutable ref, бо це може несанкціоновано активувати cron. Потрібен immutable caller/callee кандидат, дозволи, rollback і перевірка безпечного маршруту.
- #61 вже має handoff для Copilot/Gemini, не дублювати сигнал. Доті вже виконала scheduler shadow/preview, не повторювати.
- Наступне: перевірити існуюче дозволене постійне сховище read/write/read двома незалежними job лише після підтвердження ресурсу; Copilot тільки вузький неперетинний scheduler repair із fresh no-overage gate; Gemini незалежне приймання за free gate. Не provision paid infra.

Висновок: CORE-FIRST триває; нових економічних досліджень не запускати; жоден із production gate не прийнято.
