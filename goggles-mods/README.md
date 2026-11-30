# goggles-mods

Приёмник Eyepiece для DJI Goggles 3, собранный **из исходников** natartos PR #5 (а не из чужого бинарника).

## Сборка
```
bash build.sh
```
Нужен Android NDK r26+ (по умолчанию самый новый из `~/Library/Android/sdk/ndk`, иначе задайте `NDKBIN`). Исходники берутся из `_upstream/natartos` (см. `scripts/fetch_upstreams.sh`). Выход в `dist/` (бинарники закоммичены в репозиторий, чтобы установщик их бандлил):
- `natartos_loader.so` — загрузчик модов (LD_PRELOAD в dji_glasses).
- `hook_overlay.so` — overlay (прячет GUI, инъекция кадров через fb_shared).
- `hook_menu.so` — меню-фреймворк; `mod_zuim_eyepiece.so` — пункт меню Eyepiece.
- `eyepiece_bridge` — приёмник: H.264 по TCP → VC8000D → экран очков, трекинг головы.

Все бинарники — aarch64 Android (API 28). 2026-11-28 собраны и проверены вживую: монитор в Goggles 3 ~100 fps.

Бинарники — **неизменённая** сборка natartos PR #5 @ `f51ba1d` (авторы и лицензии: [../THIRD_PARTY.md](../THIRD_PARTY.md), [../NOTICE](../NOTICE)). Соответствующий исходный код по AGPL-3.0 — этот закреплённый коммит natartos; сборка воспроизводится `build.sh`.

## Установка
Делает `../orchestrator/deploy_goggles3.py` (SELinux permissive, /vendor rw, push, инъекция, запуск моста, forward).
