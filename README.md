# Vortex 2.0

Автономная AI-платформа для заработка и автоматизации: **TikTok** и **BinoDex**.

## Что внутри

- **Vortex Agent** — принимает задачу текстом, планирует шаги, выполняет через инструменты TikTok/BinoDex/браузера/памяти.
- **TikTok Manager** — прогрев 24 ч, поиск трендов, генерация видео, публикации.
- **BinoDex** — вход по email (+ код, если сайт попросит), торговля USD/JPY OTC, 25% баланса, экспирация 30-е.
- **Экран** — live-кадры (CDP screencast) с ботов.
- **Аналитика** — реальные KPI, статус модулей, таймсерия по `memory.sqlite`, экспорт CSV.
- **Настройки** — JSON конфига (пароли/токены шифруются).
- **Логи** — хвост `vortex.log` (коды маскируются).

## Стек

- Python 3.11+, PyQt6 + PyQt6-WebEngine (3D-UI через Three.js + Chart.js)
- Playwright (chromium/firefox/webkit/opera/brave)
- moviepy + imageio-ffmpeg (видео)
- SQLite (`%APPDATA%\VortexBots\data\memory.sqlite`)
- Ollama (локальная LLM, опционально)

## Запуск

1. Установи Python 3.11+ и зависимости:
pip install -r requirements.txt
2. Поставь браузеры Playwright:
python -m playwright install chromium firefox webkit
3. (Опционально) Ollama + модель:
ollama pull llama3.1
4. Запусти:
python main.py

Или скачай готовый `VortexBots.exe` из **Releases** (собирается GitHub Actions).

## Данные

- `%APPDATA%\VortexBots\config.json` — конфиг (секреты шифруются).
- `%APPDATA%\VortexBots\data\memory.sqlite` — память, события, уроки.
- `%APPDATA%\VortexBots\data\tiktok_accounts.json` — TikTok аккаунты.
- `%APPDATA%\VortexBots\data\trading_accounts.json` — BinoDex аккаунты.
- `%APPDATA%\VortexBots\data\videos\` — готовые видео.
- `%APPDATA%\VortexBots\data\backups\` — бэкапы при старте/выходе.
- `%APPDATA%\VortexBots\logs\vortex.log` — лог.

## Безопасность

- Секреты в конфиге шифруются (Fernet).
- Коды подтверждения маскируются в логах.
- Опасные действия (переключение на реал, удаление, остановка) требуют подтверждения.
- Бэкапы `config.json` и `memory.sqlite` при старте и выходе.

## Сборка EXE

GitHub Actions → `.github/workflows/build.yml` → артефакт `VortexBots.exe` в Releases.

## Ограничения

- BinoDex и TikTok — реальные сайты; селекторы могут меняться. Авто-хил селекторов через `SelectorRegistry` + `SelectorSync`.
- Screencast (live-кадры) работает только на chromium-семействе (chromium/opera/brave).
- XTTS (клонирование голоса) опционален (torch + TTS, ~3 ГБ), по умолчанию — SAPI.
