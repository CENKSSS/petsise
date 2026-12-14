# KapakKontrol

Şişe kapağını C270 kamerayla canlı kontrol eder: **KAPALI / YARIM / AÇIK**.

## Açma
- `Baslat.bat`: gerçek kamerayla açar. Başka bilgisayarda ilk açılışta kurulumu kendisi yapar (Python 3.11 ve internet gerekir).
- `Simulasyon.bat`: kamera olmadan, çizilmiş şişelerle açar. Kayıtları ayrı tutulur, gerçek sonuç yerine kullanılmaz.

## İlk kullanım
1. C270'i, şişe tutucuyu ve ışığı sabitleyin. Kamera kapağa yandan, yaklaşık 20° yukarıdan baksın.
2. Arka plan mat ve kapaktan farklı renkte olsun.
3. Ayar ekranında kamerayı seçin, otomatik pozlamayı kapatıp pozlamayı ayarlayın.
4. K'ya basıp şişeyi öğretin. Kamera, ışık veya şişe modeli değişirse yeniden yapın.

## Doğruluk testi
Test ekranında şişeyi koyun, karar gelince şişenin gerçek durumunu 1 / 2 / 3 ile seçin.
Tablo ve doğruluk oranı kendiliğinden oluşur, CSV olarak alınabilir.

## Kısayollar
Space: fotoğraf kaydet · F11: tam ekran · K: şişeyi öğret · R: sayaçları sıfırla

## Kayıtlar
`data/` klasöründe durur: `kapak.db` (sonuçlar), `fotograflar/`, `ayar/`. İnternete bir şey gönderilmez.

## Geliştirici
Otomatik testler: `.venv\Scripts\python.exe -m pytest`
