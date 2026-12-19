# V33.0: погоджений чинний контракт ручної класифікації, v2

Підстава: остаточна пряма ухвала власника в поточному завданні. Продуктову
поведінку погоджено без змін коду. Ручна класифікація має пріоритет у Sandbox
та Production для картки, реєстрів/фільтрів, full-registry, вибіркового CSV для
ClarityChecker, target_sheet і перевірки аркуша Google Reader.

Первинні дані Prozorro, автоматична класифікація, заявки, кваліфікації, контракти
та фактичні записи керівників незмінні. Рішення окреме, з авторством, ревізією
та історією. Скасування відновлює застосування автоматичної класифікації.
Автоматичного перенесення рядків між Google-аркушами немає.

## Точне зіставлення

- Historical: `test_supplier_classification_http.SupplierClassificationHttpTests.test_13_preserves_existing_integration_semantics_after_manual_override`.
- Current: `test_v330_classification_integration_v2.ManualPriorityIntegrationV330.test_manual_priority_full_registry_csv_google_and_audit_both_modes`.
- Замінено лише очікування незмінності Production integration projection після
  ручного рішення; незмінність усіх незалежних полів, джерел, CSV та security
  збережено й розширено. Інші історичні FAIL не отримують винятку.
- Старий файл, assertions, hashes, pins та первинний FAIL у sealed попередньому
  пакеті незмінні. Гілка Sandbox старого тесту вже очікувала ФОП.

## Реальне виконання

Один обов'язковий current test ID виконує два завершені сценарії: Sandbox і
Production. У кожному використовуються справжні продуктова схема, HTTP handlers
та SQLite. Ізольований HTTP server слухає лише loopback, scheduler вимкнений;
дані/облікові записи/токени синтетичні. Зовнішня мережа заборонена.

Перевіряється реальний `GET /api/integrations/suppliers/full-registry` в обох
режимах. Для Sandbox спершу перевірено штатний 503 без integration token, потім
лише власний тестовий процес перезапускається з окремим synthetic Sandbox token.
Діагностична projection не підмінює позитивний результат public API.

Постачальник `00135390`: початково legal_entity/UA, активні кваліфікація/контракт,
без актуального керівника. Додано ненульові історичний/чинний записи керівників,
щоб перевірка їх незмінності не була порожньою. Ручне рішення: ФОП/UA. Після
скасування тип знову ЮО, але ревізія й історія належно зберігаються.

Контроль охоплює entity/effective type, subject_nature, target_sheet, групу та її
підпис, джерело/причину, compact presentation, manual audit/revision, чинний FOP
manager fallback. Усі інші поля цільового постачальника та весь payload інших
постачальників порівнюються точно; лише generated_at виключено як час генерації.

CSV: ALL/ЮО/ФОП ×8/10 колонок, точні заголовки, BOM, ширина, ідентичний 8-column
prefix, literal leading zero, точна membership та незмінність інших рядків.
Для цього сценарію ALL залишається побайтово незмінним; це не універсальна
обіцянка для класифікацій з append_allowed=false. Чинний manager fallback API
та формування CSV не перероблено.

Reader виконує справжні states/Preview на тих самих даних і відхиляє протилежний
аркуш: ЮО→ФОП→ЮО. Preview read-only. Контроль Google transport увімкнений у
фікстурі з synthetic OAuth availability і штатними Sandbox feature flags;
будь-який виклик мережевої межі реєструється та забороняється. Після set/cancel
список викликів порожній, синтетичні рядки не перенесені. Live Google не читається.

Security: anonymous/viewer classification rejection; profile anonymous 401;
Bearer required, wrong/missing/Basic rejected, POST full-registry 405;
stale manual revision409 зі збереженням рішення та історії. Інші security тести
і маршрути попереднього Gate залишаються обов'язковими.

## Відкладений некритичний UI-недолік

`classification_reason_label` для `manual_classification_confirmed` нині отримує
fallback «Потрібна перевірка типу постачальника» за статусу resolved. За ухвалою
власника це окремий некритичний UI-недолік наступної версії. У V33.0 його не
виправляти. Current test не закріплює неправильний підпис як бажаний контракт:
фіксує фактичний підпис у trace, перевіряє правильні reason/status окремо.

CSV C1, maintenance mode, косметика та інші продуктові зміни виключені.
NO-GO до незалежного та Linux/Container-приймання. Commit/push/CI/merge/deployment
не виконувати. Після локального завершення — STOP.
