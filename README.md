# Агент проверки ДЗ ЦУ

Этот репозиторий проводит проверяющего от очереди работ LMS Центрального университета к отдельной таблице Google Sheets, которую затем можно проверить вручную.

Он работает с любой ссылкой на список работ ЦУ, актуальной session cookie проверяющего, любым названием задания и любым числом вопросов. Имя cookie настраивается (сейчас используется `bff.cookie`). Cookie считывается только из переменной окружения: она не записывается в конфиг, JSON, CSV, логи или Google Sheets.

## Как работает процесс

1. Агент запрашивает у проверяющего ссылку на очередь работ ЦУ и временную session cookie.
2. Проверяющий создаёт `config.toml` из `examples/config.toml` и передаёт cookie через переменную окружения.
3. Команда `download` вызывает read-only API LMS, сохраняет нормализованный архив JSON и аудит полноты.
4. Проверяющий описывает правила проверки в `instructions/review.md` или прямо в чате. Агент заполняет `data/reviews.json`, но никогда не отправляет оценки обратно в LMS.
5. `validate-review` проверяет каждую работу и каждый вопрос до выгрузки.
6. `make-sheets-payload` создаёт данные для агента с доступом к Google Drive. Такой агент делает **новую копию** шаблона Google Sheets, заполняет её и возвращает ссылку. Проверяющий выполняет финальную ручную проверку.

## Быстрый старт

```bash
cd cu-review-agent
cp examples/config.toml config.toml
export CU_BFF_COOKIE='значение bff.cookie, без имени cookie'
python3 -m cu_review download --config config.toml
python3 -m cu_review prepare-review
```

Затем отредактируй `instructions/review.md` или передай правила проверки агенту в чате. Когда агент подготовит `data/reviews.json`:

```bash
python3 -m cu_review validate-review
python3 -m cu_review export-csv
python3 -m cu_review make-sheets-payload
```

Данные сохраняются в каталог из конфига (по умолчанию это `data/` рядом с `config.toml`) и игнорируются Git.

## Как получить временную session cookie

1. Войди в `https://my.centraluniversity.ru` в своём браузере.
2. Открой DevTools → **Application** (или Storage) → **Cookies** → `https://my.centraluniversity.ru`.
3. Скопируй значение `bff.cookie`.
4. Передай его терминалу через переменную окружения, а не файл:

```bash
export CU_BFF_COOKIE='вставь значение сюда'
```

Не отправляй cookie в репозиторий, не коммить её, не вставляй в тикет или Google Sheets. Если значение оказалось раскрыто, выйди и снова войди в портал, чтобы получить новую сессию.

## Инструкции для агента

Перед началом работы агент обязан прочитать [AGENTS.md](AGENTS.md). В нём указан порядок действий, контракт review-файла и правила безопасной выгрузки в Google Sheets.

## Результаты

- `data/submissions.json` — нормализованный архив исходных работ с порядком вопросов LMS.
- `data/audit.json` — счётчики и предупреждения; помогает отличить пустой ответ студента от сбоя выгрузки.
- `data/reviews.json` — оценки и комментарии агента в проверяемом формате.
- `data/review_export.csv` — переносимая таблица для локальной проверки.
- `data/sheets_payload.json` — значения для новой копии шаблона Google Sheets без перезаписи его формул.

## Если что-то пошло не так

Смотри [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) для проблем портала/API/Sheets и [docs/GOOGLE_SHEETS.md](docs/GOOGLE_SHEETS.md) для процедуры создания и заполнения копии таблицы.
