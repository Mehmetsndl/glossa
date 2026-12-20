// Glossa gönderim sunucusu (Cloudflare Worker)
//
// Program "Yayınla" deyince paketi buraya yollar. Sunucu paketi kütüphane deposunda yeni bir
// dala koyar ve çekme isteği (pull request) açar. Kimsenin GitHub hesabı gerekmez; paketler
// ancak depo sahibi onaylayınca Mağaza'da görünür. Ayrıntılı denetimi depodaki GitHub Action yapar.
//
// Gerekenler (Cloudflare > Worker > Settings > Variables and Secrets):
//   GITHUB_TOKEN  (Secret)  glossa-library için Contents + Pull requests yazma izinli ince ayarlı anahtar
//   SINIR         (KV, isteğe bağlı)  aynı adresten saatte en fazla 6 gönderim

const REPO = "Mehmetsndl/glossa-library";
const BRANCH = "main";
const MAX_B64 = 34 * 1024 * 1024;          // ~25 MB paket
const PER_HOUR = 6;

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": "*" },
  });

const slug = (s) =>
  (s || "oyun")
    .toLowerCase()
    .replace(/ç/g, "c").replace(/ğ/g, "g").replace(/ı/g, "i").replace(/ö/g, "o").replace(/ş/g, "s").replace(/ü/g, "u")
    .normalize("NFKD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60) || "oyun";

const clean = (s, n) => String(s ?? "").replace(/[\u0000-\u001f<>`]/g, " ").trim().slice(0, n);

async function gh(env, method, path, body) {
  const r = await fetch(`https://api.github.com${path}`, {
    method,
    headers: {
      authorization: `Bearer ${env.GITHUB_TOKEN}`,
      accept: "application/vnd.github+json",
      "x-github-api-version": "2022-11-28",
      "user-agent": "glossa-gonderim",
      ...(body ? { "content-type": "application/json" } : {}),
    },
    body,
  });
  return r;
}

async function limited(env, ip) {
  if (!env.SINIR || !ip) return false;
  const key = `ip:${ip}:${Math.floor(Date.now() / 3600000)}`;
  const n = parseInt((await env.SINIR.get(key)) || "0", 10);
  if (n >= PER_HOUR) return true;
  await env.SINIR.put(key, String(n + 1), { expirationTtl: 3700 });
  return false;
}

async function submit(request, env) {
  if (!env.GITHUB_TOKEN) return json({ hata: "Sunucu ayarlanmamış (GITHUB_TOKEN yok)." }, 500);
  const len = parseInt(request.headers.get("content-length") || "0", 10);
  if (len > MAX_B64) return json({ hata: "Paket çok büyük (en fazla 25 MB)." }, 413);
  if (await limited(env, request.headers.get("cf-connecting-ip")))
    return json({ hata: "Bu saat için gönderim sınırına ulaştın; biraz sonra tekrar dene." }, 429);

  let info;
  try {
    const raw = atob(request.headers.get("x-glossa-bilgi") || "");
    info = JSON.parse(new TextDecoder().decode(Uint8Array.from(raw, (c) => c.charCodeAt(0))));
  } catch {
    return json({ hata: "Paket bilgisi okunamadı. Programı güncelle." }, 400);
  }
  const content = (await request.text()).trim();
  // gzip başlığı base64'te "H4sI" ile başlar; içerik denetimini GitHub Action yapar
  if (content.length < 40 || content.length > MAX_B64 || !content.startsWith("H4sI") || !/^[A-Za-z0-9+/=]+$/.test(content.slice(-64)))
    return json({ hata: "Geçerli bir Glossa paketi değil." }, 400);

  const id = clean(info.id, 16).replace(/[^0-9a-f]/g, "");
  const game = clean(info.game, 120);
  if (id.length < 8 || !game) return json({ hata: "Paket bilgisi eksik." }, 400);
  const entries = Math.max(0, parseInt(info.entries, 10) || 0);
  const g = slug(game);
  const branch = `gonderim/${g}-${id}`;
  const path = `packs/${g}/${id}.glossa`;

  const ref = await gh(env, "GET", `/repos/${REPO}/git/ref/heads/${BRANCH}`);
  if (!ref.ok) return json({ hata: `Kütüphaneye ulaşılamadı (${ref.status}).` }, 502);
  const sha = (await ref.json()).object.sha;

  const mk = await gh(env, "POST", `/repos/${REPO}/git/refs`, JSON.stringify({ ref: `refs/heads/${branch}`, sha }));
  if (mk.status === 422) {
    // aynı paket daha önce gönderilmiş
    const open = await gh(env, "GET", `/repos/${REPO}/pulls?state=all&head=${REPO.split("/")[0]}:${encodeURIComponent(branch)}`);
    const list = open.ok ? await open.json() : [];
    return json({ adres: list[0]?.html_url || `https://github.com/${REPO}/pulls`, zaten: true });
  }
  if (!mk.ok) return json({ hata: `Dal oluşturulamadı (${mk.status}).` }, 502);

  const put = await gh(env, "PUT", `/repos/${REPO}/contents/${path}`,
    `{"message":${JSON.stringify(`${game}: Türkçe çeviri paketi (${entries} satır)`)},"branch":${JSON.stringify(branch)},"content":"${content}"}`);
  if (!put.ok) return json({ hata: `Paket yüklenemedi (${put.status}).` }, 502);

  const author = clean(info.author, 40) || "anonim";
  const body = [
    `**Oyun:** ${game}`,
    `**Satır:** ${entries}`,
    `**Elle düzeltilen:** ${parseInt(info.reviewed, 10) || 0}`,
    `**Model:** ${clean(info.model, 60) || "-"}`,
    `**Steam:** ${/^\d+$/.test(info.appid || "") ? `[${info.appid}](https://store.steampowered.com/app/${info.appid})` : "-"}`,
    `**Gönderen:** ${author}`,
    `**Glossa sürümü:** ${clean(info.version, 20) || "-"}`,
    "",
    clean(info.notes, 600),
    "",
    "_Glossa programından hesapsız gönderildi. Pakette orijinal oyun metni yoktur, sadece parmak izi + çeviri. " +
      "Denetim yeşilse birleştirmen yeterli._",
  ].join("\n");
  const pr = await gh(env, "POST", `/repos/${REPO}/pulls`, JSON.stringify({
    title: `${game} - Türkçe çeviri (${author})`, head: branch, base: BRANCH, body,
  }));
  if (!pr.ok) return json({ hata: `Çekme isteği açılamadı (${pr.status}).` }, 502);
  return json({ adres: (await pr.json()).html_url });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "POST" && url.pathname === "/gonder") {
      try {
        return await submit(request, env);
      } catch (e) {
        return json({ hata: `Sunucu hatası: ${e.message || e}` }, 500);
      }
    }
    if (url.pathname === "/" || url.pathname === "/durum")
      return json({ glossa: true, hazir: Boolean(env.GITHUB_TOKEN), depo: REPO });
    return json({ hata: "Bulunamadı" }, 404);
  },
};
