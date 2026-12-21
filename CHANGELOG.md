# Sürüm notları

Yeni sürüm çıkarırken en üste `## 0.x.y` başlığıyla ekle; bu bölüm GitHub sürüm açıklaması ve programdaki "Yenilikler" penceresi olur.

## 0.5.0
- **Unreal Engine 5:** Türkçe yama artık UE5 oyunlarının beklediği biçimde (.pak + .utoc + .ucas) üretilir; motor sürümü oyunun exe'sinden okunur. “Uygulandı ama oyun İngilizce” sorununun en sık sebebi buydu.
- **İmzalı ama anti-cheat'siz Unreal oyunları:** Yamanın yanına imza dosyası konur; gerekirse “Oyunu başlat” düğmesi oyunu Türkçe paketi yükleyecek şekilde açar (Steam oyunlarında Steam üzerinden).
- **Bethesda desteği (Skyrim, Skyrim SE/AE/VR, Fallout 4, Starfield):** Diyaloglar, görevler, kitaplar, eşyalar ve menüler oyunun arşivlerinden okunup toplu çevrilir; Türkçe dosyalar Data\Strings içine ayrıca konur, arşivlere dokunulmaz.
- **Source motoru desteği:** resource klasöründeki menü ve arayüz yazıları çevrilir; dosyanın orijinal kodlaması korunur.

## 0.4.1
- İmzalı dosyalı Unreal oyunları (çoğu Easy Anti-Cheat'li oyun) tanınıyor: bu oyunlar değiştirilmiş dosyayı yüklemediği için dosya yaması önerilmiyor.
- Bu oyunlarda “Türkçeleştir” oyunun bütün yazılarını oyuna dokunmadan okuyup önceden çeviriyor, ardından ekran çevirisini açıyor; menüler bu tablodan anında ve birebir Türkçeleşir. Toplulukta o oyunun paketi kuruluysa çeviri bedava ve anında biter.

## 0.4.0
- **Tek düğme:** Oyun sayfasında artık büyük bir “Türkçeleştir” düğmesi var. Glossa oyunun motorunu tanıyıp en iyi yöntemi kendisi seçer; diğer yöntemler “Diğer yöntemler” altında.
- **Unreal oyunlarında oyun içi çeviri (deneysel):** UE4SS ile arayüz yazıları oyunun içinde Türkçeleşir; dosya yamasının kaçırdığı menüleri tamamlar.
- **RPG Maker MV/MZ desteği:** Diyaloglar (mesaj kutusu bütünüyle), seçenekler, eşyalar, yetenekler, düşmanlar, sistem terimleri ve harita adları toplu çevrilir.
- **Ren'Py desteği:** Görsel romanlarda diyalog, seçenek ve menüler oyunun içinde Türkçeleşir; bir kez çevrilen yazı sonra Glossa kapalıyken de Türkçe görünür.
- RPG Maker ve Ren'Py'ın renk, isim ve biçim kodları çeviride bozulmaz.

## 0.3.8
- Ekran çevirisi hızlandı: ekranı okuma artık çevirinin bitmesini beklemiyor, çeviri arka planda yapılıyor; hızlı mod (paralel, düşünmesiz) ekran çevirisinde de açık.
- Harf harf ya da satır satır beliren altyazılar yarım çevrilmiyor: yazı oturunca bir kez, tamamıyla çevrilir. Tamamlanmış görünen cümlelerin çevirisi önceden başlar.
- Bir bölgedeki cümleler alt alta düzgün dizilir; Türkçesi uzayan cümle alttakini iter, üst üste binmez, başka yere kaymaz.
- Tek seferlik okuma hatası çeviriyi silip geri getirmez (titreme azaldı).
- Epic Games, GOG ve diğer klasörlerdeki oyunların kapakları oyunun adıyla Steam'den bulunur.

## 0.3.7
- Oyun içi çeviri hızlandı: toplu gelen metinler 10'arlık paketler halinde aynı anda çevrilir ve yapay zekânın “düşünme” adımı kapalıdır. Yazılar ekrana çok daha çabuk gelir.
- Kayıt sayfasında her paketin kaç saniyede çevrildiği yazar.

## 0.3.6
- Tek harfler, sayılar, tuş adları (E, F12, LMB, Ctrl+S) ve kısa kodlar (x22, A1, 4K) artık yapay zekâya gönderilmez ve kayıtta görünmez.

## 0.3.5
- Oyun içi çeviri: Glossa'yı oyun açıkken başlatınca artık oyunu yeniden açmak gerekmiyor. Glossa kapalıyken oyun hata vermez, bekler; Glossa açılınca çeviri kaldığı yerden sürer.
- Oyunun bir kez yeniden açılması gerçekten gerekiyorsa (ayarlar değiştiyse) Glossa bunu açıkça söyler.

## 0.3.4
- Oyun içi çeviride toplu gönderim düzeltildi: metinler tek tek değil, biriktirilip paket halinde gider.
- XUnity'nin toplu gönderim kotası (ilk 50 istekten sonra 30 saniyede bir) kaldırıldı.
- Paketteki tek bir sorunlu satır artık toplu gönderimi 1 dakika kapatmıyor; o satır İngilizce kalır, gerisi çevrilir.
- “x22”, “hagi.exe”, “12:30” gibi çevrilecek bir şey olmayan metinler yapay zekâya gönderilmez.

## 0.3.3
- Unity oyun içi çevirisi artık metinleri tek tek değil, 40'a kadar toplu olarak gönderiyor: menüler ve diyaloglar çok daha hızlı çevrilir, çok daha az istek harcanır.
- Daha önce kurulmuş oyunlar bir sonraki “Başlat”ta toplu gönderime kendiliğinden geçer.

## 0.3.2
- Onaylanan paketler Mağaza'da gecikmeden görünür; Mağaza açıldığında liste kendiliğinden yenilenir.

## 0.3.1
- Toplulukta yayınlamak için hesap ya da anahtar gerekmez: “Yayınla”ya bas, gitsin.
- Yayınla penceresinde oyunun adı ve Steam kapağı kendiliğinden gelir; Steam dışı kurulu oyunlar da adından bulunur.
- Ayarlar'daki Topluluk bölümü kaldırıldı.
- Anti-cheat olan oyunlarda dosya yaması artık kullanılabilir; yama oyun kapalıyken uygulanır.
- Ayarlar'daki sayı kutularının ve açılır listelerin okları görünür oldu.

## 0.3.0
- Glossa artık kurulum dosyasıyla geliyor: Python ya da `kur.bat` gerekmez.
- Otomatik güncelleme: yeni sürüm çıkınca program haber verir, tek tıkla indirip kurar ve yeniden açılır.
- Ayarlar ve çeviriler `%APPDATA%\Glossa` klasöründe saklanır; güncellemelerde korunur.
- Eski `OyunCeviri` klasöründen ayarları, çevirileri ve paketleri aktarma.
- Topluluk kütüphanesi (Mehmetsndl/glossa-library) varsayılan olarak bağlı; Mağaza ayar yapmadan açılır.
- Ayarlar'a "Hakkında" bölümü ve geliştirici bağlantıları eklendi.
