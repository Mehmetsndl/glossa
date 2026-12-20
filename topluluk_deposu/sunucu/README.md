# Gönderim sunucusu

Glossa'daki **Yayınla** düğmesi paketi bu sunucuya yollar; sunucu kütüphanede çekme isteği açar. Böylece paket gönderenlerin GitHub hesabı olması gerekmez. Paketler ancak sen **Merge** deyince Mağaza'da görünür.

Sunucu Cloudflare Workers üzerinde çalışır ve ücretsizdir. Bir kez kurulur.

## 1. GitHub anahtarı
1. <https://github.com/settings/personal-access-tokens/new> sayfasını aç.
2. **Token name:** `glossa-gonderim`. **Expiration:** en uzun süreyi seç (süresi dolunca yenisini 3. adımdaki gizli değere yapıştırırsın).
3. **Repository access:** *Only select repositories* → `glossa-library`.
4. **Permissions → Repository permissions:** `Contents: Read and write`, `Pull requests: Read and write`.
5. **Generate token** de ve anahtarı kopyala. Anahtar sadece bu depoya ve sadece bu iki izne sahiptir.

## 2. Cloudflare Worker
1. <https://dash.cloudflare.com/sign-up> ile ücretsiz hesap aç.
2. **Workers & Pages → Create → Create Worker** (Hello World). Adı: `glossa-gonderim` → **Deploy**.
3. **Edit code** → içindekileri sil, bu klasördeki `worker.js` dosyasının tamamını yapıştır → **Deploy**.
4. Worker sayfasında **Settings → Variables and Secrets → Add**: Type **Secret**, Name `GITHUB_TOKEN`, Value: 1. adımdaki anahtar → **Deploy**.
5. Worker adresini kopyala (`https://glossa-gonderim.<hesap-adın>.workers.dev`). Tarayıcıda `/durum` ekleyerek açınca `"hazir":true` görmelisin.

İsteğe bağlı: aynı adresten saatte 6'dan fazla gönderimi engellemek için **Storage & Databases → KV** altında bir ad alanı oluştur, Worker'a `SINIR` adıyla bağla.

## 3. Programa adresi bildir
Deponun kökündeki `ayar.json` dosyasında `gonderim_adresi` değerine Worker adresini yaz ve kaydet:

```json
{ "gonderim_adresi": "https://glossa-gonderim.<hesap-adın>.workers.dev" }
```

Programlar adresi bu dosyadan okur; programı güncellemek gerekmez.
