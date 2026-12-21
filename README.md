# Glossa

Türkçe dil desteği olmayan oyunların altyazılarını, menülerini ve diğer yazılarını yapay zekâyla Türkçeye çeviren bir araç.

Program oyunu inceler, motorunu tanır ve **o oyunda en iyi çalışan yöntemi kendisi seçer**. Oyun sayfasında tek yapman gereken **Türkçeleştir**'e basmak. Diğer yöntemler isteyenler için "Diğer yöntemler" altında durur.

| Oyun motoru | Glossa ne yapar |
|---|---|
| **Unity** | Yazılar oyunun içinde, ekrana gelmeden Türkçeleşir (BepInEx + XUnity.AutoTranslator). Menüler dahil her şey. |
| **Unreal Engine 4 ve 5** | Oyunun dil dosyaları (.locres) bir kez toplu çevrilir; Unreal 5 oyunları için gereken IoStore paketi de üretilir. Dosyaları imzalı ama anti-cheat'siz oyunlarda imza dosyası eklenir. İstersen oyun içi çeviri (UE4SS, deneysel) dosyada olmayan menü yazılarını tamamlar. |
| **RPG Maker MV/MZ** | Bütün diyaloglar, seçenekler, eşyalar, yetenekler ve menüler toplu çevrilir. |
| **Ren'Py** (görsel romanlar) | Diyaloglar, seçenekler ve menüler oyunun içinde Türkçeleşir. |
| **Bethesda** (Skyrim, Fallout 4, Starfield) | Diyaloglar, görevler, kitaplar, eşyalar ve menüler toplu çevrilir; Türkçe dosyalar `Data\Strings` içine ayrıca konur. |
| **Source** (Valve ve Source oyunları) | Menü ve arayüz yazıları toplu çevrilir. |
| **Diğer her oyun** | Ekran çevirisi: ekrandaki yazı okunur, Türkçesi aynı yere yazılır. Oyuna dokunmaz. |

### Anti-cheat olan oyunlar
Oyun klasöründe Easy Anti-Cheat, BattlEye, EA Javelin, Vanguard vb. bulunursa **1. yöntem (oyun içi çeviri) kapanır**, çünkü anti-cheat oyuna eklenti yüklenmesine izin vermez. **2. yöntem (dosya yaması) açık kalır**: yama oyun kapalıyken uygulanır, oyun açıkken program uygulamayı reddeder. Oyun yamayla açılmazsa ya da dosya doğrulaması isterse oyun sayfasında **Geri al**'a bas. Ekran çevirisi (3. yöntem) her zaman kullanılabilir.

---

## Kurulum (Windows 10/11)

1. [Sürümler sayfasından](https://github.com/Mehmetsndl/glossa/releases/latest) **Glossa-Setup-x.y.z.exe** dosyasını indir ve çalıştır. Yönetici izni istemez.
   - Windows "Bilgisayarınız korundu" uyarısı gösterirse **Ek bilgi → Yine de çalıştır** de. Uyarı, kurulum dosyası dijital imzalı olmadığı için çıkar.
2. Bir yapay zekâ anahtarı al. Varsayılan Google Gemini'dir ve ücretsiz kullanım hakkı vardır:
   <https://aistudio.google.com/apikey> → **Create API key**. Program ilk açılışta anahtarı ister.

Program yeni sürüm çıktığında üstte mavi bir şeritle haber verir. **Şimdi güncelle** dersen indirir, kurar ve yeniden açılır. Ayarların ve çevirilerin `%APPDATA%\Glossa` klasöründe durur, güncellemelerde silinmez.

Eski zip sürümünü (`OyunCeviri` klasörü) kullandıysan, kurulu sürüm ilk açılışta ayarlarını ve çevirilerini aktarmayı önerir. Sonra **Ayarlar → Hakkında → Eski kurulumdan aktar** ile de yapabilirsin.

<details><summary>Kaynak koddan çalıştırmak (geliştiriciler için)</summary>

Python 3.12 kur ("Add python.exe to PATH" işaretli), bu depoyu indir, `kur.bat` ve ardından `baslat.bat` dosyasını çalıştır.
</details>

## Kullanım

Soldaki menüde beş sayfa var:

- **Mağaza:** Topluluğun paylaştığı çeviri paketleri. Vitrin, "Kütüphanendeki oyunlar için", "Yeni eklenenler" ve "En kapsamlı çeviriler" rafları ile arama içerir. Bir pakete tıkla, hangi oyununa kurulacağını seç, **Kur**.
- **Kütüphane:** Oyunların kapaklarıyla listelenir (Steam oyunlarının kapakları otomatik gelir). Bir oyuna tıklayınca oyun sayfası açılır: üç çeviri yöntemi ve **Topluluk** bölümü.
- **Ekran Çevirisi:** Ekran çevirisini başlatır. Bölgeler (altyazı, olay kaydı vb.) ve görünüm buradan ayarlanır.
- **Ayarlar:** Çeviri servisi, API anahtarı, model, toplu çeviri hızı ve topluluk ayarları.
- **Kayıt:** Programın yaptığı her şey ve hatalar burada görünür.

### Çevirini paylaşmak
Oyun sayfasının en altındaki Topluluk bölümünde üç düğme var:
- **Dosya olarak dışa aktar:** Bir `.glossa` paket dosyası üretir. Arkadaşın bu dosyayı **Paket içe aktar** ile kurar. Sunucu gerekmez.
- **Toplulukta yayınla:** Oyunun adı ve Steam kapağı kendiliğinden gelir; hesap gerekmez. Paket kütüphane sahibi onaylayınca herkesin Mağaza sayfasında görünür.
- **Paket içe aktar:** Başkasının paketini kurar.

Pakette oyunun **orijinal metni yoktur**. Her satır için yalnızca orijinal metnin parmak izi ve Türkçe karşılığı bulunur. Paketi kuran kişinin programı, kendi oyunundaki ya da ekranda okuduğu metinle eşleştirme yapar. Paket kurulunca o oyunun ekran çevirisi, oyun içi çevirisi ve dosya yaması önce bu çevirileri kullanır; yapay zekâya sadece eksik satırlar sorulur.

### Topluluk kütüphanesi
Glossa'nın topluluk kütüphanesi: <https://github.com/Mehmetsndl/glossa-library>. Program bu kütüphaneye kendiliğinden bağlanır, ayar gerekmez.
- **İndirmek** için GitHub hesabı gerekmez.
- **Yayınlamak** için GitHub hesabı ve bir anahtar gerekir. Ayarlar → Topluluk bölümündeki "Anahtar oluştur" bağlantısı gerekli izni (`public_repo`) seçili olarak açar. Gönderilen paketler, kütüphane sahibi onaylayınca herkese görünür.
- Kendi ayrı kütüphaneni kurmak istersen `topluluk_deposu` klasöründeki şablonu kullanıp Ayarlar'a o deponun adını yazabilirsin.

Eski konsol sihirbazı için: `baslat.bat konsol`.

### Ekran çevirisi
- Oyunu **kenarlıksız pencere (borderless)** modunda aç.
- **Bölge** ekle: altyazının, olay kaydının ya da görev listesinin çıktığı alanı fareyle seç. Her bölgenin kendi düzeni var:
  - **Otomatik:** Bir sonraki satıra taşan cümleleri birleştirir, ayrı satırları (olay kaydı gibi) ayrı tutar.
  - **Satır satır:** Her satır ayrı çevrilir.
  - **Tek paragraf:** Bölgedeki her şey tek metin olarak çevrilir.
- Çeviri orijinal yazının yerine, aynı hizada (sola, ortaya ya da sağa yaslı), aynı satır aralığında, yaklaşık aynı boyda ve aynı renkte çizilir.
- Kısayollar oyun açıkken de çalışır:
  - **F7:** oyun içi menü. Buradan bölgeleri açıp kapatabilir, düzenlerini değiştirebilir, yazı boyunu ayarlayabilir ve çevirileri gizleyebilirsin.
  - **F8:** bölge ekle
  - **F9:** duraklat
  - **F10:** ekrandaki menüyü/yazıları bir kez çevir
  - **Ctrl+F12:** kapat

### Ekran hafızası (menüler)
F10 ile çevrilen her ekran (ana menü, ayarlar, envanter...) hatırlanır. O ekrana tekrar döndüğünde çeviri OCR ve yapay zekâ beklenmeden anında, kendiliğinden görünür. Ekrandan çıkınca da kaybolur. Eşleştirme yalnızca yazıların olduğu alanlara bakar; menünün arkasında hareket eden bir arka plan olsa da çalışır. Kayıtlar oyun profilinde `ekran_hafizasi.pkl` dosyasında tutulur.

### Oyun dosyalarından hazırlama (anti-cheat'li oyunlar dahil)
Oyunlar sayfasında, Ekran çevirisi kartındaki **Oyun dosyalarından hazırla** düğmesi oyunun dil dosyalarını **sadece okur**, hiçbir dosyayı değiştirmez. Okunan metinler bir kez topluca çevrilir. Ekran çevirisi sonra bu hazır çevirileri kullanır:
- Daha hızlıdır ve her seferinde yapay zekâya sorulmadığı için bedavadır.
- OCR bir harfi yanlış okusa bile ("Settlngs") doğru metin bulunur.
- Bu yöntem şu oyunlarda çalışır: şifresiz Unreal pak dosyaları ve klasörde açıkça duran json/csv/po/txt dil dosyaları. Şifreli ya da özel biçimli dosyalar okunamaz; o oyunlarda ekran çevirisi normal şekilde çalışmaya devam eder.

### Açık oyunlardan seçme
Oyunlar sayfasındaki **Açık oyunlardan seç…** düğmesi çalışan oyun pencerelerini listeler. Seçtiğin oyunun klasörü exe dosyasının yerinden otomatik bulunur.

### Oyun içi çeviri (Unity) ve dosya yaması
Oyunlar sayfasında ilgili karttaki düğmeyle yapılır. Oyun içi çeviri çalışırken program açık kalmalı. Dosya yamasının çeviri tablosu "Tabloyu aç" ile Excel'de açılır. "Kaldır" ve "Geri al" düğmeleri oyunu orijinal haline döndürür.

## Çeviri kalitesini artırmak

Her oyun için `profiller/<oyun_adı>/` klasöründe iki dosya oluşur:

- **`sozluk.csv`**: Oyuna özel terimler. Örneğin `Stamina,Dayanıklılık` ya da `Arthur,Arthur` (isimler çevrilmesin diye). Yapay zekâ bu terimlere her zaman uyar.
- **`elle.csv`**: Yanlış çevrilen bir satırı buraya `orijinal,çeviri` olarak yazarsan bir dahakine o kullanılır.

Program şunları kendiliğinden yapar:
- `{0}`, `%s`, `<color=...>`, `[E]` gibi değişkenleri ve etiketleri korur. Bunlar bozulursa çeviriyi reddeder ve tekrar dener.
- Değişkenlere Türkçe ek eklemez (`{0}'ı` yerine `Hedef: {0}` gibi kurar), çünkü değişkenin değeri bilinmediğinden ünlü uyumu bozulur.
- Menü yazılarını kısa tutar ("Yeni Oyun", "Devam Et", "Ayarlar").
- Altyazı çevirirken önceki birkaç satırı bağlam olarak gönderir.
- Her çeviriyi önbelleğe alır. Aynı satır için bir daha para ödemezsin.

## Sorunlar

| Sorun | Çözüm |
|---|---|
| Türkçe harfler (ğ ş ı İ) kutucuk görünüyor | Oyunun fontunda bu harfler yok. Unity'de `ayarlar.toml` içindeki `[unity] yedek_font = "arial"` ve `ugui_font = "Arial"` ayarlarını dene. Unreal'da `[yama] turkce_harf_yoksa = "donustur"` yapıp yamayı tekrar uygula. |
| Unity: oyun açılıyor ama hiç çeviri yok | Oyun klasöründeki `BepInEx\LogOutput.log` dosyasına bak. IL2CPP oyunlarda `[unity] bepinex_il2cpp_url` ile daha yeni bir BepInEx "bleeding edge" sürümü dene. Olmazsa OCR'a geç. |
| Unreal: "pak dosyası şifreli" | Oyunun AES anahtarı gerekir. Topluluk sitelerinde oyun adı + "AES key" diye aranabilir. Anahtarı `[yama] aes_anahtari` alanına yaz. Bulamazsan OCR'ı kullan. |
| Unreal: yama yüklenmiyor | Bazı oyunlar imzasız pak dosyalarını reddeder. Bu durumda OCR'ı kullan. |
| OCR yanlış okuyor | Ekran Çevirisi sayfasında OCR motorunu RapidOCR yap (süslü fontlarda daha iyi; Python 3.12 gerektirebilir). Bölgeyi sadece yazıyı kapsayacak kadar dar seç. |
| Kurulumda "onnxruntime" hatası | RapidOCR senin Python sürümünde kurulamıyor. Kurulum yine de tamamlanır, Windows OCR kullanılır. RapidOCR'ı da istersen Python 3.12 kur, `.venv` klasörünü sil, `kur.bat`'ı tekrar çalıştır. |
| OCR yavaş | `[ocr] motor = "windows"` dene. Windows'ta İngilizce OCR paketi yoksa Ayarlar → Saat ve dil → Dil → İngilizce ekle. |
| "API anahtarı geçersiz" | `ayarlar.toml` içindeki `api_key` değerini kontrol et. |
| "Model kullanılamıyor (404)" | Google eski modelleri zamanla kapatıyor. Program açılışta bunu fark eder, önerilen yeni modele geçmeyi sorar ya da kullanılabilir modelleri listeler. Seçimin `ayarlar.toml` dosyasına kaydedilir. |

## Ücretsiz / internetsiz kullanım

[Ollama](https://ollama.com) kurup `ollama pull qwen3:8b` dersen çeviri tamamen senin bilgisayarında çalışır. `ayarlar.toml` dosyasındaki Ollama satırlarını aç. Kalitesi büyük modellerden biraz düşüktür, ekran kartı varsa hızlıdır.

## Komut satırı

```
baslat.bat                          sihirbaz
baslat.bat tani "D:\Steam\...\Oyun"   oyunu incele
baslat.bat hook "D:\...\Oyun"         Unity oyun içi çeviri
baslat.bat yama "D:\...\Oyun"         dosya yaması
baslat.bat yama-geri-al "D:\...\Oyun"
baslat.bat ocr --oyun "Oyun Adi"      ekran çevirisi
baslat.bat dene "Press any key to continue"
```

## Not
Bu araç kişisel kullanım içindir. Oyunun çevrilmiş dil dosyalarını başkalarıyla paylaşmak oyun şirketinin haklarını ihlal edebilir. Paylaşmak istersen dosyaları değil, aracı ve sözlüğünü paylaş.

Kullanılan açık kaynak projeler: [BepInEx](https://github.com/BepInEx/BepInEx), [XUnity.AutoTranslator](https://github.com/bbepis/XUnity.AutoTranslator), [repak](https://github.com/trumank/repak), [RapidOCR](https://github.com/RapidAI/RapidOCR).


## Yeni sürüm yayınlamak (geliştirici)

1. `oyunceviri/__init__.py` içindeki `__version__` değerini artır (ör. `0.3.1`).
2. `CHANGELOG.md` dosyasının en üstüne `## 0.3.1` başlığıyla yenilikleri yaz. Bu metin GitHub sürüm sayfasında ve programdaki "Yenilikler" penceresinde görünür.
3. Commit'le ve `main`'e gönder.

GitHub Actions sürüm numarasının değiştiğini görür. Yaklaşık 10 dakikada Windows'ta `Glossa.exe`'yi ve `Glossa-Setup-0.3.1.exe`'yi derler, `v0.3.1` etiketiyle yayınlar. Kurulu programlar bir sonraki açılışta güncellemeyi bildirir. Aynı sürüm zaten yayınlanmışsa hiçbir şey yapmaz.

Yayınlamadan denemek için **Actions → Sürüm yayınla → Run workflow** çalıştır; kurulum dosyası iş bitince "Artifacts" bölümünden indirilir.

## Geliştirici

**Mehmet**: [Instagram @mehmet__sndl](https://instagram.com/mehmet__sndl) · [GitHub](https://github.com/Mehmetsndl) · [lidnesdev@gmail.com](mailto:lidnesdev@gmail.com)

Öneri ve hata bildirimleri için [Issues](https://github.com/Mehmetsndl/glossa/issues) sayfasını ya da e-postayı kullanabilirsin.
