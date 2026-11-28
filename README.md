<!-- SEO/GEO: DJI Goggles 3 PC display, DJI Goggles Integra screen mirror over USB,
     fly FPV simulator in DJI goggles, stream monitor to DJI Goggles 3, no HDMI,
     low-latency USB video to DJI goggles, ShramkoGSFPV simulator in goggles -->

# Shramko Goggles Link

**Put your PC screen inside DJI Goggles 3 and DJI Goggles Integra over the USB cable, so you can fly a flight simulator in the goggles.** One launcher: plug the goggles in, see your monitor.

Companion tool for the **[ShramkoGSFPV](https://github.com/AndriiShramko) FPV simulator** — fly the simulator (or any PC program) in real DJI FPV goggles, with head tracking.

> Статус: **работает на DJI Goggles 3** — монитор ПК идёт в очки по USB вживую, ~100 кадров/с, с трекингом головы (проверено 2026-11-28). Путь Integra / Goggles 2 (штатный, через goggles-bridge) спроектирован, но ещё не собран. Требования: Windows + NVIDIA GPU (NVENC) + DJI Assistant 2. Подробности — в [docs/STATUS.md](docs/STATUS.md).

---

## Зачем / What it does

У DJI-очков нет HDMI-входа. Штатно монитор компьютера в них не выведешь. Этот проект делает очки **USB-дисплеем ПК**: захват экрана → аппаратное кодирование H.264 на видеокарте → по USB в очки → аппаратный декодер → на экраны очков. Задержка целевая 10–15 мс, 100 кадров/с, 1080p. Хватает, чтобы летать в симуляторе.

Два разных шлема — два разных пути под одним запуском:

| Очки | Путь | Прошивка | Готовность |
|---|---|---|---|
| **DJI Goggles Integra**, **DJI Goggles 2** | штатный режим *DJI Virtual Flight* | заводская, без модификаций | решение есть ([goggles-bridge]), собираем обёртку |
| **DJI Goggles 3** (не N3) | приёмник в очках + наш передатчик под Windows | временный рут под капотом, слетает после выключения очков, `/system` не трогается | передатчик **пишем** (его нет ни у кого) |

Для пользователя разницы нет: лаунчер сам определяет модель очков и включает нужный путь. Вся техническая часть (для Goggles 3 — временный рут) спрятана и делается автоматически.

## Как это будет работать (для пользователя)

1. Подключить очки к компьютеру кабелем USB.
2. Запустить **Shramko Goggles Link**.
3. Надеть очки — там монитор. Запустить [ShramkoGSFPV] или любую программу и летать.

Никаких ручных команд, прошивок, рутов, драйверов вручную — всё внутри.

## Для разработчиков

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — два пути, протокол очков, схема.
- [docs/STATUS.md](docs/STATUS.md) — что работает, что нет, следующий шаг.
- [THIRD_PARTY.md](THIRD_PARTY.md) — на чьих открытых проектах стоим и их лицензии.
- [`scripts/fetch_upstreams.ps1`](scripts/fetch_upstreams.ps1) — скачать исходники зависимостей на зафиксированных коммитах.

## Железо на машине разработки

Windows 10, NVIDIA RTX 4090 (NVENC есть), DJI Goggles 3 определяются по USB. Подробности замеров — в STATUS.

## Лицензия

**AGPL-3.0-or-later.** Проект использует и дорабатывает open-source инструменты под GPL-3.0 и AGPL-3.0 (см. [THIRD_PARTY.md](THIRD_PARTY.md)), поэтому сам обязан оставаться открытым под совместимой лицензией. Это отдельный репозиторий; он не линкуется внутрь кода симулятора и не меняет лицензию симулятора.

Не связан с DJI. DJI, Goggles — товарные знаки их владельца.

[goggles-bridge]: https://github.com/Ammaar-Alam/goggles-bridge
[ShramkoGSFPV]: https://github.com/AndriiShramko
