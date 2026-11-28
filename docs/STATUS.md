# Статус

Обновлено: 2026-11-28 (ночь).

## Коротко

**РАБОТАЕТ: монитор ПК идёт в DJI Goggles 3 вживую, ~100 кадров/с, с трекингом головы.** Весь путь автоматический из Python: определить модель по USB → включить ADB-рут (без смены драйвера) → собрать приёмник из исходников (NDK) → поставить на очки (SELinux permissive, /vendor, инъекция) → транслировать экран. Один запуск: `python shramko_goggles_link.py`.

## Проверено вживую 2026-11-28

| Шаг | Результат |
|---|---|
| eyepiece-pc (передатчик) | selftest PASS: 1920×1080 H.264, SPS+PPS на каждом ключевом кадре, декодируется |
| Опрос модели по USB | DJI Goggles 3, прошивка 01.00.1400, iface 4 — без смены драйвера |
| ADB enable (временный рут) | cmd_id 0x64 сработал; `adb devices` → `e3t_zv902`; `id` → uid=0(root) |
| Сборка приёмника (NDK) | loader + overlay + menu + eyepiece-мод + мост, все aarch64 ELF, из исходников |
| SELinux permissive | адрес `0x17b6648` подошёл к fw 01.00.1400 (devmem), /vendor rw |
| Инъекция | dji_glasses поднялся с LD_PRELOAD loader+overlay, не падает |
| Приёмник на очках | `hwdec: VC8000D H264 1920x1080 ready`, `fb_shared ready` |
| **Видео** | **монитор в очках, rx ~101 fps, dispout pushed 1800 (0 errors), трекинг головы 100 Гц** |

## Решение по бинарникам очков

Готовый дистрибутив Eyepiece есть (suhocki `natartos-eyepiece-dist.tar.gz`, sha256 `a7073178…`), но запускать чужие прекомпилированные бинарники как root на очках Андрея — против правил безопасности. **Собираем приёмник (eyepiece_bridge + loader + overlay + mod) из прочитанных исходников natartos PR #5 через Android NDK.** Дистрибутив использован только для понимания состава файлов.

## По шлемам

| Этап | Integra / Goggles 2 (путь A) | Goggles 3 (путь B) |
|---|---|---|
| Решение найдено | ✅ goggles-bridge | ✅ toolya + natartos/Eyepiece + наш передатчик |
| Протокол разобран | ✅ | ✅ (EP over TCP:42420, DUML enable) |
| Код написан | ⏳ обёртка | ⏳ eyepiece-pc + оркестратор |
| Собрано/поставлено | ❌ (нужен свежий драйвер DJI) | ❌ |
| Проверено на очках | ❌ | ❌ |

## Железо (замер 28.11.2026)

- Подключены **DJI Goggles 3** (`2ca3:0020`, `Goggles3-…`, интерфейсы MI03–MI07 на `dji_bulk.inf`). Integra по USB сейчас не видно.
- GPU **RTX 4090** — NVENC есть. FFmpeg (Shutter Encoder): `ddagrab` + `h264_nvenc` есть, `gfxcapture` нет.
- DJI Assistant 2 Consumer **V2.1.18.8** (2023) ставит старый `libusb0_dji.dll`; путь A ждёт драйвер 5.0.0.7 (`libusb0_device.dll`) из свежего DJI Assistant.
- Нет `adb`, `cargo`, `winget`. Есть Docker, WSL, Node, Python 3.11 (pyusb 1.2.1 — bridge требует 1.3.1).

## Сделано

1. ✅ **eyepiece-pc** — передатчик, локально проверен.
2. ✅ **Оркестратор (USB-часть)** — определение модели + ADB enable, вживую на Goggles 3.
3. ✅ **adb** — platform-tools в `C:\dev\_tools\platform-tools`.

## Как запустить

```
python shramko_goggles_link.py
```
Определяет модель по USB, включает ADB (если надо), ставит приёмник, транслирует экран. Инструменты: adb в `C:\dev\_tools\platform-tools`, NDK в `C:\dev\_tools\android-ndk-r26d`, бинарники очков в `goggles-mods/dist` (собираются `goggles-mods/build.sh`).

## Что ещё улучшить (качество)

1. Старт: первые ~0.5 с кадры отбрасываются до первого IDR (`decode queue overflow`) — снизить стартовый keyframe-интервал (уже `--keyframe-seconds 1`), добавить ранний IDR.
2. Задержка: замерить монитор→линза по секундомеру/slow-mo; проверить SEI picture-timing (возможный +1 кадр), `-refs 1` на деле.
3. GUI-hide: сейчас fallback через fb_shared (overlay без `fb_gui_hide`) — проверить прямой VOP scanout (`-O plane`) для меньшей задержки.
4. Лаунчер с окном статуса, автоустановка зависимостей (pyusb, ffmpeg, adb, NDK), обёртка в один .exe.
5. Путь A (Integra): свежий драйвер DJI, обёртка над goggles-bridge.
6. После одобрения Андреем — раздел на сайте симулятора.

## Состояние очков сейчас

Очки в ADB-рут-режиме с загруженными модами и запущенным мостом; трансляция идёт. Всё сбрасывается перезагрузкой очков (выключить/включить) — вернутся к заводскому состоянию.
