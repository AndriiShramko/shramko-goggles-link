Diterjemahkan dari README Inggris pada commit `818a319`; jika berbeda, README Inggris yang benar. [README Inggris](../../README.md).

# Shramko Goggles Link

> Shramko Goggles Link adalah proyek independen, tidak resmi, dan sumber terbuka. Ini tidak dibuat, disetujui, disponsori, atau didukung oleh DJI (SZ DJI Technology Co., Ltd.) atau afiliasinya. DJI, DJI Goggles, DJI Goggles 3, DJI Goggles 2, DJI Goggles Integra, dan DJI Goggles N3 adalah merek dagang milik pemiliknya; di sini digunakan hanya untuk menunjukkan goggles mana yang didukung oleh alat ini.

<img src="../../packaging/icon/shramko-goggles-link.png" alt="Ikon Shramko Goggles Link: goggles dengan layar PC di dalam visor dan kabel USB" width="96" align="right">

**Cermin layar PC Anda ke DJI Goggles 3 atau DJI Goggles Integra melalui kabel USB — terbangkan simulator FPV apa pun di goggles Anda, dengan pelacakan kepala di Goggles 3. Gratis dan sumber terbuka.** Tanpa input HDMI, tanpa capture card: satu launcher mengubah monitor Anda menjadi layar USB untuk goggles dan menayangkannya dalam 1080p, hingga 100 fps.

Terjemahan bagian pengguna: [Français](README.fr.md) · [Nederlands](README.nl.md) · [Türkçe](README.tr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [简体中文](README.zh-Hans.md) · [Magyar](README.hu.md) · [Polski](README.pl.md).

**Bicara dengan kami di [Discord](https://discord.gg/rRDyyAXRv5):** ajukan pertanyaan, tunjukkan penerbangan Anda, temui pilot lain.

**Berjalan di DJI Goggles 3 dan DJI Goggles Integra.** Banyak pilot menggunakannya di Goggles 3 (firmware 01.00.1300, 1400, dan 1600); di Integra dijalankan oleh kami dan Canaill51 (firmware 01.09.00.00). Gratis dan sumber terbuka.

Di Goggles 3, program ini menggunakan mode layanan milik goggles itu sendiri dan menempatkan penerima kecil di sana; saat Anda menutupnya, goggles kembali sendiri ke layar DJI. Di Integra, ini menggunakan layar DJI Virtual Flight milik goggles itu sendiri dan tidak memasang apa pun di sana. [Cara kerja dan yang perlu diketahui →](../warnings.md)

<sub>Menggunakannya berarti menyetujui syarat penggunaan: perangkat lunak sumber terbuka gratis (AGPL-3.0), disediakan apa adanya, digunakan atas risiko Anda. [Syarat →](../warnings.md#terms-of-use)</sub>

**▶ Unduh installer siap jalan dan lihat semua yang dilakukannya → https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/**

**▶ Lihat cara kerjanya — demo 35 detik, DJI Goggles 3 terhubung ke PC: https://youtu.be/kaMC9F0RkKg**

[![Demo Shramko Goggles Link: desktop Windows di dalam DJI Goggles 3 melalui USB](https://img.youtube.com/vi/kaMC9F0RkKg/maxresdefault.jpg)](https://youtu.be/kaMC9F0RkKg)

> **Status (v1.7.0; catatannya ada di [docs/releases/1.7.0.md](../releases/1.7.0.md); 1.6.9: [docs/releases/1.6.9.md](../releases/1.6.9.md); 1.6.8: [docs/releases/1.6.8.md](../releases/1.6.8.md); 1.6.7: [docs/releases/1.6.7.md](../releases/1.6.7.md); 1.6.6: [docs/releases/1.6.6.md](../releases/1.6.6.md); 1.6.5: [docs/releases/1.6.5.md](../releases/1.6.5.md); 1.6.4: [docs/releases/1.6.4.md](../releases/1.6.4.md); 1.6.3: [docs/releases/1.6.3.md](../releases/1.6.3.md); 1.6.2: [docs/releases/1.6.2.md](../releases/1.6.2.md)):** berjalan langsung di **DJI Goggles 3** dan **DJI Goggles Integra**. Pemeriksaan langsung lengkap terakhir dari installer yang dibangun di Goggles 3 adalah yang 1.6.0 (satu unit, firmware 01.00.1400, 2026-12-05: dari nol setelah siklus daya jendela siap dalam 3,8 detik, dari Start hingga gambar memakan waktu 29 detik, Stop 4,3 detik; serangkaian dalam satu siklus daya dan dua sesi 5 menit berakhir dengan goggles kembali ke kondisi miliknya sendiri; rinciannya di [docs/releases/1.6.0.md](../releases/1.6.0.md) dan [docs/STATUS.md](../STATUS.md)); kandidat 1.6.1 dijalankan di Goggles 3 yang sama dan lolos pemeriksaan jendela program. Integra: installer yang dibangun menampilkan gambar pada 54-77 fps di Integra kami sendiri, dan Canaill51 menjalankan 1.6.5 yang dirilis di miliknya (firmware 01.09.00.00), jadi ini didukung dan tidak lagi disebut eksperimental. **Goggles 2** tetap **eksperimental**: jendela hanya memulainya dari layar Goggles setelah kotak risiko dicentang, dan kami tidak memeriksanya sendiri (lihat [di bawah](../../README.md#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161)). Monitor PC ditampilkan di dalam goggles melalui USB, 1080p, 50 atau 100 fps (99 dikirim per detik dalam perjalanan 60 detik dengan 1.4.0; 40-50 diterima dengan simulator di depan); di Goggles 3 dengan pelacakan kepala, di Integra tanpa. Membutuhkan **Windows 10/11 64-bit**. Goggles 3 tidak memerlukan **perangkat lunak DJI**; Integra dan Goggles 2 memerlukan driver USB DJI, yang datang dengan DJI Assistant 2. Grafis AMD dan Intel tidak kami periksa. Unduhan adalah satu file dengan versinya di nama, `ShramkoGogglesLink-Setup-<version>.exe`.

> **🍎 macOS (port tidak resmi):** cermin layar Mac Anda ke DJI Goggles 3 menggunakan encoder perangkat keras Apple, pada ~100 fps / 1080p dengan pelacakan kepala. Paket beta, 1.6.5, ada di [halaman unduhan](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/): diperiksa di goggles jonkers71 di Mac dengan chip Apple, tidak diperiksa di Mac Intel. Penyiapan dan penggunaan ada di **[mac/README.md](../../mac/README.md)**. Punya Mac dan ingin membantu? [#263](https://github.com/AndriiShramko/shramko-goggles-link/issues/263) memakan waktu sepuluh menit dan tidak memerlukan kode; lebih banyak tugas ada di [CONTRIBUTING](../../CONTRIBUTING.md). Port itu sendiri diuji di Apple Silicon (M1 Pro), macOS 15+, Goggles 3 firmware 01.00.1600.

> **🐧 Linux (eksperimental):** launcher yang Anda jalankan dari kode sumber, hanya untuk DJI Goggles 3: X11, dan Wayland dengan `--capture pipewire`. Kami tidak menjalankannya sendiri di goggles. Mulai di sini: **[linux/README.md](../../linux/README.md)**.

---

## Pertanyaan yang dijawabnya

- **Bagaimana cara menggunakan DJI Goggles 3 saya sebagai monitor PC?** Colokkan goggles ke PC Anda dengan kabel USB dan jalankan Shramko Goggles Link. Ini menjadikan goggles layar USB dan menayangkan layar Windows Anda ke sana — tanpa HDMI, tanpa capture card.
- **Bisakah saya menerbangkan simulator FPV di DJI Goggles 3?** Ya. Jalankan simulator Anda (Liftoff, VelociDrone, [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) kami yang gratis, atau apa pun di layar) dan itu muncul di goggles, dengan pelacakan kepala goggles dimasukkan ke simulator.
- **Layar PC di DJI Goggles 3 melalui USB dengan pelacakan kepala — apakah itu mungkin?** Ya, itu persis yang dilakukan alat ini hari ini: 1080p, ~100 fps, pelacakan kepala 100 Hz diteruskan ke opentrack.
- **Apakah saya memerlukan capture card atau port HDMI di goggles?** Tidak. DJI Goggles 3 tidak memiliki input HDMI; ini menayangkan H.264 yang dikode perangkat keras langsung melalui kabel USB.
- **Bisakah saya mengambil pelacakan kepala dari DJI Goggles 3 ke game atau simulator PC?** Ya — pose goggles (yaw/pitch/roll, 100 Hz) dikirim ke opentrack (UDP 4242), jadi Anda dapat melihat sekeliling.
- **Apa yang saya butuhkan untuk menjalankannya?** Windows 10/11 64-bit dan DJI Goggles 3 pada kabel USB-C (untuk Integra lihat [di bawah](../../README.md#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161)). Tidak ada lagi: tanpa DJI Assistant 2, tanpa kartu grafis tertentu. Program ini menyiapkan driver USB Windows sendiri pada jalan pertama (satu konfirmasi Windows).
- **Apakah ini berfungsi dengan DJI Goggles Integra atau Goggles 2?** Integra: ya, sejak 1.6.1 ini didukung; kami menjalankannya di Integra kami sendiri (buka *More > DJI Virtual Flight* di goggles terlebih dahulu; tidak ada pelacakan kepala di Integra). Jika Start pertama tidak menampilkan apa pun, tekan Stop dan Start lagi; 1.6.1 seharusnya membuat itu lebih jarang, tetapi ini belum terbukti. Goggles 2: hanya sebagai eksperimen (jendela memulainya dari layar Goggles setelah kotak risiko), kami tidak memeriksanya sendiri; lihat [di bawah](../../README.md#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161). N3 tidak didukung. Pemilik dapat membantu penelitian dengan alat eksperimental (nonaktif secara default).
- **Apakah ini berfungsi di Mac atau di Linux?** Hanya dengan DJI Goggles 3. Mac: paket beta, [mac/README.md](../../mac/README.md). Linux: launcher eksperimental dari kode sumber, [linux/README.md](../../linux/README.md).
- **Mengapa PC saya sama sekali tidak melihat DJI Goggles 3 di USB?** Biasanya goggles tidur, mati, atau dinyalakan sebelum kabel dicolokkan — lihat [Jendela menampilkan "Waiting for the goggles"](../../README.md#the-window-says-waiting-for-the-goggles) di bawah.

## Apa yang dilakukannya

Goggles DJI tidak memiliki input HDMI, jadi Anda biasanya tidak dapat menampilkan monitor komputer di dalamnya. Shramko Goggles Link menjadikan goggles **layar USB untuk PC Anda**: ini menangkap layar, mengenkodenya ke H.264 pada GPU NVIDIA Anda (NVENC), mengirimnya melalui kabel USB ke goggles, tempat decoder perangkat keras menampilkannya di lensa. Hasilnya cukup bagus untuk menerbangkan simulator: 1080p pada 50 atau 100 frame per detik, dengan pelacakan kepala goggles dikirim kembali ke PC. Penundaan yang kami ukur, dan apa arti setiap angka, ada di [docs/STATUS.md](../STATUS.md).

- **Satu launcher, tanpa langkah manual.** Ini mendeteksi model goggles melalui USB dan menjalankan jalur yang tepat untuk Anda.
- **DJI Goggles 3 (diverifikasi langsung):** penerima berjalan di goggles melalui USB-debug (ADB) root; pengirim Windows (`eyepiece-pc`) menayangkan NVENC H.264 dan protokol Eyepiece. Root dan proses yang disuntikkan bertahan hingga goggles dimatikan; SELinux dikembalikan ke enforcing saat program berhenti (atau ini mencetak langkah pemulihan); file di `/vendor/natartos/` dan `/data/local/tmp/` bertahan hingga `--uninstall`. Ini tidak pernah menulis ke `/system`.
- **DJI Goggles Integra (didukung sejak 1.6.1) dan Goggles 2 (eksperimental):** melalui layar *DJI Virtual Flight* bawaan goggles; tanpa pelacakan kepala. Integra dijalankan di goggles asli dengan installer yang dibangun; Goggles 2 hanya oleh satu kontributor pada kode sebelumnya.
- **Pelacakan kepala:** orientasi goggles (100 Hz) diteruskan ke opentrack (UDP 4242) sehingga Anda dapat melihat sekeliling di simulator.
- **Pendamping simulator FPV kami** — terbangkan [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) di goggles Anda.

## Persyaratan

| Persyaratan | Diperlukan | Catatan |
|---|---|---|
| Windows 10/11, 64-bit | Ya | untuk installer. Mac: paket beta, lihat [mac/README.md](../../mac/README.md). Linux: eksperimental, dari kode sumber, lihat [linux/README.md](../../linux/README.md). Keduanya hanya untuk Goggles 3 |
| Kartu grafis | Apa pun | dicoba berurutan: NVIDIA (`h264_nvenc`), AMD (`h264_amf`), Intel (`h264_qsv`), lalu prosesor (`libx264`, 60 fps). Diuji langsung: NVIDIA dan hanya prosesor; AMD dan Intel belum dicoba pada perangkat keras asli. Integra dan Goggles 2 hanya berfungsi dengan NVIDIA atau AMD |
| DJI Assistant 2 | Tidak | hanya untuk Goggles 3 (Integra dan Goggles 2 memerlukan driver USB yang datang dengannya): berfungsi dengan driver lamanya (`libusb0_dji`), yang baru (`libusb0_device`, Assistant dari Agu 2023 dan setelahnya) dan tanpa itu: maka driver WinUSB milik Windows sendiri diikat ke goggles pada jalan pertama. DJI Assistant 2 yang terbuka ditutup secara otomatis, karena ia menyimpan goggles untuk dirinya sendiri |
| **DJI Goggles 3** | **Diverifikasi** | gambar, pelacakan kepala, video 360 |
| DJI Goggles Integra | **Didukung** (1.6.1) | dijalankan di Integra kami sendiri dengan installer yang dibangun; tanpa pelacakan kepala; buka *More > DJI Virtual Flight* di goggles terlebih dahulu |
| DJI Goggles 2 | Eksperimental | hanya dimulai dari layar Goggles setelah kotak risiko (atau `--experimental-bridge`); tidak kami periksa pada kode yang dirilis; firmware 01.13.00.00 terlihat, tidak ada klaim untuk yang lain |
| DJI Goggles N3 | Tidak didukung | hanya penelitian |
| Android NDK r26+ | Hanya untuk build | hanya jika Anda membangun penerima untuk goggles dari kode sumber (lihat Quick start) |

## Jendela menampilkan "Waiting for the goggles"

Lalu Windows sama sekali tidak melihat goggles di USB, dan tidak ada program yang dapat mengubah itu dari sisi PC. Setelah 12 detik jendela menampilkan apa yang ia lihat (perangkat DJI yang bukan goggles, perangkat yang tidak dapat diidentifikasi Windows, apakah goggles ini sebelumnya berfungsi di PC ini) dan apa yang harus dilakukan. Penyebab yang kami temukan di DJI Goggles 3 asli, dari yang paling sering:

| Apa yang terjadi | Apa yang dilihat PC | Apa yang harus dilakukan |
|---|---|---|
| Goggles tidur atau mati. Ditinggal sendiri mereka tertidur, dan setelah 10 menit tidur mereka mati | tidak ada | pakai mereka; jika layar tetap gelap, nyalakan: tekan tombol daya sekali, lalu tekan lagi dan tahan 2 detik |
| Goggles dinyalakan **sebelum** kabel dicolokkan. Port USB-C mereka lalu tetap dalam mode yang ditujukan untuk telepon | tidak ada, meskipun goggles menyala dan kabelnya baik | matikan dan nyalakan kembali goggles dengan kabel terhubung |
| Goggles mati tetapi mengisi daya dari PC | goggles tercantum, tetapi tidak menjawab apa pun | nyalakan mereka; jendela melanjutkan sendiri |
| Kabel hanya-isi-daya, hub, steker longgar | tidak ada, atau "Unknown USB Device" | kabel USB-C dari kotak goggles, port di PC itu sendiri |

Anda tidak perlu memulai segala sesuatu dalam urutan tertentu: jendela menunggu, dan melanjutkan sendiri saat goggles muncul. Ini juga mengembalikan gambar sendiri setelah kabel ditarik atau goggles dimulai ulang. Anda dapat membaca pesan-pesan ini tanpa perangkat keras apa pun: `python scripts/simulate_waiting.py`.