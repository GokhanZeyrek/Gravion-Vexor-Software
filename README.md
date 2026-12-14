# Vexor 82 RGB Studio

**Gravion Vexor 82** (Türkçe Q ISO, 82 tuşlu) mekanik klavye için Windows 10/11 üzerinde çalışan, harici paket (`pip install`) gerektirmeyen yerel RGB kontrol ve test stüdyosu.

## Özellikler

- **Canlı Yazılım Animasyonları (23 Tema):** USB-C bağlantısı üzerinden anlık per-key akış — *Çift Renk Akışı, Ekran Ambilight, Şömine ve Köz, Ritmik Ekolayzer (WASAPI sistem sesi), Şimşek Fırtınası, Sıcak Mum Işığı, Galaksi Sarmalı, Yılbaşı* ve daha fazlası. Her tema kendi renk, hız ve parlaklık ayarını bağımsız saklar.
- **Donanım Efektleri (16 Mod):** Klavyenin kendi dahili belleğine yazılır (`0x55 0x06`); 2.4GHz ve Bluetooth modlarında yazılım kapalıyken de kalıcı olarak çalışır.
- **Tek Tuş Boyama:** 8 hazır statik tema veya tuş bazlı serbest boyama ile klavye belleğine (`0x55 0x0B`) kalıcı kayıt.
- **Otomatik Uygulama Profilleri (İsteğe Bağlı):** Seçtiğiniz program/oyun öne geldiğinde belirlenen temaya otomatik geçiş.
- **Canlı Tuş Testi & WPM Sayacı:** Tüm OS tuşlarının basış kontrolü, `<25 ms` çift basma (chatter) tespiti ve Türkçe/İngilizce yazma hızı (WPM) ölçümü.
- **Sistem Tepsisi & Güç Yönetimi:** Pencere kapatıldığında sistem tepsisinde arka planda çalışma, USB-C takılınca otomatik başlatma, Windows açılışında tepside sessiz başlatma (`HKCU\...\Run`) ve ekran kilitlenince / boşta kalınca LED'leri otomatik söndürme.

## Gereksinimler ve Kurulum

- **İşletim Sistemi:** Windows 10 veya Windows 11 (yerel Win32 API'ler `ctypes` ile doğrudan kullanılır)
- **Python:** Python 3.10+ (ek üçüncü parti kütüphane gerekmez)
- **Tarayıcı:** Microsoft Edge veya Google Chrome uygulama penceresi (`--app` modu) ya da varsayılan tarayıcı

Projeyi çalıştırmak için repoyu indirdikten sonra çift tıklamanız yeterlidir:

```text
Vexor82_RGB_Studio.bat
```

veya terminalden:

```powershell
python server.py
```

## Bağlantı Notu (USB-C vs 2.4GHz / Bluetooth)

- **USB-C (Kablolu):** Tüm canlı animasyonlar, donanım efektleri ve tek tuş boyama komutları USB-C (`5566:000A` / `5566:0008`) üzerinden sorunsuz çalışır.
- **2.4GHz & Bluetooth:** Klavyenin mevcut donanımı kablosuz modlarda `0x55` HID RGB komutlarını kabul etmediği için canlı akış kablosuzda çalışmaz; ancak kablolu modda klavye belleğine kaydettiğiniz **Donanım Efektleri** ve **Tek Tuş Boyama** profilleri 2.4GHz ve Bluetooth'ta kalıcı olarak çalışmaya devam eder.
- Aynı anda orijinal üretici yazılımı (`DeviceDriver.exe`) ve Vexor 82 RGB Studio'yu birlikte açık bırakmamanız önerilir; iki yazılım aynı HID kanalına yazdığında çakışma yaşanabilir.

## Proje Yapısı

```text
├── Vexor82_RGB_Studio.bat   # Penceresiz başlatıcı
├── server.py                # Yerel HTTP sunucu ve pencere yöneticisi
├── config/                  # Kullanıcı ayarları ve tema önayarları (git dışı)
├── src/                     # HID sürücü, animasyon motoru, WASAPI ses ve tepsi modülleri
└── ui/                      # Tek sayfa arayüz ve klavye görsel katmanları
```

## Lisans

Bu proje [MIT Lisansı](LICENSE) ile lisanslanmıştır.
