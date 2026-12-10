# Архитектура

Один бот в `src/bot` на [selfrotgram](https://github.com/SelfTopic/selfrotgram)
(импортируется как `selfrot`). Слои: роутеры (хендлеры) → сервисы (бизнес-логика) →
репозитории (SQLAlchemy-запросы) → БД. Роутер не ходит в репозиторий мимо сервиса там,
где сервис есть; сервис не знает про Telegram.

Игровой дизайн (что и почему) описан в `docs/design/`. Этот файл только про то, где что
лежит.

До перехода на selfrotgram бот был написан на aiogram 3. Его последнее состояние —
тег `aiogram-final`: с ним сверяется поведение бота.

## Структура репозитория

```text
.
├── src/
│   ├── bot/              # бот целиком (см. ниже)
│   ├── config.py         # pydantic-settings, переменные окружения (см. «Три конфига»)
│   ├── database/models/  # SQLAlchemy-модели (общие для бота и миграций)
│   ├── assets/           # гифки/видео/шрифты (почти целиком вне git)
│   └── userbot_parser/   # юзербот на Pyrogram: серии аниме и эдиты для «1000-7», свой .env
├── migrations/           # Alembic (versions/ — и схема, и data-миграции seed-строк)
├── tests/                # см. «Тесты»
├── docs/
│   ├── dev/              # этот файл, живая проверка в облачной сессии
│   └── design/           # игровой дизайн: журналы решений
├── README.md
└── CLAUDE.md             # правила для кода
```

## `src/bot/`

- **`__main__.py`** — `Dispatcher`: middlewares, корневой роутер, фоновые задачи
  (`tasks = TASKS`), `VideoWorker`, polling (`ENV=DEV`) или вебхук.
- **`tasks/`** — фоновые задачи selfrot (`BaseTask`, `Every`): истечение дуэлей и голосований
  семьи, уведомления, сроки модерации, сброс статистики, обновление yt-dlp. Собирающий слой,
  как `__main__.py`: берёт роутеры из `routers/__init__.py`, импортирует его только `__main__.py`.
- **`context.py`** — `AppContext`, контекст одного апдейта. Все зависимости хендлера —
  его типизированные ленивые свойства (`ctx.ghoul_service`, `ctx.transfer_service`, …),
  плюс общие хелперы (`ctx.say()`, `ctx.text()`, `ctx.db_user()`, `ctx.addressee()`, …).
- **`session_services.py`** — `SessionServices`: репозитории и сервисы на текущей сессии БД
  (`session_context`), каждый — `cached_property`. `AppContext` её наследует. Процессные сервисы создаёт `Dispatcher` и передаёт полями `AppContext`.
- **`bot.py`**, **`logs.py`** — класс бота (прокси) и настройка логов.
- **`middlewares/`** — уровня диспетчера: `DatabaseMiddleware` (сессия на апдейт),
  `SyncEntitiesMiddleware` (апсерт `User`/`Chat` в отдельной сессии), `BanMiddleware`.
- **`routers/`** — только приём апдейтов и ответы. `RootRouter` в `routers/__init__.py`.
  Папка — смысловой домен; почему команда лежит в том или ином домене и куда класть новую —
  `docs/dev/architecture-routers.md`.
  - `common/` — открыто всем, без гуля: профиль, баланс, переводы, справки, «1000-7»
    (`edits_router.py`), `fun/` — «бот выбери/кто/число» и калькулятор.
  - `community/` — персистентные связи игроков: `marriage/` — браки и семьи (предложение,
    согласия в группе и в личке по ссылке, «семья», «развод», истечение срока — `expiry.py`).
  - `role_play/` — RP-команды, которые задаёт сам чат.
  - `arcade/` — свои игры без гуля: `wordle/`, джет (`chart/`), рулетка «депнуть» (`roulette/`);
    `storage.py` и `media.py` — загрузка в служебный канал и медиа-блоки, общие для автоматов.
  - `media/` — бот сам готовит медиафайл: `music/` (песни, «шазам»), `anime/`,
    `link_media_router.py` (ролик на ссылку TikTok/YouTube).
  - `ai/` — ответ генерирует нейросеть: «бот найди» (`search.py`) и огрызания
    (`roast_router.py`); `AIRouter` стоит последним в `RootRouter`, огрызания забирают то,
    что не забрала ни одна команда.
  - `ghoul/` — механика гуля. Внутри `GhoulRouter` доступ делится по двум проверкам: открыто
    (кнопка «я подписался», карточка гуля — `profile/`), подписка + регистрация гуля, подписка
    + живой гуль (`GhoulMiddleware`) — всё остальное: голод, статы, кагуне, бои с мобами, дуэли (`duel/`),
    и пошаговые бои (`battle_callbacks.py`, `battle_display.py`, `battle_messaging.py`).
  - `creator/` — админ-команды (`ADMIN_IDS` проверяет middleware пакета).
  - `moderator/` — модерация чата (модератор — админ Telegram с нужным правом):
    `punishments/` — мут, бан, кик и их снятие, `settings/` — сроки по умолчанию, голос
    модерации и привязка чата админов, куда уходит каждое действие и изменение настроек;
    приветствие/прощание/правила чата.
  - `chat_member_update/` — вход и выход участников; ведут учёт участников чата
    (`ChatParticipant`, сообщения в группе считает `SyncEntitiesMiddleware`).
  - `system/` — входы от своих сервисов, не от игрока: `userbot_inbox.py` принимает от
    юзербота серии аниме и эдиты.
  - `rich.py`, `targeting.py`, `types.py`, `utils.py`, `bot_command.py` («бот …»/«честор …»
    для `fun/` и `ai/`), `promo_rewards.py` — общее для нескольких областей.
- **`services/`** — бизнес-логика, без Telegram. Отправлять сообщения сервис может только
  через `Notifier` (`services/notify.py`, единственный модуль слоя, знающий про selfrot).
  - **Пошаговые бои** — модули соединены в одном направлении:

    ```text
    Telegram callback
        → routers/ghoul/battle_callbacks.py
        → services/battle.py (BattleService)
            ├── services/battle_sessions.py (BattleSessionStore, только RAM)
            ├── services/battle_engine/engine.py (BattleEngine, адаптер к Ghoul и MobService)
            │   └── services/battle_engine/core/ (чистые правила боя)
            ├── repositories/ (игроки, блокировки, история)
            └── SessionServices (здоровье, голод, награды)
        → routers/ghoul/battle_messaging.py и battle_display.py
    ```

    - `battle_engine/core/actions.py` — доступные действия; `fighter.py` — неизменяемый
      `FighterSnapshot` и временный `CombatState`; `formulas.py` — урон, преимущество и
      лечение; `state.py` — трата ресурсов и изменение состояний; `battle.py` — одновременное
      разрешение действий и завершение боя; `round.py` — результат раунда; `ai.py` — архетипы
      и выбор действий моба. Эти модули не знают о Telegram и БД.
    - `battle_engine/engine.py` проверяет готовность гуля и строит снимок из модели БД.
      `mob.py` создаёт профиль моба и его архетип; итоговая сила атаки моба дополнительно
      балансируется `MOB_CONFIG.attack_power_multiplier`.
    - `battle_sessions.py` хранит участников, ход, дедлайн, выбранные действия, намерение
      моба и Telegram message id в памяти процесса. `BattleSessionStore` удаляет сессию
      после боя; эти временные значения в БД не записываются.
    - `battle.py` загружает участников, запускает сессию, передаёт действия в домен,
      сохраняет итоговые здоровье и голод, историю и награды. Здесь же начинается и
      завершается дуэль; выбора «всерьёз/фора» больше нет.
    - Балансные коэффициенты находятся в `game_configs.py`; целевая доля побед и TTK
      проверяются симуляцией в `tests/unit/combat_system_v2_test.py`.
    - В `routers/ghoul/` обработчики переводят callback в действие сервиса, строят клавиатуру
      и экран раунда, редактируют сообщения и обрабатывают таймауты. В `duel/` остаются
      приглашение, согласие и выбор награды победителем.
  - `admin/` — сервисы админ-команд; `ghoul_game/`, `wordle_game/`, `video/` — мини-игры
    и нарезка видео.
  - `chart_game/` — игра «График» (`docs/design/chart-game.md`). `rounds.py` — чистое ядро
    раунда (точка обвала, фазы, ставки, «забрать», автовывод); `service.py`
    (`ChartGameService`) — процессный сервис: таймер на каждый автомат, деньги через кошелёк
    на своих сессиях, возвраты после перезапуска; показывает автомат через `MachineScreen`
    (`screen.py`), который реализуют роутеры. `videos.py` — кэш `file_id` и очередь рендера
    роликов обвала в одном процессе с пониженным приоритетом. Ролик роста рендерится один раз
    (`python -m src.bot.utils.render_chart_video`, сервис `bot` делает это при запуске, если
    файла `src/assets/videos/chart/25fps/growth.mp4` нет).
  - `roulette/` — рулетка «депнуть» (`docs/design/roulette.md`). `positions.py` — положения
    покоя ленты и путь между ними; `ribbon.py` рисует ленту, `spin_video.py` — ролик прокрута
    из одного положения в другое: его первый и последний кадры совпадают с картинками покоя.
    `service.py` (`RouletteService`) — процессный сервис личных автоматов: деньги через кошелёк
    на своих сессиях в момент нажатия, ролик только показывает итог; закрывает автомат после
    простоя и оставшиеся после перезапуска. Показывает через `RouletteScreen` (`screen.py`),
    который реализуют роутеры. `video_set.py` скачивает набор роликов из релиза на GitHub
    (рендер — `python -m src.bot.utils.render_roulette_videos`, workflow `roulette-videos.yml`),
    `videos.py` загружает их в служебный канал, недостающий рендерит в одном процессе с
    пониженным приоритетом, картинки покоя отдаёт по `file_id`.
  - `arcade/` — общее для автоматов (джет, рулетка): размер экрана, палитра, шрифт, фон
    (`style.py`), кодирование кадров в mp4 одним потоком x264 (`encoder.py`), типы медиа,
    процесс рендера с пониженным приоритетом и кэш `file_id` роликов в `arcade_videos`
    (`media.py`).
  - Заметные одиночные файлы: `ghoul.py` (статы/голод/смерть/поедание), `level_up.py`,
    `battle_record.py` (история боёв и `ActiveBattle`-лок), `notification_ticker.py`
    (уведомления о голоде/здоровье), `broadcast.py`, `quiz.py`, `family.py` (семьи:
    предложение брака, согласия, свадьба, развод).
  - `moderation/` — модерация чатов: настройки чата (`moderation_settings`) и журнал
    действий (`moderation_actions`). Сам Telegram (мут, бан) зовут роутеры.
  - `llm.py` — клиент нейросети Cloud.ru Foundation Models (API как у OpenAI), общий для
    огрызаний и поиска.
  - `roast/` — огрызания через нейросеть:
    `RoastService` (состояние споров, лимиты, фильтр, журнал `roast_log`) и `prompts/` —
    характер, примеры и обращения в файлах, которые правятся без кода.
  - `link_media/` — видео по ссылкам TikTok/YouTube: поиск ссылок (`links.py`), выбор
    формата под лимит Bot API (`formats.py`), yt-dlp, gallery-dl для фотокаруселей и
    запасной tikwm (`downloader.py`),
    `LinkMediaService` (параллельность, временная папка, кэш `file_id` по id поста в
    `link_media_cache` своими сессиями) и `MediaToolsUpdater` (суточное
    обновление yt-dlp и gallery-dl в их venv).
  - `media_tools.py` — запуск yt-dlp/gallery-dl/ffmpeg подпроцессом и их суточное обновление,
    общее для видео по ссылкам и песен.
  - `music/` — «песня» и «шазам»: поиск треков на YouTube и скачивание звука с обложкой
    (`search.py`), распознавание песни через shazamio (`recognize.py`),
    `MusicService` (параллельность, кэш `file_id` в `music_tracks`).
  - `player_docs/` — документация для игроков: разделы из `docs/players/*.md` (`pages.py`) и
    их публикация rich-постами в канал с правкой изменившихся (`service.py`).
  - `search/` — «бот найди»: поиск Tavily (`tavily.py`) и краткий ответ модели по найденным
    фрагментам; `SearchService` держит общий дневной лимит и кулдаун игрока в памяти,
    инструкция модели — `prompts/system.md`.
- **`repositories/`** — только SQLAlchemy-запросы. Атомарные операции (`try_claim`,
  `atomic_update` с условным `WHERE ... RETURNING`) — устоявшийся паттерн вместо
  «прочитать, потом записать» везде, где есть риск гонки. `fight.py`, `user_names.py` —
  запросы, собирающие несколько чисел или имён одним запросом. `wallet.py` — кошелёк игрока:
  счёт семьи у её члена, личный баланс у свободного; `family.py` — семьи и предложения брака.
- **`dialogs/`** — тексты ответов: `*.yaml` и сгенерированное из них дерево `Dialogs`
  (`tree.py`, `python -m src.bot.dialogs.generate`), через которое код их берёт.
- **`exceptions/`**, **`types/`**, **`utils/`** — типизированные исключения по доменам,
  enum-подобные типы (`KaguneType`, `Race`), чистые функции расчётов.
- **Три разных «конфига», не перепутать**:
  - `src/config.py` — переменные окружения (`BOT_TOKEN`, `POSTGRES_*`, …).
  - `src/bot/config.py` — пути до папок с ассетами (`game_config`).
  - `src/bot/game_configs.py` — **балансные константы** (`BATTLE_CONFIG`, `MOB_CONFIG`,
    `DUEL_CONFIG`, …): сюда смотреть при вопросе «где число X».

Где лежит модуль, нужный только хендлерам, определяет правило раскладки из `CLAUDE.md`;
его проверяет `tests/test_layout.py`.

## Текст и данные вне кода

- **`src/bot/dialogs/*.yaml`** — пользовательский текст (кроме rich-сообщений, они собираются
  из `InputRichBlock*`). `DialogService` перечитывает файлы при изменении mtime; правка,
  которая не сходится с деревом `Dialogs`, не применяется.
- **`migrations/versions/`** — не только DDL: часть миграций — seed/data-апдейты (типы
  кулдаунов, их длительность).

## Поток запроса

1. Апдейт → `DatabaseMiddleware` (сессия на весь апдейт) → `SyncEntitiesMiddleware` →
   `BanMiddleware` → роутеры и их middlewares (доступ, «гуль жив») → хендлер.
2. Хендлер разбирает вход (`CommandArgs`, `CallbackPayload`), вызывает сервисы из `ctx`.
3. Сервис вызывает репозитории и другие сервисы.
4. Хендлер отвечает; `DatabaseMiddleware` коммитит сессию по выходу из хендлера.

**Важно:** в `after_handle` / `defer` сессия апдейта уже закрыта. Фоновая задача (`tasks/`)
получает свою сессию от тех же middleware, что и апдейт.

## Тесты

Один набор в `tests/`, общий `conftest.py`. Postgres настоящий: одноразовый контейнер
`postgres:16-alpine` на случайном порту, один на прогон и только если тесту нужна БД;
каждый тест получает чистую схему (`Base.metadata.create_all`, без Alembic, поэтому
seed-данные заводятся фикстурами). Telegram подменён фейковым HTTP-сервером (`FakeTelegram`).

- `tests/test_*.py` — бот целиком: апдейт на вход, вызовы Bot API на выходе.
- `tests/unit/` — домен и сервисы на одной сессии (`session`, `make_user`, `make_ghoul`).
- `tests/integration/` — несколько сессий сразу (гонки за баланс и т. п.).

## Развёртывание

`docker-compose.yml`: `postgres` → `migrations` (`alembic upgrade head`, разовый сервис,
он же собирает общий образ) → `bot` (`python -m src.bot`, ждёт оба через `depends_on`).
`pgadmin` — для ручной инспекции БД, `db_backup` / `rclone_backup` — ежедневный дамп и
синк в облако. Тестовый стенд — тот же compose в отдельном проекте
(`docker compose -p chestor_test …`) со своим `.env`.
