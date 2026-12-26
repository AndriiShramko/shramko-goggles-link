# Reports with a stream: asked and measured pictures a second (lane 187-capture-rate)

From the program reports of 04-23.12.2026 (252 reports, 61 with send lines, 56 different sessions on 44 PCs). Numbers and part names only.
"asked: median (n)" = the median of the `send ... fps avg` lines while that rate was asked, n = how many lines. The first
line after a start or a step can still hold the rate before it, so n = 1 is weak. Monitor = the modes the report lists
(empty: an older version or not reported). Load = the highest GPU load in the report, %. Step = autotune 100 -> 50 for a low rate.

| report | version | Windows | graphics | monitor | grabber + encoder | asked: median (n) | step | load |
|---|---|---|---|---|---|---|---|---|
| A-20261204-0015 | 1.5.0 | 11 (26300) | RTX 2070 SUPER |  | ddagrab + nvenc | 100: 51.3 (3), 50: 50.0 (22) | yes |  |
| A-20261205-0004 | 1.6.0 | 11 (26300) | RTX 5070L; AMD Radeon 780M | 1920x1200@180 | ddagrab + nvenc | 100: 67.9 (1), 50: 50.7 (1) | yes | 39 |
| A-20261205-0006 | 1.6.0 | 11 (26200) | AMD Radeon RX 7600 XT | 1920x1080@165, 1366x768@60 | ddagrab + amf | 100: 71.8 (1), 50: 48.3 (1) | yes |  |
| A-20261205-0007 | 1.6.0 | 11 (26200) | Intel UHD; RTX 3070L | 2560x1440@165 | ddagrab + qsv | 100: 56.0 (6), 50: 36.2 (7) | yes | 70 |
| A-20261205-0009 | 1.6.0 | 10 (19045) | GTX 970; Meta Virtual Monitor |  | ddagrab + nvenc | 100: 16.9 (1) |  |  |
| A-20261205-0010 | 1.6.0 | 11 (22631) | RTX 4070 | 2560x1440@144 | ddagrab + nvenc | 100: 59.3 (2), 50: 51.7 (2) | yes | 99 |
| A-20261205-0021 | 1.5.1 | 10 (19045) | AMD Radeon |  | ddagrab + amf | 100: 61.4 (1), 50: 52.2 (1) | yes |  |
| A-20261206-0001 | 1.6.1 | 11 (26200) | Intel UHD; RTX 3070L | 2560x1440@165 | ddagrab + qsv | 100: 57.8 (3), 50: 43.8 (6) | yes | 0 |
| A-20261206-0004 | 1.6.2 | 11 (26200) | RTX 3070; AMD Radeon | 1920x1080@180, 2560x1440@155 | ddagrab + nvenc | 100: 60.1 (1), 50: 40.8 (3) | yes | 41 |
| A-20261206-0006 | 1.6.3 | 11 (26300) | Intel UHD; RTX 4060L | 1920x1200@165 | ddagrab + qsv | 100: 77.7 (2), 50: 60.8 (1) | yes | 0 |
| A-20261206-0009 | 1.6.3 | 11 (26300) | RTX 4080 | 1920x1080@240 | ddagrab + nvenc | 100: 66.4 (1), 50: 36.8 (3) | yes | 47 |
| A-20261206-0014 | 1.6.3 | 11 (26300) | Intel UHD 630 | 1920x1080@60 | ddagrab + qsv | 100: 79.2 (1), 50: 55.0 (1) | yes | 0 |
| A-20261206-0016 | 1.6.3 | 11 (26200) | RTX 4080; AMD Radeon | 3840x2160@120 | ddagrab + nvenc | 100: 74.3 (1) | yes | 45 |
| A-20261206-0017 | 1.6.3 | 11 (26300) | Intel UHD; RTX 4080 SUPER | 2560x1440@165 | ddagrab + nvenc | 100: 77.1 (1), 50: 53.9 (1) | yes | 18 |
| A-20261207-0001 | 1.6.1 | 11 (26300) | RTX 3060 | 1920x1080@60 | ddagrab + nvenc | 100: 50.8 (14), 50: 49.2 (63) | yes | 81 |
| A-20261207-0007 | 1.6.4 | 11 (26300) | RTX 4060 Ti | 1920x1080@165 | ddagrab + nvenc | 50: 57.0 (2) | yes | 96 |
| A-20261207-0009 | 1.6.4 | 11 (26200) | GTX 1060 6GB; OrayIddDriver Device | 1920x1080@240 | ddagrab + libx264 | 100: 57.0 (5), 50: 55.9 (23) | yes | 21 |
| A-20261207-0012 | 1.6.4 | 11 (26300) | RTX 5070L; AMD Radeon 780M | 1920x1080@180, 1920x1200@180 | ddagrab + nvenc | 50: 51.7 (1) | yes | 12 |
| A-20261208-0008 | 1.6.4 | 10 (19045) | AMD Radeon RX 6700 XT; Meta Virtual Monitor | 1920x1080@280 | ddagrab + amf | 100: 61.3 (13), 50: 61.2 (32) | yes |  |
| A-20261208-0009 | 1.6.6 | 11 (26200) | RTX 4060L; Todesk Virtual Display Adapter | 1920x1080@240 | ddagrab + nvenc | 50: 65.3 (1) | yes | 92 |
| A-20261208-0010 | 1.6.5 | 11 (26300) | Intel UHD; RTX 5050L | 1920x1080@144 | ddagrab + qsv | 100: 51.0 (2), 50: 51.0 (16) | yes | 100 |
| A-20261208-0012 | 1.6.5 | 11 (26300) | Intel UHD; RTX 4080 SUPER | 2560x1440@165 | ddagrab + nvenc | 50: 65.6 (1) | yes | 18 |
| A-20261209-0006 | 1.6.6 | 11 (26300) | Intel UHD; RTX 3070L | 1920x1080@165 | ddagrab + qsv | 100: 98.0 (2), 60: 59.8 (10) |  | 0 |
| A-20261209-0009 | 1.6.6 | 11 (26320) | RTX 4060 Ti | 1920x1080@60 | ddagrab + nvenc | 60: 58.3 (20), 50: 56.8 (2) |  | 76 |
| A-20261209-0019 | 1.6.6 | 11 (22631) | RTX 4070 | 1920x1080@144, 2560x1440@144 | ddagrab + nvenc | 100: 58.4 (1), 50: 53.9 (6) | yes | 67 |
| A-20261210-0013 | 1.6.6 | 11 (26200) | RTX 3060L | 1920x1080@180 | ddagrab + libx264 | 50: 44.7 (23) | yes | 90 |
| A-20261210-0014 | 1.6.6 | 11 (26300) | RTX 5070L; AMD Radeon 780M | 1920x1080@180 | ddagrab + nvenc | 100: 51.1 (3), 50: 49.9 (34) | yes | 99 |
| A-20261210-0015 | 1.6.6 | 11 (26300) | Radeon RX 5500 XT | 1920x1080@200 | ddagrab + libx264 | 50: 44.2 (8) | yes |  |
| A-20261210-0017 | 1.6.6 | 11 (26320) | RTX 4060 Ti | 1920x1080@60 | ddagrab + nvenc | 60: 58.8 (36), 50: 56.6 (2) |  | 65 |
| A-20261211-0007 | 1.6.7 | 11 (22631) | RTX 4070 | 1920x1080@144, 2560x1440@144 | ddagrab + nvenc | 100: 70.6 (14), 50: 49.1 (7) | yes | 100 |
| A-20261211-0010 | 1.6.8 | 10 (19045) | Intel HD 630; Quadro M1200; MS Idd Device | 1920x1080@60 | ddagrab + qsv | 60: 56.0 (1) |  | 1 |
| A-20261212-0002 | 1.6.7 | 11 (26300) | AMD Radeon | 1920x1080@60, 1920x1080@50 | ddagrab + amf | 60: 31.1 (1), 50: 24.5 (18) |  |  |
| A-20261212-0003 | 1.6.9 | 11 (26300) | RTX 5080; Meta Virtual Monitor; Parsec Virtual Display Adapt | 1920x1080@120 | ddagrab + nvenc | 100: 71.3 (5) |  | 49 |
| A-20261212-0004 | 1.6.3 | 11 (26200) | Intel UHD; RTX 4060L | 1366x768@240, 1400x1050@240 | gdigrab + nvenc | 50: 30.5 (9) | yes | 100 |
| A-20261212-0009 | 1.6.9 | 11 (26300) | RTX 4080 | 1920x1080@240 | ddagrab + nvenc | 100: 66.5 (8) |  | 99 |
| A-20261212-0012 | 1.6.9 | 11 (26300) | RTX 3060 | 1920x1080@60 | ddagrab + nvenc | 60: 58.5 (1) |  | 65 |
| A-20261212-0014 | 1.6.9 | 11 (22631) | RTX 4070 | 2560x1440@75, 1920x1080@144 | ddagrab + nvenc | 100: 65.2 (13) |  | 65 |
| A-20261212-0015 | 1.6.9 | 11 (26300) | RTX 5060L; Intel ; OrayIddDriver Device | 1920x1080@300 | ddagrab + qsv | 100: 71.3 (11) |  | 46 |
| A-20261213-0003 | 1.7.0 | 11 (26100) | RTX 3060L; AMD Radeon |  | ddagrab + amf | 100: 89.8 (2) |  |  |
| A-20261214-0001 | 1.7.0 | 11 (26300) | RTX 4070L; AMD Radeon 780M | 1920x1080@165, 2560x1600@165 | ddagrab + nvenc | 50: 39.7 (6) | yes | 100 |
| A-20261214-0003 | 1.7.0 | 11 (26300) | RTX 4070L; AMD Radeon 780M | 1920x1080@165, 1440x1080@165 | ddagrab + nvenc | 100: 82.8 (3), 50: 60.2 (7) | yes | 100 |
| A-20261214-0006 | 1.7.0 | 11 (26300) | Intel UHD; RTX 4070L; OrayIddDriver Device | 1920x1080@165 | gdigrab + libx264 | 50: 31.1 (1) | yes | 10 |
| A-20261214-0007 | 1.7.0 | 11 (26300) | RTX 3090; Intel UHD 770 |  | ddagrab + nvenc | 100: 66.5 (4) |  |  |
| A-20261214-0016 | 1.7.1 | 11 (26300) | RTX 4060 | 1920x1080@60, 1920x1080@144 | ddagrab + nvenc | 100: 64.8 (8) |  | 100 |
| A-20261214-0018 | 1.7.1 | 11 (26300) | Intel ; RTX 5070 TiL; Meta Virtual Monitor; Mixed Reality Li | 1920x1080@240 | ddagrab + qsv | 100: 76.1 (17) |  | 60 |
| A-20261215-0001 | 1.7.1 | 11 (26300) | AMD Radeon ; RTX 3070L | 1920x1080@60 | ddagrab + nvenc | 60: 58.9 (4) |  | 38 |
| A-20261215-0009 | 1.7.3 | 11 (26300) | AMD Radeon ; GTX 1650 | 1920x1080@144 | ddagrab + libx264 | 100: 81.6 (1), 50: 62.9 (1) | yes | 0 |
| A-20261215-0010 | 1.7.3 | 11 (26300) | AMD Radeon RX 6750 GRE 10GB |  | ddagrab + amf | 100: 91.2 (7) |  |  |
| A-20261217-0010 | 1.7.3 | 11 (26200) | Intel Arc 140T GPU (16GB) | 1920x1080@60 | ddagrab + qsv | 60: 59.2 (13) |  |  |
| A-20261218-0011 | 1.8.0 | 11 (26300) | RTX 3080 | 1920x1080@200, 1920x1080@60 | ddagrab + nvenc | 100: 99.9 (40) |  | 71 |
| A-20261219-0005 | 1.8.0 | 11 (26200) | RTX 4070 | 1920x1080@144, 3840x2160@60 | ddagrab + nvenc | 100: 65.7 (67) |  | 46 |
| A-20261220-0004 | 1.8.1 | 11 (26300) | RTX 5050; MuMu Virtual Display Adapter; GameViewer Virtual D |  | gfxcapture + nvenc | 100: 39.6 (1) |  |  |
| A-20261220-0007 | 1.8.2 | 11 (26300) | RTX 3070 |  | ddagrab + nvenc | 100: 69.1 (2) |  |  |
| A-20261222-0001 | 1.8.4 | 11 (26300) | GTX 1650 | 1920x1080@60 | ddagrab + nvenc | 60: 55.6 (1), 50: 38.9 (11) |  | 33 |
| A-20261223-0001 | 1.8.5 | 11 (26300) | RTX 3060; SuperDisplay Virtual Adapter | 1920x1080@60, 1280x800@60 | ddagrab + nvenc | 60: 59.9 (21) |  | 59 |
| A-20261223-0004 | 1.7.3 | 11 (26300) | AMD Radeon RX 6750 GRE 10GB |  | ddagrab + amf | 100: 93.2 (12) |  |  |
