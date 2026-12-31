> แปลจาก [README ภาษาอังกฤษ](../../README.md) ที่ commit `4c347c25` หากมีข้อความแตกต่างกัน ให้ยึด README ภาษาอังกฤษเป็นหลัก

# Shramko Goggles Link

> Shramko Goggles Link เป็นโครงการ open source ที่เป็นอิสระและไม่เป็นทางการ ไม่ได้รับการพัฒนา รับรอง สนับสนุน หรือดูแลโดย DJI (SZ DJI Technology Co., Ltd.) หรือบริษัทในเครือใด ๆ ของ DJI DJI, DJI Goggles, DJI Goggles 3, DJI Goggles 2, DJI Goggles Integra และ DJI Goggles N3 เป็นเครื่องหมายการค้าของเจ้าของแต่ละราย; ในที่นี้ใช้เพื่อระบุว่าเครื่องมือนี้ใช้งานกับแว่นรุ่นใดเท่านั้น

<img src="../../packaging/icon/shramko-goggles-link.png" alt="ไอคอน Shramko Goggles Link: แว่นที่มีหน้าจอ PC อยู่ภายในและสาย USB" width="96" align="right">

**ส่งหน้าจอ PC ของคุณไปยัง DJI Goggles 3 หรือ DJI Goggles Integra ผ่านสาย USB — บินใน FPV simulator รุ่นใดก็ได้ในแว่นของคุณ พร้อมการติดตามศีรษะบน Goggles 3 ฟรีและ open source** ไม่มีช่อง HDMI ไม่มี capture card: launcher ตัวเดียวเปลี่ยนจอของคุณเป็น USB display สำหรับแว่นและส่งภาพที่ 1080p สูงสุด 100 fps

คำแปลส่วนของผู้ใช้: [Français](README.fr.md) · [Nederlands](README.nl.md) · [Türkçe](README.tr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [简体中文](README.zh-Hans.md) · [Magyar](README.hu.md) · [Polski](README.pl.md) · [বাংলা](README.bn.md).

**คุยกับเราบน [Discord](https://discord.gg/rRDyyAXRv5):** ถาม แสดงการบินของคุณ พบปะนักบินคนอื่น ๆ

**ใช้งานบน DJI Goggles 3 และ DJI Goggles Integra** นักบินหลายคนใช้งานบน Goggles 3 (firmware 01.00.1300, 1400 และ 1600); บน Integra เราและ Canaill51 เป็นผู้รัน (firmware 01.09.00.00) ฟรีและ open source

บน Goggles 3 โปรแกรมใช้ service mode ของแว่นเองและติดตั้งตัวรับขนาดเล็กไว้ข้างใน; เมื่อคุณปิด แว่นจะกลับมาที่หน้าจอ DJI เอง บน Integra ใช้หน้าจอ DJI Virtual Flight ของแว่นเองและไม่ติดตั้งอะไรลงแว่นเลย [วิธีใช้งานและสิ่งที่ควรรู้ →](../../docs/warnings.md)

<sub>การใช้งานถือว่าคุณยอมรับเงื่อนไขการใช้งาน: software open source ฟรี (AGPL-3.0) ให้ตามสภาพใช้งาน ใช้บนความเสี่ยงของคุณเอง [เงื่อนไข →](../../docs/warnings.md#terms-of-use)</sub>

**▶ ดาวน์โหลดตัวติดตั้งที่พร้อมใช้งานและดูว่าทำได้ทั้งหมด → https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/**

**▶ ตัวรับ Analog (alpha, ใช้บนความเสี่ยงของคุณเอง):** แพ็กเกจคลิกเดียวของโครงการพี่น้อง รับผ่านตัวโปรแกรม: แผง Analog FPV (ปุ่ม "Analog FPV in your goggles") จะติดตั้งเวอร์ชันที่โปรแกรมแนะนำ คุณจึงไม่ต้องเลือกไฟล์เอง รุ่นเก่า `v0.3.1-alpha-oneclick` ถูกทำเครื่องหมายว่าเก่าไว้ที่นั่นและไม่ลิงก์มาที่นี่ หากต้องการอ่านบันทึกของทุกการปล่อย ดู [รายการการปล่อยของโครงการ analog](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases) อ่าน SAFETY.md และ DISCLAIMER.md ของมันก่อน (ข้อจำกัดอยู่ในบันทึกโครงการ analog ด้านล่าง)

**▶ ดูมันทำงาน — เดโม 35 วินาที, DJI Goggles 3 เสียบเข้ากับ PC: https://youtu.be/kaMC9F0RkKg**

[![เดโม Shramko Goggles Link: เดสก์ท็อป Windows ใน DJI Goggles 3 ผ่าน USB](https://img.youtube.com/vi/kaMC9F0RkKg/maxresdefault.jpg)](https://youtu.be/kaMC9F0RkKg)

> **สถานะ (v1.8.6; บันทึกอยู่ที่ [docs/releases/1.8.6.md](../../docs/releases/1.8.6.md); 1.8.5: [docs/releases/1.8.5.md](../../docs/releases/1.8.5.md); 1.8.4: [docs/releases/1.8.4.md](../../docs/releases/1.8.4.md); 1.8.3: [docs/releases/1.8.3.md](../../docs/releases/1.8.3.md); 1.8.2: [docs/releases/1.8.2.md](../../docs/releases/1.8.2.md); 1.8.1: [docs/releases/1.8.1.md](../../docs/releases/1.8.1.md); 1.8.0: [docs/releases/1.8.0.md](../../docs/releases/1.8.0.md); 1.7.3: [docs/releases/1.7.3.md](../../docs/releases/1.7.3.md); 1.7.2: [docs/releases/1.7.2.md](../../docs/releases/1.7.2.md); 1.7.1: [docs/releases/1.7.1.md](../../docs/releases/1.7.1.md); 1.7.0: [docs/releases/1.7.0.md](../../docs/releases/1.7.0.md); 1.6.9: [docs/releases/1.6.9.md](../../docs/releases/1.6.9.md); 1.6.8: [docs/releases/1.6.8.md](../../docs/releases/1.6.8.md); 1.6.7: [docs/releases/1.6.7.md](../../docs/releases/1.6.7.md); 1.6.6: [docs/releases/1.6.6.md](../../docs/releases/1.6.6.md); 1.6.5: [docs/releases/1.6.5.md](../../docs/releases/1.6.5.md); 1.6.4: [docs/releases/1.6.4.md](../../docs/releases/1.6.4.md); 1.6.3: [docs/releases/1.6.3.md](../../docs/releases/1.6.3.md); 1.6.2: [docs/releases/1.6.2.md](../../docs/releases/1.6.2.md)):** ใช้งานได้จริงบน **DJI Goggles 3** และ **DJI Goggles Integra** การตรวจสอบสดแบบเต็มรูปแบบครั้งล่าสุดของตัวติดตั้งที่ build แล้วบน Goggles 3 คือของ 1.6.0 (หนึ่งเครื่อง, firmware 01.00.1400, 2026-12-05: จากศูนย์หลังปิด-เปิดเครื่อง หน้าต่างพร้อมใน 3.8 วินาที, จาก Start ถึงภาพใช้เวลา 29 วินาที, Stop 4.3 วินาที; ชุดต่อเนื่องในหนึ่งรอบปิด-เปิดเครื่องและเซสชัน 5 นาทีสองรอบจบลงด้วยแว่นที่กลับสู่สถานะเดิม; รายละเอียดใน [docs/releases/1.6.0.md](../../docs/releases/1.6.0.md) และ [docs/STATUS.md](../../docs/STATUS.md)); เวอร์ชันผู้สมัคร 1.6.1 ถูกรันบน Goggles 3 เครื่องเดียวกันและผ่านการตรวจสอบของหน้าต่างโปรแกรม Integra: ตัวติดตั้งที่ build แล้วแสดงภาพที่ 54-77 fps บน Integra ของเราเอง และ Canaill51 รัน 1.6.5 ที่ปล่อยแล้วบนของเขา (firmware 01.09.00.00) ดังนั้นมันจึงถูกรองรับและไม่ถูกเรียกว่าทดลองอีก **Goggles 2** ยังเป็น **ทดลอง**: หน้าต่างจะเริ่มต้นมันจากหน้าจอ Goggles เท่านั้นหลังจากติ๊กกล่องความเสี่ยง และเราไม่ได้ตรวจสอบมันเอง (ดู [ด้านล่าง](#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161)) จอ PC แสดงภายในแว่นผ่าน USB, 1080p, 50 หรือ 100 fps (ส่ง 99 ต่อวินาทีในการรัน 60 วินาทีด้วย 1.4.0; รับ 40-50 เมื่อมีซิมูเลเตอร์อยู่ด้านหน้า); บน Goggles 3 พร้อมการติดตามศีรษะ, บน Integra ไม่มี ต้องใช้ **Windows 10/11 64-bit** Goggles 3 ไม่ต้องการ **software ของ DJI**; Integra และ Goggles 2 ต้องการ USB driver ของ DJI ซึ่งมาพร้อมกับ DJI Assistant 2 กราฟิก AMD และ Intel เราไม่ได้ตรวจสอบ ดาวน์โหลดเป็นไฟล์เดียวที่มีเวอร์ชันอยู่ในชื่อ, `ShramkoGogglesLink-Setup-<version>.exe`

> **🍎 macOS (พอร์ตที่ไม่เป็นทางการ):** ส่งหน้าจอ Mac ของคุณไปยัง DJI Goggles 3 โดยใช้ hardware encoder ของ Apple ที่ ~100 fps / 1080p พร้อมการติดตามศีรษะ แพ็กเกจ beta, 1.6.5, อยู่บน[หน้าดาวน์โหลด](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/): ตรวจสอบบนแว่นโดย jonkers71 บน Mac ที่ใช้ชิป Apple, ไม่ได้ตรวจสอบบน Mac ที่ใช้ Intel การตั้งค่าและใช้งานอยู่ใน **[mac/README.md](../../mac/README.md)** มี Mac และต้องการช่วยไหม? [#263](https://github.com/AndriiShramko/shramko-goggles-link/issues/263) ใช้เวลาสิบนาทีและไม่ต้องการโค้ด; งานอื่น ๆ อยู่ใน [CONTRIBUTING](../../CONTRIBUTING.md) ตัวพอร์ตเองถูกทดสอบบน Apple Silicon (M1 Pro), macOS 15+, Goggles 3 firmware 01.00.1600

> **🐧 Linux (ทดลอง):** launcher ที่คุณรันจาก source สำหรับ DJI Goggles 3 เท่านั้น: X11 และ Wayland พร้อม `--capture pipewire` เราไม่ได้รันมันบนแว่นเอง เริ่มจากที่นี่: **[linux/README.md](../../linux/README.md)**

---

> **ทีมชุมชน:** contributors สร้างเวอร์ชันสำหรับ Mac และ Linux และทำงานบน Goggles 2 และ N3; แต่ละเวอร์ชันจะกลายเป็นอย่างเป็นทางการหลังการตรวจสอบ Integra ถูกรองรับตั้งแต่ 1.6.1 N3 เป็นแบบทดลองในหน้าต่างตั้งแต่ 1.7.2 (มันจะเริ่มต้นหลังจากที่คุณยอมรับคำเตือนของมันเท่านั้น; ผู้ทดสอบจากชุมชนได้ภาพบน firmware N3 บางตัว เราไม่มี N3 และไม่ได้ตรวจสอบมันเอง; [บันทึก firmware](../../docs/n3-firmware.md)) เจ้าของยังช่วยงานวิจัยได้ด้วย[เครื่องมือทดลอง](../../docs/warnings.md#dji-goggles-n3-experimental-tools) (ปิดไว้ตามค่าเริ่มต้น) — [พบทีม](#build-it-with-us-the-team) และเข้าร่วม
>
> **🤝 ช่วยสร้างมันด้วย AI agent ของคุณ — ไม่ต้องเขียนโปรแกรม** ทุก issue ที่เปิดอยู่มีระดับ: [แผน chat $20](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+20%24-chat%22) (งานวิจัย, การทดสอบบนแว่นของคุณ, คำแปล), [coding agent ~$100](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+agent-100%22), [agent จากแผนสูงสุด](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+agent-200%22), [pro](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+pro%22) contributors ทุกคนได้รับการยกย่อง เริ่มจากที่นี่: [คู่มือ](https://github.com/AndriiShramko/shramko-goggles-link/discussions/55) และ [CONTRIBUTING.md](../../CONTRIBUTING.md#start-here-contribute-with-your-ai-agent)

> **งานวิจัย: ภาพจากแว่นไปยัง PC หรือโทรศัพท์** ต้องการความช่วยเหลือ: โค้ดแรก, [เครื่องบันทึก Goggles 3 สำหรับ Windows](../../tools/goggles-recv/README.md), ยังไม่ได้ลองบนแว่นจริง ดู[แผน](../../docs/goggles-to-device/PLAN.md)และ[prompt ที่พร้อมใช้](../../docs/goggles-to-device/AGENT_PROMPT.md)สำหรับ AI agent ของคุณและแว่นของคุณเอง

> **Analog FPV ใน DJI Goggles 3 — โครงการพี่น้อง [Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link)** เวอร์ชัน alpha ของมันแสดงภาพของกล้องโดรน analog 5.8 GHz ภายใน Goggles 3 **แบบมีสี, พร้อม OSD ของตัวควบคุมการบิน**, รับโดยวิทยุของแว่นเอง (firmware 01.00.1600: v0.5.4; 01.00.1400: v0.4.x) ติดตั้งมันจากแผง Analog FPV ของโปรแกรมนี้ (Keep ก่อนตั้งแต่ 1.8.0) Goggles 2 และ N3: Try ทดลองใน [v0.6.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.6.0-alpha), เรายังไม่ได้รัน, ต้องการผู้ทดสอบ ใช้บนความเสี่ยงของคุณเองและอ่าน SAFETY.md และ DISCLAIMER.md ของมันก่อน [หน้า analog](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/#analog) · [ความช่วยเหลือด้วย AI agent ของคุณ](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/contribute/README.md) · [สิ่งที่ใช้งานได้และไม่ได้](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/KNOWLEDGE.md)

## แว่นรุ่นใดและอะไรใช้งานได้

**ใช้งานได้:** ถูกปล่อยและเราตรวจสอบแล้วบนแว่นของเราเอง **Beta:** ถูกปล่อยแล้ว แต่เราไม่ได้ตรวจสอบบนแว่นหรือคอมพิวเตอร์เหล่านี้; มันใช้งานได้จริงสำหรับบางคน **กำลังพัฒนา:** มี branch หรือ pull request อยู่ ยังไม่ได้ปล่อย **วางแผนไว้:** ยังไม่มีโค้ด เป็นงานหรือการวิจัย **—:** ไม่ได้วางแผนไว้

| รายการ | Goggles 3 | Integra | Goggles 2 | Goggles N3 | FPV Goggles V1/V2 |
|---|---|---|---|---|---|
| หน้าจอ PC ในแว่น (เกมใดก็ได้, ซิมูเลเตอร์, วิดีโอ) | **ใช้งานได้** (1.8.0; firmware 01.00.1300, 1400, 1600) | **ใช้งานได้** ตั้งแต่ 1.6.1 (หน้าจอ DJI Virtual Flight ของแว่น, การ์ดจอใดก็ได้ตั้งแต่ 1.8.6: ซีพียูเข้ารหัสเมื่อการ์ดทำไม่ได้, ส่งไปยัง Integra ของเราที่ 60, 45 และ 30 ภาพต่อวินาที, ไม่มีใครมองผ่านมัน; USB driver ของ DJI จาก DJI Assistant 2) | **Beta**, เราไม่ได้ตรวจสอบ: ใช้บนความเสี่ยงของคุณเอง, เราไม่มี Goggles 2 | **Beta** ตั้งแต่ 1.7.2, เราไม่ได้ตรวจสอบ: ผู้ทดสอบจากชุมชนได้ภาพบน firmware บางตัว, เราไม่มี N3 | — |
| การติดตามศีรษะในซิมูเลเตอร์ (opentrack, 100 Hz) | **ใช้งานได้** | — (แว่นไม่ให้มันออกมา) | ยังไม่ได้ตรวจสอบ | ยังไม่ได้ตรวจสอบ | — |
| วิดีโอ 360 (DeoVR, YouTube 360) โดยการหมุนศีรษะ | **ใช้งานได้** | มีภาพ, ไม่มีการหมุนศีรษะ | ยังไม่ได้ตรวจสอบ | ยังไม่ได้ตรวจสอบ | — |
| ซิมูเลเตอร์ [ShramkoGSFPV](https://gsfpv.flyreelstudio.eu/en/) ของเรา (เบราว์เซอร์, สแกน 3D Gaussian splat) พร้อมไจโรของแว่น | **ใช้งานได้** | มีภาพแต่ไม่มีการติดตามศีรษะ | **Beta**, เป็นหน้าจอ PC | **Beta**, เป็นหน้าจอ PC | — |
| ภาพจากแว่นไปยัง PC: วิดีโอสดและการบันทึก | **กำลังพัฒนา** สำหรับ 1.8.1: แท็บ "Goggles → PC" บน Windows และ Mac, ผ่าน USB LiveView มาตรฐานของแว่น; ยังไม่ได้รันสดกับโดรน | **วางแผนไว้**: ยังไม่มีใครมีโค้ดเปิดสำหรับมัน | **วางแผนไว้**: ยังไม่มีใครมีโค้ดเปิดสำหรับมัน | **วางแผนไว้**: รู้จักเฉพาะพร้อม root บน firmware 0900, ไม่ใช่โค้ดของเรา | **วางแผนไว้**: มีโค้ดของคนอื่นอยู่ (voc-poc, วิดีโอจากโดรน) |
| หน้าจอแว่นทั้งหมดบน PC: เมนู, OSD, ไฟล์, ไม่ต้องใช้โดรน | **กำลังพัฒนา**: LiveView เดียวกับ Camera View Recording เปิด; นักวิจัยคนอื่นแสดงไว้, เรากำลังตรวจสอบมันสด ๆ | **วางแผนไว้** | **วางแผนไว้** | **วางแผนไว้** (root, firmware 0900) | — |
| Telemetry (OSD) เปิดหรือปิดบน PC | ดิจิทัล: ตั้ง Camera View Recording บนแว่น (ON พร้อม OSD, OFF กล้องสะอาด); การสลับมันจาก PC เป็น **วางแผนไว้** | **วางแผนไว้** | **วางแผนไว้** | **วางแผนไว้** | — |
| Analog 5.8 GHz ในแว่น ([Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link)) | **ใช้งานได้** (alpha): มีสี, OSD ของตัวควบคุมการบิน; firmware 1600: v0.5.4, 1400: v0.4.x; แผง Analog ในโปรแกรมนี้, Keep ก่อนตั้งแต่ 1.8.0 | **วางแผนไว้**: 1.8.0 บอกว่า "ยังไม่สามารถทำได้"; การวิจัยวิทยุใน PR #169 ของโครงการ analog | **Beta**: Try ทดลองใน v0.6.0-alpha จาก PC, จนกว่าจะปิดแว่น; ยังไม่ได้ตรวจสอบสด, เราไม่มี Goggles 2 | **Beta**: Try ทดลองใน v0.6.0-alpha บน firmware 01.00.0900; ยังไม่ได้ตรวจสอบสด, เราไม่มี N3; ไม่มีการติดตั้งถาวร | — |
| ภาพ Analog บน PC | **กำลังพัฒนา**: stream ของมันเองจากแพ็กเกจ analog | — | — | **วางแผนไว้** | — |

บน analog OSD เป็นส่วนหนึ่งของสัญญาณวิดีโอ: สามารถปิดได้เฉพาะบนตัวควบคุมการบิน (OSD DISABLE ใน Betaflight) แล้วมันก็จะหายไปจากแว่นด้วย

## คำถามที่มันตอบไว้

- **ฉันจะใช้ DJI Goggles 3 เป็นจอ monitor ของ PC ได้อย่างไร?** เสียบแว่นเข้ากับ PC ด้วยสาย USB แล้วรัน Shramko Goggles Link มันทำให้แว่นเป็น USB display และส่งหน้าจอ Windows ของคุณเข้าไปข้างใน — ไม่มี HDMI, ไม่มี capture card
- **ฉันจะบิน FPV simulator ใน DJI Goggles 3 ได้ไหม?** ได้ รัน simulator ของคุณ (Liftoff, VelociDrone, [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) ฟรีของเรา, หรืออะไรก็ตามบนหน้าจอ) แล้วมันจะปรากฏในแว่น พร้อมการติดตามศีรษะจากแว่นป้อนเข้า simulator
- **DJI Goggles 3 เป็น PC display ผ่าน USB พร้อมการติดตามศีรษะ — เป็นไปได้ไหม?** ได้ นั่นคือสิ่งที่เครื่องมือนี้ทำอยู่ในวันนี้พอดี: 1080p, ~100 fps, การติดตามศีรษะ 100 Hz ส่งต่อไปยัง opentrack
- **ฉันต้องการ capture card หรือพอร์ต HDMI บนแว่นไหม?** ไม่ DJI Goggles 3 ไม่มีช่อง HDMI input; สิ่งนี้ส่ง H.264 ที่เข้ารหัสด้วย hardware ผ่านสาย USB โดยตรง
- **ฉันจะส่งการติดตามศีรษะจาก DJI Goggles 3 ไปยังเกมหรือ simulator บน PC ได้ไหม?** ได้ — ท่าทางของแว่น (yaw/pitch/roll, 100 Hz) ถูกส่งไปยัง opentrack (UDP 4242) ดังนั้นคุณจึงสามารถมองไปรอบ ๆ ได้
- **ฉันต้องการอะไรเพื่อรันมัน?** Windows 10/11 64-bit และ DJI Goggles 3 บนสาย USB-C (สำหรับ Integra ดู[ด้านล่าง](#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161)) ไม่มีอย่างอื่น: ไม่มี DJI Assistant 2, ไม่มีการ์ดจอเฉพาะเจาะจง โปรแกรมจะติดตั้ง Windows USB driver เองในการรันครั้งแรก (การยืนยันของ Windows หนึ่งครั้ง)
- **มันใช้งานกับ DJI Goggles Integra หรือ Goggles 2 ไหม?** Integra: ใช่, ตั้งแต่ 1.6.1 มันถูกรองรับ; เรารันมันบน Integra ของเราเอง (เปิด *More > DJI Virtual Flight* บนแว่นก่อน; Integra ไม่มีการติดตามศีรษะ) ถ้า Start ครั้งแรกไม่แสดงอะไร ให้กด Stop แล้ว Start อีกครั้ง; 1.6.1 ควรถือว่ามันจะเกิดน้อยลง แต่เรื่องนี้ยังไม่ได้พิสูจน์ Goggles 2: เป็นแบบทดลองเท่านั้น (หน้าต่างจะเริ่มต้นมันจากหน้าจอ Goggles หลังจากกล่องความเสี่ยง) เราไม่ได้ตรวจสอบมันเอง; ดู[ด้านล่าง](#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161) N3 เป็นแบบทดลองในหน้าต่างตั้งแต่ 1.7.2: มันจะเริ่มต้นหลังจากที่คุณยอมรับคำเตือนเท่านั้น; ผู้ทดสอบจากชุมชนได้ภาพบน firmware N3 บางตัว เราไม่มี N3 และไม่ได้ตรวจสอบมันเอง ([บันทึก firmware](../../docs/n3-firmware.md)) เจ้าของยังช่วยงานวิจัยได้ด้วยเครื่องมือทดลอง (ปิดไว้ตามค่าเริ่มต้น)
- **มันใช้งานบน Mac หรือ Linux ไหม?** กับ DJI Goggles 3 เท่านั้น Mac: แพ็กเกจ beta, [mac/README.md](../../mac/README.md) Linux: launcher ทดลองจาก source, [linux/README.md](../../linux/README.md)
- **ทำไม PC ของฉันถึงไม่มอง DJI Goggles 3 บน USB เลย?** ปกติแล้วแว่นหลับสนิท, ปิดอยู่, หรือถูกเปิดก่อนที่สายจะเสียบ — ดู[หน้าต่างบอกว่า "Waiting for the goggles"](#the-window-says-waiting-for-the-goggles) ด้านล่าง

## มันทำอะไรได้บ้าง

แว่น DJI ไม่มีช่อง HDMI input ดังนั้นโดยปกติคุณจึงไม่สามารถแสดงจอ monitor ของคอมพิวเตอร์ในแว่นได้ Shramko Goggles Link ทำให้แว่นเป็น **USB display สำหรับ PC ของคุณ**: มันจับภาพหน้าจอ, เข้ารหัสเป็น H.264 บน NVIDIA GPU ของคุณ (NVENC), ส่งผ่านสาย USB เข้าไปในแว่น, ที่ซึ่ง hardware decoder นำมันไปแสดงบนเลนส์ ผลลัพธ์ดีพอที่จะบิน simulator ได้: 1080p ที่ 50 หรือ 100 เฟรมต่อวินาที, พร้อมการติดตามศีรษะจากแว่นส่งกลับไปยัง PC ความหน่วงที่เราวัดได้, และแต่ละตัวเลขหมายถึงอะไร, อยู่ใน [docs/STATUS.md](../../docs/STATUS.md)

- **launcher ตัวเดียว, ไม่ต้องมีขั้นตอนด้วยมือ** มันระบุรุ่นของแว่นผ่าน USB แล้วรันเส้นทางที่ถูกต้องให้คุณเอง
- **DJI Goggles 3 (ตรวจสอบสดแล้ว):** ตัวรับรันในแว่นผ่าน USB-debug (ADB) root; ตัวส่ง Windows (`eyepiece-pc`) ส่ง NVENC H.264 และโปรโตคอล Eyepiece. root และ process ที่ inject ไว้จะอยู่จนกว่าจะปิดแว่น; SELinux จะกลับสู่สถานะ enforcing เมื่อโปรแกรมหยุด (หรือมันพิมพ์ขั้นตอนการกู้คืน); ไฟล์ใน `/vendor/natartos/` และ `/data/local/tmp/` จะอยู่จนกว่า `--uninstall`. มันไม่เคยเขียนลง `/system`
- **DJI Goggles Integra (ถูกรองรับตั้งแต่ 1.6.1) และ Goggles 2 (ทดลอง):** ผ่านหน้าจอ *DJI Virtual Flight* ในตัว (built-in) ของแว่น; ไม่มีการติดตามศีรษะ Integra ถูกรันบนแว่นจริงด้วยตัวติดตั้งที่ build แล้ว; Goggles 2 โดย contributors คนเดียวเท่านั้นบนโค้ดรุ่นก่อน
- **การติดตามศีรษะ:** ทิศทางของแว่น (100 Hz) ถูกส่งต่อไปยัง opentrack (UDP 4242) ดังนั้นคุณจึงสามารถมองไปรอบ ๆ ใน simulator ได้
- **เพื่อนร่วมงานกับ FPV simulator ของเรา** — บิน [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) ในแว่นของคุณ

## สิ่งที่ต้องมี

| สิ่งที่ต้องมี | จำเป็นไหม | หมายเหตุ |
|---|---|---|
| Windows 10/11, 64-bit | ใช่ | สำหรับตัวติดตั้ง Mac: แพ็กเกจ beta, ดู [mac/README.md](../../mac/README.md) Linux: ทดลอง, จาก source, ดู [linux/README.md](../../linux/README.md) ทั้งสองสำหรับ Goggles 3 เท่านั้น |
| การ์ดจอ | ใดก็ได้ | ลองตามลำดับ: NVIDIA (`h264_nvenc`), AMD (`h264_amf`), Intel (`h264_qsv`), แล้วซีพียู (`libx264`, 50 fps) ทดสอบสดแล้ว: NVIDIA และซีพียูเท่านั้น; AMD และ Intel ยังไม่ได้ลองบน hardware จริง Integra และ Goggles 2: NVIDIA หรือ AMD, และตั้งแต่ 1.8.6 ซีพียูเมื่อการ์ดทำไม่ได้ (ส่งไปยัง Integra ของเรา, รูปลักษณ์ของภาพไม่ได้ตรวจสอบ; ไม่มี Intel encoder บนเส้นทางนี้) |
| DJI Assistant 2 | ไม่ | Goggles 3 เท่านั้น (Integra และ Goggles 2 ต้องการ USB driver ที่มาพร้อมกับมัน): ใช้งานได้กับ driver เก่าของมัน (`libusb0_dji`), driver ใหม่ (`libusb0_device`, Assistant ตั้งแต่ ส.ค. 2023 เป็นต้นไป) และไม่มีมัน: จากนั้น WinUSB driver ของ Windows เองจะถูก bind กับแว่นในการรันแรก ปิดมันก่อนคุณเริ่ม: มันเก็บแว่นไว้สำหรับตัวมันเอง ตั้งแต่ 1.7.1 โปรแกรมจะไม่แตะแว่นในขณะมันเปิดอยู่: มันจะถามก่อนปิดมัน, และไม่จบหน้าต่าง Assistant ที่เปิดอยู่ด้วยแรง **เวอร์ชัน 1.1.0 ถึง 1.7.0 ปิดมันด้วยแรง: อย่าเริ่มพวกมันในขณะ Assistant กำลังอัปเดต firmware ของแว่น** |
| **DJI Goggles 3** | **ตรวจสอบแล้ว** | ภาพ, การติดตามศีรษะ, วิดีโอ 360 |
| DJI Goggles Integra | **รองรับแล้ว** (1.6.1) | รันบน Integra ของเราเองด้วยตัวติดตั้งที่ build แล้ว; ไม่มีการติดตามศีรษะ; เปิด *More > DJI Virtual Flight* บนแว่นก่อน |
| DJI Goggles 2 | ทดลอง | จะเริ่มต้นจากหน้าจอ Goggles เท่านั้นหลังจากกล่องความเสี่ยง (หรือ `--experimental-bridge`); เราไม่ได้ตรวจสอบบนโค้ดที่ปล่อยแล้ว; firmware 01.13.00.00 ถูกเห็น, ไม่อ้างสำหรับอื่น |
| DJI Goggles N3 | ทดลอง (1.7.2+) | ในหน้าต่างหลังจากที่คุณยอมรับคำเตือนของมัน; ผู้ทดสอบจากชุมชนได้ภาพบน firmware บางตัว, เราไม่ได้ตรวจสอบ (ไม่มี N3) |
| Android NDK r26+ | สำหรับ build เท่านั้น | เฉพาะหากคุณ build ตัวรับบนแว่นจาก source (ดู Quick start) |
