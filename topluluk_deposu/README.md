<p align="center"><img src="marka/glossa_256.png" width="96"></p>

# Glossa Kütüphanesi

Glossa kullanıcılarının paylaştığı Türkçe çeviri paketleri.

- Paketlerde oyunların **orijinal metni yoktur**. Her satırda yalnızca orijinal metnin parmak izi (SHA-1'in ilk 16 karakteri) ve Türkçe çevirisi bulunur. Paketi kullanan kişinin programı kendi oyunundaki metinle eşleştirme yapar.
- Yeni paketler çekme isteği (pull request) olarak gelir. Her istekte GitHub Action paketi otomatik denetler. Depo sahibi onaylayınca paket `index.json`'a eklenir ve programdaki Topluluk sayfasında görünür.

## Depoyu kurmak (bir kez)

1. GitHub'da **herkese açık** yeni bir depo oluştur, örneğin `glossa-library`.
2. Bu klasördeki her şeyi depoya yükle: `index.json`, `packs/`, `scripts/`, `.github/`.
3. Depo ayarlarında **Settings → Actions → General → Workflow permissions** bölümünde "Read and write permissions" seçeneğini işaretle.
4. Glossa'da **Ayarlar → Topluluk** bölümüne depo adını yaz, örneğin `kullaniciadin/glossa-library`.
5. Arkadaşların da programlarında aynı depo adını yazınca kütüphaneyi görür.

## Görseller
`marka/` klasöründe depo için hazır görseller var:
- `glossa_avatar.png`: GitHub profil resmi olarak kullanılabilir.
- `glossa_kapak.png`: Depo ayarlarındaki **Social preview** görseli.
