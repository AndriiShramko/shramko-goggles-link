# orchestrator

Один запуск: определить модель очков и включить нужный путь. Вся техническая часть (для Goggles 3 — временный ADB-рут) спрятана.

## Файлы
- `duml.py` — протокол DUML (CRC из полиномов, кадры, план включения ADB). Порт из toolya core. Самопроверка: `python duml.py`.
- `goggles_usb.py` — USB-доступ через pyusb на DJI-форке libusb0 (без смены драйвера). `detect()` — только опрос модели; `enable()` — включение ADB (временный рут).

## Опрос модели (без изменений состояния)
```
python goggles_usb.py
```
2026-11-28 вживую: DJI Goggles 3, прошивка 01.00.1400, iface 4, рукопожатие OK.

## Требования
- pyusb 1.3.1.
- Windows: 64-битный `libusb0_dji.dll` от DJI Assistant 2 (уже ставит драйвер `dji_bulk` на интерфейсы очков). Смена драйвера (Zadig) НЕ нужна.

## Дальше
- ADB enable → platform-tools adb → сборка модов Eyepiece (aarch64) → `adb forward tcp:42420` → запуск `../eyepiece-pc`.
