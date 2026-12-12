# libwdi — автоустановка USB-драйвера очков: обзор и план интеграции

Статус: **план (первый маленький шаг)**. Конкретный код — следующим PR (см. §7).
Автор: `andriishramko-fpv` · 2026-12-12 · репозиторий `shramko-goggles-link`

## 1. Задача

Чтобы конечный пользователь подключил очки по USB и программа **сама** поставила нужный
драйвер — без ручного запуска Zadig. Источник автоматизации: **libwdi**
(https://github.com/pbatard/libwdi) — та же библиотека, на которой работает GUI-Zadig
(автор Pete Batard, он же Rufus). Zadig (https://zadig.akeo.ie) используем как референс
рабочести подхода.

## 2. Что такое libwdi (коротко)

- C-библиотека, лицензия **LGPLv3**, Windows 7–11.
- Автоматически: генерирует INF под конкретное USB-устройство (по VID/PID), создаёт и
  подписывает cat-файл, извлекает драйверы (x86/x64/ARM64), ставит драйвер с elevation (UAC).
- Умеет ставить **WinUSB, libusb0 (libusb-win32), libusbK, USB Serial (CDC)** или свой драйвер.
- Публичный API (`libwdi.h`): `wdi_create_list` / `wdi_destroy_list`, `wdi_prepare_driver`,
  `wdi_install_driver`, `wdi_install_trusted_certificate`, `wdi_set_log_level`, `wdi_strerror`.
- Типы драйверов (`enum wdi_driver_type`): `WDI_WINUSB`(0), `WDI_LIBUSB0`(1), `WDI_LIBUSBK`(2),
  `WDI_CDC`(3), `WDI_USER`(4).
- Опорный пример — `examples/wdi-simple.c`: `wdi_prepare_driver` → `wdi_create_list` (найти
  подключённое устройство, совпадение по vid/pid/mi) → `wdi_install_driver`.

## 3. Что УЖЕ есть в shramko-goggles-link

**Важно: автоустановка WinUSB уже реализована и НЕ требует Zadig.**

- `orchestrator/winpnp.py` → `bind_winusb()` (стр. 527): через SetupAPI + `DiInstallDevice`
  ставит **встроенный драйвер Microsoft WinUSB** (`winusb.sys` из `C:\Windows\INF\winusb.inf`)
  на интерфейс очков, регистрирует наш GUID интерфейса (`SHRAMKO_GUID`) и перезапускает устройство.
- Вызывается автоматически: `shramko_goggles_link.py` → `setup_winusb()` (855) →
  `bind_winusb_elevated()` (835) → `winpnp.bind_winusb()`. Нужен запуск с правами администратора
  (`run_elevated`, один UAC-запрос). Флаги `--bind-winusb` / `--restore-usb`.
- Это эквивалент «Диспетчер устройств → Обновить драйвер → WinUsb Device», только автоматом.
  Третий-party драйвер не распространяется — только `winusb.sys` из состава Windows.

Бэкенды доступа к USB (`orchestrator/goggles_usb.py`, pyusb):
- **WinUSB** (встроенный) — биндится этой программой (`winpnp.bind_winusb`) или через Zadig.
- **libusb0** (libusb-win32) — обычно ставится **вручную через Zadig**.
- **DJI libusb0 fork**.

Оставшийся ручной шаг Zadig — подсказка в `orchestrator/n3_adb.py:498`:
> «the N3 does not answer over DUML. Check the cable and the driver (Zadig -> libusb0)».

То есть для части сценариев (N3/DUML) может потребоваться **libusb0**, который `winpnp.py`
поставить не умеет — он работает только со встроенным `winusb.inf`.

## 4. Где libwdi реально даёт добавленную ценность

Честная оценка, чтобы не делать ради галочки:
- Для **WinUSB** `winpnp.py` уже работает; libwdi здесь почти ничего не добавляет (тот же
  встроенный `winusb.sys`, только с генерацией своего INF + cat).
- libwdi реально закрывает пробелы:
  1. **Автоустановка libusb0 / libusbK** — убирает последний ручной шаг Zadig (подсказка N3).
     `winpnp.py` это не умеет (только встроенный winusb.inf).
  2. **Робастный проверенный путь установки** (движок Zadig): генерация INF + подписанный cat,
     надёжное сопоставление устройства, корректная обработка UAC/отката.
  3. Опция **libusbK** как альтернатива libusb0/WinUSB.

## 5. Предложение по интеграции

Приложение — Python; libwdi — C. Точка встраивания — путь установки драйвера
(`setup_winusb` / рядом с `bind_winusb_elevated`).

Варианты:
- **A. libwdi через ctypes** (паттерн проекта: `winpnp.py` уже на ctypes) — добавить
  `orchestrator/wdi_install.py`, вызывающий `libwdi.dll` (`wdi_prepare_driver` +
  `wdi_install_driver`) для установки libusb0/libusbK (и/или WinUSB). Нужен собранный и
  упакованный `libwdi.dll`.
- **B. Небольшой C-helper** (по образцу `wdi-simple.c`), собранный и упакованный, вызывается
  из Python через `subprocess`. Проще отлаживать, но лишний .exe.

Рекомендация: **A** (ctypes) — соответствует текущему стилю проекта, без лишнего .exe.
Роль libwdi — **дополнение** к `winpnp.py` (закрывает libusb0/libusbK), а не замена:
существующая WinUSB-привязка остаётся как есть (не ломаем то, что уже работает).

## 6. Лицензия

- libwdi — **LGPLv3**; приложение — **AGPL-3.0-or-later**.
- libwdi используется как **отдельная динамическая библиотека (DLL)** через ctypes, с текстом
  лицензии и возможностью замены DLL — стандартный путь LGPL-совместимости. Итоговая работа:
  приложение — AGPLv3, `libwdi.dll` — LGPLv3.
- ⚠️ Требует подтверждения мейнтейнером: точные формулировки LGPLv3 (§4/§7) и допустимость
  упаковки DLL в инсталлятор (PyInstaller) с точки зрения «relinkability».

## 7. Открытые вопросы и следующий шаг

Нужны решение/железо (иначе закрываю сам по預-одобрению Андрея):
1. **Нужен ли libusb0/libusbK** реально для очков/N3, или WinUSB всегда достаточно?
   (Определяет, нужна ли автоустановка libusb0 вообще.)
2. **Проверка на железе:** финальная проверка установки драйвера на реальных очках/N3 требует
   железа — нужен тестер или Андрей.

Принимаю сам (пред-одобрение Андрея):
- libwdi — **дополнение** к `winpnp.py`, не замена; встраивание через ctypes (вариант A).
- Способ получения `libwdi.dll` (сборка из исходников vs готовая бинарка из релизов) —
  проверю при реализации и выберу меньший по риску путь.

**Следующий шаг (код):** `orchestrator/wdi_install.py` (ctypes-обёртка libwdi) + упаковка
`libwdi.dll` + встраивание в путь установки драйвера; тесты (логика выбора драйвера — без
железа; установка — на тестере). Не мержить, в `main` не пушить.