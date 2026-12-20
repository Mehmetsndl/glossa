# Gönderim noktası

Glossa'daki **Yayınla** düğmesi paketi buraya yollar; bu da kütüphanede çekme isteği açar. Böylece gönderenlerin GitHub hesabı gerekmez. Paketler ancak sen **Merge** deyince Mağaza'da görünür. Paketlerin kendisi yine bu GitHub deposunda durur; sunucuda hiçbir şey saklanmaz, veritabanı gerekmez.

## Kendi hosting'inde (PHP) — önerilen
Gereken: PHP 7.4 veya üstü ve cURL eklentisi. Neredeyse tüm paylaşımlı hosting'lerde vardır.

1. **GitHub anahtarı:** <https://github.com/settings/personal-access-tokens/new>
   - Token name: `glossa-gonderim`, Expiration: en uzun süre
   - Repository access: **Only select repositories** → `glossa-library`
   - Repository permissions: **Contents: Read and write**, **Pull requests: Read and write**
   - **Generate token** → anahtarı kopyala
2. `php` klasöründeki üç dosyayı (`gonder.php`, `ayar.php`, `.htaccess`) hosting'inde bir klasöre yükle, ör. `public_html/glossa/`.
3. Hosting'in dosya yöneticisinde `ayar.php` dosyasını aç, anahtarı `'github_token' => '...'` tırnaklarının arasına yapıştır, kaydet.
4. Tarayıcıda `https://alanadin.com/glossa/gonder.php` adresini aç. `"hazir":true` görmelisin.
5. Bu deponun kökündeki `ayar.json` dosyasına adresi yaz:
   ```json
   { "gonderim_adresi": "https://alanadin.com/glossa/gonder.php" }
   ```
   Programlar adresi buradan okur; programı güncellemek gerekmez.

Aynı IP adresinden saatte en fazla 6 gönderim kabul edilir (sayaçlar `veri/` klasöründe tutulur). Paket boyutu sınırı hosting'in `post_max_size` ayarına bağlıdır; çoğu paket 1-3 MB'tır.

## Cloudflare Workers'ta (alternatif)
`worker.js` aynı işi yapar. Cloudflare'de bir Worker oluştur, kodu yapıştır, `GITHUB_TOKEN` adında bir Secret ekle, `ayar.json`'a Worker adresini yaz.
