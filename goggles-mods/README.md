# goggles-mods

Приёмник Eyepiece для DJI Goggles 3, собранный **из исходников** natartos PR #5 (а не из чужого бинарника).

## Сборка
```
NDKBIN="<NDK r26d>/toolchains/llvm/prebuilt/windows-x86_64/bin" bash build.sh
```
Сборка нужна только тому, кто меняет сам приёмник: чтобы запустить или изменить программу на ПК, хватает готовых файлов в `dist/` ([../docs/your-own-copy.md](../docs/your-own-copy.md)). Нужен Android NDK r26d, путь к его папке `bin` задаёт `NDKBIN`. Исходники берутся из `_upstream/natartos` (см. `scripts/fetch_upstreams.ps1`). Выход в `dist/` (бинарники закоммичены в репозиторий, чтобы установщик их бандлил):
- `natartos_loader.so` — загрузчик модов (LD_PRELOAD в dji_glasses).
- `hook_overlay.so` — overlay (прячет GUI, инъекция кадров через fb_shared).
- `hook_menu.so` — меню-фреймворк; `mod_zuim_eyepiece.so` — пункт меню Eyepiece.
- `eyepiece_bridge` — приёмник: H.264 по TCP → VC8000D → экран очков, трекинг головы.

Все бинарники — aarch64 Android (API 28). 2026-11-28 собраны и проверены вживую: монитор в Goggles 3 ~100 fps.

Приёмник `eyepiece_bridge` в `dist/` — natartos PR #5 @ `f51ba1d` плюс патчи из [patches/natartos-f51ba1d-fixes/](patches/natartos-f51ba1d-fixes/README.md) (сейчас один: двойной free в обработчике EP_VIDEO, автор TN000). Это **общий** приёмник для DJI Goggles 3 и Goggles 2. Закоммиченный `dist/eyepiece_bridge` — сборка без патча 0002, SHA-256 `e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43`, **байт-в-байт равная релизу v1.6.7**. Остальные шесть файлов `dist/` — неизменённая сборка того же коммита.

Живой видеопуть для DJI Goggles **N3** (`swdec → ION NV12 → VIDEO0`, reverse-режим для `adb reverse`, автор koderkolyok, патч 0002) собирается **отдельно** и в общий приёмник не входит: `N3=1 bash build.sh` кладёт только `eyepiece_bridge` в [dist-n3/](patches-n3/README.md) (SHA-256 `b298f831cd203aa6daa395a63eaf4b6a45602c54f0b00b8322e5a6f2299550cc`). Этот бинарник бандлит установщик, но пушит на очки только `--experimental-n3-stream`; обычная установка Goggles 3 его не трогает, поэтому `dist/` остаётся чистым v1.6.7. Подробности и сборка N3-моста: [patches-n3/README.md](patches-n3/README.md).

Синхронизация дисплея (genlock) для Goggles 3 — тоже **отдельная** сборка: `GENLOCK=1 bash build.sh` кладёт только `eyepiece_bridge` в `dist-genlock/` (в репозиторий не коммитится, установщик его не берёт). Даже в этой сборке она выключена, пока мост не запущен с `EYEPIECE_GENLOCK=1`. Подробности: [patches-genlock/README.md](patches-genlock/README.md).

Авторы и лицензии: [../THIRD_PARTY.md](../THIRD_PARTY.md), [../NOTICE](../NOTICE). Соответствующий исходный код по AGPL-3.0 — закреплённый коммит natartos плюс эти патчи. `build.sh` сам берёт чистую копию коммита, применяет патчи по порядку имён и собирает. Переменная `SRC=` берёт ваше дерево как есть, без патчей.

## Установка
Делает `../orchestrator/deploy_goggles3.py` (SELinux permissive, /vendor rw, push, инъекция, запуск моста, forward).
