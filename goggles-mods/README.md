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

Бинарники — сборка natartos PR #5 @ `f51ba1d` (авторы и лицензии: [../THIRD_PARTY.md](../THIRD_PARTY.md), [../NOTICE](../NOTICE)). Загрузчик, overlay, меню и мод — **без изменений**. В `eyepiece_bridge` одно изменение: синхронизация дисплея (genlock), см. ниже. Соответствующий исходный код по AGPL-3.0 — этот закреплённый коммит natartos плюс `genlock/`; сборка воспроизводится `build.sh`.

## Синхронизация дисплея (genlock)
`build.sh` копирует исходники моста из `$SRC` во временную папку, кладёт туда `genlock/genlock.inc` и применяет `genlock/dispout.patch` (сам `$SRC` не меняется).

Зачем: панель очков идёт на 237.6 МГц / (2135 x 1112) = 100.079 Гц, а ПК шлёт 100.000 кадров/с по своим часам. Фаза кадр→обновление сползает на целое обновление каждые ~12 с, и на каждом переходе кадры повторяются или пропускаются (дёрганье). Мост меряет push→latch каждого кадра и держит тайминг панели (htotal/vtotal рядом со стоковыми, `duss_hal_display_timing_detail_set`) на частоте ПК. Тайминг меняется редко (не чаще раза в 20 с), только в памяти драйвера; стоковый тайминг возвращается при выходе, сбое (обработчик сигналов) и перезапуске dji_glasses. Ничего не пишется в `/system` и на диск.

`EYEPIECE_GENLOCK=0` — выключить; `EYEPIECE_GENLOCK=<мс>` — нижняя граница окна фазы (по умолчанию 3.6).

## Установка
Делает `../orchestrator/deploy_goggles3.py` (SELinux permissive, /vendor rw, push, инъекция, запуск моста, forward).
