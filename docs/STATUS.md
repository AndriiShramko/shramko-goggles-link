# Статус

Обновлено: 2026-11-28 (вечер).

## Коротко

Автоматизация «подключил → само» для Goggles 3 **доказана вживую**: Python включает ADB-рут по USB без смены драйвера, на ПК рут-шелл очков. Передатчик `eyepiece-pc` написан и проверен локально. Осталось: собрать приёмник Eyepiece на очки (из исходников, NDK) и запустить видео.

## Проверено вживую 2026-11-28

| Шаг | Результат |
|---|---|
| eyepiece-pc (передатчик) | selftest PASS: 1920×1080 H.264, SPS+PPS на каждом ключевом кадре, декодируется |
| Опрос модели по USB | DJI Goggles 3, прошивка 01.00.1400, iface 4 — без смены драйвера |
| ADB enable (временный рут) | cmd_id 0x64 сработал; `adb devices` → `e3t_zv902`; `id` → uid=0(root) |
| Очки | aarch64 (arm64-v8a), Android, ядро 5.4 RT; natartos не установлен |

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

## Следующие шаги (в порядке)

1. **Собрать приёмник Eyepiece из исходников** (natartos PR #5) под aarch64 через Android NDK: `natartos_loader.so`, `hook_overlay.so`, `hook_menu.so`, `mod_zuim_eyepiece.so`, `eyepiece_bridge`.
2. **Поставить на очки**: push в `/vendor/natartos/` + `/data/local/tmp`, запустить loader/overlay, стартовать `eyepiece_bridge`.
3. **Соединить**: `adb forward tcp:42420 tcp:42420`, запустить `eyepiece-pc` → монитор в очках. Замерить задержку/fps, подстроить кодер под декодер VC8000D.
4. **Один лаунчер**: модель → (Goggles 3: enable+моды+forward+sender) либо (Integra: goggles-bridge). Окно со статусом, установка зависимостей. Рут полностью спрятан.
5. **Путь A (Integra)**: свежий драйвер DJI, обёртка над goggles-bridge, тест.
6. После одобрения Андреем — раздел на сайте симулятора.

## Состояние очков сейчас

Очки оставлены в ADB-рут-режиме (сбрасывается перезагрузкой очков). Для возврата к заводскому — выключить/включить очки.
