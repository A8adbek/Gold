# Chocolate Print Agent v0.4

Windows 11 uchun o‘zbekcha tray agenti. Dastlab avtomatik chop etish pauzada. Agent Windows hisobiga kirganda ishga tushadi. Birinchi sozlashdan keyin Google Drive for Desktop va ochiq Chrome kerak bo‘lmaydi.

## 1. Windows agentini olish

- GitHub Actions orqali `Build Windows EXE` ishini bajaring va `ChocolatePrintAgent-Windows` artefaktidan EXE’ni oling. EXE ishga tushishi uchun Python kerak bo‘lmaydi. Build ishga tushishi uchun arxivdagi yashirin `.github/workflows/windows.yml` fayli ham repozitoriyga kirishi kerak.
- Mahalliy yig‘ish uchun Windows x64 da Python 3.12 va Python Launcher o‘rnating. Arxivni ochib, `Build-Windows.cmd` ni ishga tushiring. `dist\ChocolatePrintAgent.exe` faylini doimiy papkaga ko‘chiring va o‘sha joydan oching.
- Chop etish uchun [SumatraPDF](https://www.sumatrapdfreader.org/download-free-pdf-viewer) Windows versiyasini tayyorlang. Printer va sozlamalar oynasida kerak bo‘lsa portable `SumatraPDF.exe` faylini tanlang. Dastur yo‘li faqat mahalliy sozlamada saqlanadi.

## 2. Windows printerini tekshirish

PowerShell oynasida:

```powershell
Get-Printer | Select-Object Name, DriverName, PortName, PrinterStatus
Get-PrinterPort | Select-Object Name, PrinterHostAddress
Test-Connection <printer-ip> -Count 2
```

Epson L3250 Series navbati rasmiy Epson drayveridan foydalanishini tekshiring. WSD portida IP ustuni bo‘sh bo‘lishi mumkin. Ping javobi kelmasa, Windows navbati va Epson Status Monitor orqali holatini tekshiring.

Agentda **Printer va sozlamalar** bo‘limini oching, Windows navbatini tanlang va Google Drive shaxsiy navbat papkasining ID sini kiriting. **Epson qog‘oz turi va sifatini tanlash** tugmasidan A4, Portrait, Color, Borderless Off, haqiqiy Paper Type, mavjud eng yuqori Quality va Reduce/Enlarge Off ni tanlang. Epson qog‘oz turiga qarab sifat variantlarini o‘zgartiradi. Agent Windows navbatining A4, tik va rangli qiymatlarini tekshiradi. Epson’ga xos sifat, rang va borderless sozlamalarini drayverning o‘zida tekshiring.

SumatraPDF actual size bilan Windows navbatiga yuboradi. PDF manba piksel sonini saqlaydi. Print renderini Windows va Epson drayveri bajaradi. Epson Smart Panel bilan rang yoki tiniqlik tengligi faqat qog‘ozdagi taqqoslash bilan aniqlanadi. Epson L3250 qo‘llanmasida 3 mm minimal chet va yuqorida/pastda sifati pasayishi mumkin bo‘lgan hududlar ko‘rsatilgan. Uchta dizayn joylashadi, lekin yuqori va pastki dizaynlar shu hududlarga kirishi mumkin. Eng sifatli natijani tekshirish uchun bitta markazdagi dizayn bilan ham solishtiring.

## 3. OAuth va dry-run

1. Google Cloud’dagi oshkor bo‘lgan OAuth secret’ni almashtiring yoki yangi **Desktop app** client yarating. Eski oshkor bo‘lgan credential’ni Google Cloud’da bekor qiling. JSON’ni faqat Windows kompyuterga yuklab oling.
2. **Google hisobiga ulanish** orqali yangi JSON’ni tanlang. Navbat papkasi egasi bo‘lgan va test user ro‘yxatiga kiritilgan Google hisobiga brauzerda kiring. Ilova JSON’dagi maxfiy qiymatning avval oshkor bo‘lgan qiymatga tengligini mustaqil aniqlay olmaydi.
3. Agent Google tokenini Windows DPAPI bilan joriy foydalanuvchi uchun shifrlaydi. Navbat `drive.readonly` bilan o‘qiladi. OAuth ruxsati Drive bo‘yicha o‘qish huquqini beradi, agent kodi esa faqat belgilangan papkani va buyruqda ko‘rsatilgan PDF metadatasini tekshiradi. External / Testing rejimida refresh token odatda 7 kunda yangidan login talab qiladi.
4. **Rejim** pauzada qolganida, yangi dry-run yuborilgach tarixda `SINOV_TAYYOR` chiqishi kerak. Bir xil buyruqni qayta skanlash yoki agentni qayta ochish yangi chop etishni boshlamaydi. Dry-run va print uchun alohida Job ID ishlating.
5. **Sinov sahifasi** A4 maketini ochadi. **1 ta sinov varag‘i** tugmasi tasdiq so‘raydi. Qog‘ozda uchta 175 × 90 mm ramka va 4 mm oraliqni chizg‘ich bilan o‘lchang. So‘ng avtomatik rejimni yoqing.

## 4. ChatGPT Work bilan foydalanish

1. Mijoz rasmi asosida dizayn yarating va preview’ni tasdiqlang. Yakuniy dizayn fayli uchun 1536 × 768 px talabi saqlanadi. Generator ±10 px farqli manbalarni ham qabul qiladi.
2. **Print qil** buyrug‘i berilganda Work’da `layout.py` orqali bitta A4 PDF tayyorlanadi. Buyruq yuboruvchi Google Drive ilovasi avval PDF’ni maxsus papkaga yuklaydi. Keyin qaytgan PDF File ID va asl baytlar bilan `queue_core.make_command` orqali yangi UUID’li JSON yaratadi va shu papkaga oxirida yuklaydi.
3. JSON nomi `PRINT-<uuid>.json`, turi `application/json`. Unda protokol versiyasi, UTC timestamp, UUID, Drive PDF ID, SHA-256, bayt hajmi, 1–10 nusxa, `approved: true` va `action: "print"` bo‘ladi. Chop etmaydigan tekshiruv uchun `action: "dry-run"`. Buyruq 24 soat amal qiladi. Oddiy PDF fayl chop etilmaydi. Job ID va buyruq fayl ID uchun tarix SQLite’da doimiy saqlanadi.
4. Chop etish natijasi dasturda ko‘rinadi. `WINDOWS_QABUL_QILDI` Sumatra jarayoni muvaffaqiyatli tugaganini bildiradi. Epson qog‘ozni jismonan chiqargani alohida tekshiriladi. `TEKSHIRISH_KERAK` bo‘lsa, Windows chop etish navbatini ko‘ring. Agent noaniq buyruqni avtomatik qayta jo‘natmaydi.
5. Work rejimida alohida PDF va JSON yuklash sinovdan o‘tgan. ChatGPT oddiy chat rejimida ayni amallar mavjudligi tasdiqlanmagan. Agent Drive’ga qayta yozmaydi, shuning uchun avtomatik status chatga uzatilmaydi.

Drive papkasi shaxsiy bo‘lib qolishi kerak. Papkaga yozish ruxsati chop etish buyruqlarini berish huquqini anglatadi. Qurilmaga internetdan kirish uchun port ochish kerak emas. Avvalgi v0.2 agent ishlayotgan bo‘lsa, uni to‘xtating. v0.3 faqat yangi JSON formatiga javob beradi va oldingi agent bazasidan foydalanmaydi.

## A4 PDF va preview

```text
python layout.py output.pdf design1.png design2.png design3.png --mode contain
```

`contain` — nisbatni saqlaydi, bo‘sh joy qoldiradi. `stretch` — rasmni to‘liq 175 × 90 mm ga yoyadi. Uchta dizayn uchun chetlar 17.5 mm yon va 9.5 mm yuqori/pastda. Oraliq 4 mm. Windows oynasidagi **Yangi shablon** ham shu PDF generatoridan foydalanadi.

## Tekshiruvlar

`python -m unittest -v` PDF geometriyasi, A4 preview, rasm piksel o‘lchami, noto‘g‘ri buyruq va buzilgan PDF, dry-run, papka chegarasi, takroriy buyruq va printerga yuborishdagi noaniq natijani tekshiradi. Windows drayveri, DPAPI, shaxsiy OAuth va jismoniy chop etish Windows kompyuterida tekshiriladi.

- [Epson L3250/L3251 qo‘llanmasi](https://files.support.epson.com/docid/cpd6/cpd60185/helpcontents.html)
- [SumatraPDF chop etish argumentlari](https://www.sumatrapdfreader.org/docs/Command-line-arguments)
- [Google OAuth token muddati](https://developers.google.com/identity/protocols/oauth2/)

### Bitta A4 varaqni qayta ishlatish

Varaq printerga har safar bir xil holatda kirishi kerak. Birinchi buyurtma uchun PDF'da yuqoridagi 1-joy ishlatiladi. Shu varaqni qayta solganda 2-joyni, keyin 3-joyni tanlang. Yangi varaqda 1-joyga qayting. Agent varaqqa avval nima bosilganini aniqlay olmaydi. Chatdan yuborganda «2-joyga print qil» yoki «3-joyga print qil» deb ayting. PDF CLI uchun `--slot 2` yoki `--slot 3` ishlating. Chop etilgan qismini kesib tashlamasdan, to‘liq A4 varaqni qayta kiriting.

Windows hisobiga kirganda ishga tushish sozlamasi yoqilgan bo‘lsa, agent trayda ochiladi va saqlangan avtomatik chop etish rejimini tiklaydi. Drive uzilsa, agent taxminan 12 soniya oralatib qayta ulanadi. Muvaffaqiyatli printer yuborishdan keyin Windows tizim tovushi ishlatiladi.
