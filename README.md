# Vexor 82 RGB Studio

Kendi **Gravion Vexor 82** (Türkçe Q ISO, 82 tuşlu) mekanik klavyem için sıfırdan geliştirdiğim **özel RGB kontrol yazılımı ve HID sürücüsü**.

Orijinal sürücünün efekt seçenekleri sınırlı olduğu ve istediğim canlı animasyonları sunmadığı için, harici kütüphane (`pip install`) gerektirmeden doğrudan Windows HID katmanıyla (`ctypes`) konuşan kendi sürücümü ve kontrol arayüzümü yazdım.

## Neler Yapabiliyor?

- **Sıfırdan Yazılmış HID Sürücüsü ([`src/hid_driver.py`](src/hid_driver.py)):** Dışa bağımlılığı olmayan saf Python + Win32 API altyapısıyla klavyeye doğrudan `65` byte HID paketleri gönderir.
- **23 Canlı Yazılım Animasyonu:** USB-C üzerinden klavyeye anlık kare akışı sağlar — *Ekran Ambilight*, *WASAPI Sistem Ses Ekolayzırı*, *Şömine ve Köz*, *Sıcak Mum Işığı*, *Şimşek Fırtınası*, *Matrix Yağmuru*, *Galaksi Sarmalı*, *Yılbaşı* ve daha fazlası. Her tema kendi renk, hız ve parlaklık ayarını bağımsız saklar.
- **Klavye Belleğine Yazma (16 Donanım Modu & Tek Tuş Boyama):** Sevdiğiniz donanım efektlerini veya tuş bazlı renk düzenlerini doğrudan klavyenin kendi belleğine kaydeder; kabloyu çıkardıktan sonra **2.4GHz ve Bluetooth modlarında da kalıcı olarak** yanmaya devam eder.
- **Akıllı Masaüstü Entegrasyonu:**
  - **Sistem Tepsisi & Tekil Pencere:** Pencereyi kapattığınızda saat yanında arka planda çalışmaya devam eder.
  - **USB-C Algılama & Otomatik Uyku:** Kabloyu taktığınızda animasyonu otomatik başlatır; `Win + L` ile ekran kilitlendiğinde veya belirlediğiniz süre dokunmadığınızda LED'leri söndürüp dönüşte kaldığı yerden devam eder.
  - **Otomatik Uygulama Profilleri (İsteğe Bağlı):** İstediğiniz program veya oyun öne geldiğinde klavye temasını otomatik değiştirir.
  - **Tuş & WPM Kontrolü:** Tuşların sağlıklı basıp basmadığını (`<25 ms` çift basma kontrolü) ve yazma hızınızı görebileceğiniz dahili araç.

## Gereksinimler ve Çalıştırma

- **Sistem:** Windows 10 veya Windows 11
- **Python:** Python 3.10 veya üzeri *(hiçbir ek paket kurmanıza gerek yok)*
- **Arayüz:** Microsoft Edge / Google Chrome uygulama penceresi veya varsayılan tarayıcı

Projeyi indirdikten sonra çift tıklayarak başlatabilirsiniz:

```text
Vexor82_RGB_Studio.bat
```

veya terminalden:

```powershell
python server.py
```

## Bağlantı Hakkında Not

- **USB-C (Kablolu):** Canlı animasyonlar, donanım efektleri ve tek tuş boyama dahil tüm özellikler USB-C üzerinden sorunsuz çalışır.
- **2.4GHz & Bluetooth:** Klavyenin kendi donanım/alıcı firmware'i kablosuz modlarda `0x55` HID RGB paketlerini kabul etmediği için canlı animasyon akışı yalnızca kablo takılıyken çalışır. Kablosuz kullanmak istediğinizde kabloyla kaydettiğiniz **Donanım Efektleri** ve **Tek Tuş Boyama** ayarları 2.4GHz ve Bluetooth'ta da kalıcı şekilde çalışmaya devam eder.
- Aynı USB HID kanalına yazıp çakışmamaları için, bu yazılım açıkken üreticinin orijinal uygulamasını (`DeviceDriver.exe`) kapalı tutmanızı öneririm.

## Klasör Yapısı

```text
├── Vexor82_RGB_Studio.bat   # Penceresiz başlatıcı
├── server.py                # Yerel sunucu ve uygulama penceresi yöneticisi
├── config/                  # Kişisel ayarlar ve tema önayarları (git dışı)
├── src/                     # HID sürücü, animasyon motoru, WASAPI ses ve tepsi modülleri
└── ui/                      # Arayüz ve klavye görsel katmanları
```

## Lisans

[MIT Lisansı](LICENSE)
