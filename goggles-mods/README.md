# goggles-mods

Приёмник Eyepiece для DJI Goggles 3, собранный **из исходников** natartos PR #5 (а не из чужого бинарника).

## Сборка
```
bash build.sh
```
Нужен Android NDK (по умолчанию `C:\dev\_tools\android-ndk-r26d`). Исходники берутся из `_upstream/natartos` (см. `scripts/fetch_upstreams.ps1`). Выход в `dist/` (бинарники закоммичены в репозиторий, чтобы установщик их бандлил):
- `natartos_loader.so` — загрузчик модов (LD_PRELOAD в dji_glasses).
- `hook_overlay.so` — overlay (прячет GUI, инъекция кадров через fb_shared).
- `hook_menu.so` — меню-фреймворк; `mod_zuim_eyepiece.so` — пункт меню Eyepiece.
- `eyepiece_bridge` — приёмник: H.264 по TCP → VC8000D → экран очков, трекинг головы.

Все бинарники — aarch64 Android (API 28). 2026-11-28 собраны и проверены вживую: монитор в Goggles 3 ~100 fps.

Приёмник `eyepiece_bridge` — natartos PR #5 @ `f51ba1d` плюс патчи из [patches/natartos-f51ba1d-fixes/](patches/natartos-f51ba1d-fixes/README.md) (сейчас два: двойной free в обработчике EP_VIDEO, автор TN000; и живой путь для DJI Goggles N3 `swdec → ION NV12 → VIDEO0` с reverse-режимом для `adb reverse`, автор koderkolyok — тот же бинарник работает и на Goggles 3). Остальные бинарники — неизменённая сборка того же коммита. Закоммиченный `dist/eyepiece_bridge` — это уже сборка с патчем 0002 (пересобрана 2026-12-10 на NDK r26d; остальные шесть файлов байт-в-байт совпадают с предыдущей сборкой, изменился только мост). Авторы и лицензии: [../THIRD_PARTY.md](../THIRD_PARTY.md), [../NOTICE](../NOTICE). Соответствующий исходный код по AGPL-3.0 — закреплённый коммит natartos плюс эти патчи. `build.sh` сам берёт чистую копию коммита, применяет патчи по порядку имён и собирает; SHA-256 `eyepiece_bridge`: `b298f831cd203aa6daa395a63eaf4b6a45602c54f0b00b8322e5a6f2299550cc`. Переменная `SRC=` берёт ваше дерево как есть, без патчей.

## Установка
Делает `../orchestrator/deploy_goggles3.py` (SELinux permissive, /vendor rw, push, инъекция, запуск моста, forward).
