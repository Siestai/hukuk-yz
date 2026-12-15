# e2e (Playwright)

Canlı bir yığına karşı koşan uçtan uca testler. **CI'da koşmaz** (orada yığın yok); Vitest bu
klasörü taramaz.

```bash
# app: sahte (fixture) chat arka ucu, http için çerez Secure olmasın
CHAT_BACKEND=fixture COOKIE_SECURE=false uv run uvicorn app.main:app --port 8000
# giriş yapacak bir kullanıcı (rolü önemsiz): make user email=e2e@example.test name='E2E' role=user
APP_API_URL=http://localhost:8000 pnpm build && APP_API_URL=http://localhost:8000 pnpm start
E2E_EMAIL=e2e@example.test E2E_PASSWORD='...' BASE_URL=http://localhost:3000 pnpm e2e   # services/web içinde
```

Ortam değişkenleri: `E2E_EMAIL`, `E2E_PASSWORD` (gerekli, repoya yazılmaz), `BASE_URL`
(varsayılan `http://localhost:3000`, `pnpm start`'ın portu; dashboard da 3000'de açıldığı için ikisi birlikte koşarken bunu `PORT` ile başka porta alıp `BASE_URL`'i ayarla), `E2E_ACCEPT_TERMS` (`1` ise `signIn` onay bekleyen e2e kullanıcısı için `/onay`'ı kabul eder; yoksa `/onay`'a düşmek açık hatadır: "e2e kullanıcısı onay bekliyor; E2E_ACCEPT_TERMS=1 ile çalıştırın". Kullanıcıyı ilk kez hazırlarken bir kez `1` ile koşun, sonra bayraksız), `E2E_ADMIN_EMAIL`, `E2E_ADMIN_PASSWORD` (isteğe bağlı; e2e veritabanındaki bir admin, `invite.spec.ts` davet akışı için, yoksa o test atlanır), `E2E_APP_URL` (o testin daveti doğrudan gönderdiği `app` adresi; varsayılan `http://localhost:8000`, sohbet vekilinde admin yolu yoktur), `E2E_NEW_EMAIL`, `E2E_NEW_PASSWORD` (isteğe bağlı: onay vermemiş taze bir `user` hesabı; `onay.spec.ts` ilk giriş ekranını bununla dener, ilk koşuda tüketilir, yoksa o test atlanır), `E2E_VIDEO=1`, `E2E_CHANNEL=chromium`, `E2E_RETRIES`.
Çıktı: `.output/` (gitignore'lu). Tarayıcı `pnpm exec playwright install chromium` ile iner.

| Dosya             | Ne dener                                                                                                                                                                                                                                                                                                                |
| ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `login.spec.ts`   | oturumsuz `/` → `/tanitim`, başka sayfa → `/giris`, yanlış parola (Türkçe hata), giriş, çıkış; giriş ekranında ürün satırı, davet/yasal bağlantılar, parola göster/gizle                                                                                                                                                |
| `onay.spec.ts`    | `/kvkk` ve `/kullanim-sartlari` oturumsuz açılır (taslak bandı, iç not yok), giriş altı bağlantılar; taze hesapla ilk giriş: `/onay`, düğme kilidi, metinden geri dönüş, kabul → sohbet + kişisel veri uyarısı, `/auth/me` `terms_required: false`, çıkış + ikinci girişte `/onay` çıkmaz                               |
| `invite.spec.ts`  | yönetici API ile davet eder (her koşu kendi e-postasıyla); davetli başka bir tarayıcı bağlamında bağlantıyı açar: e-posta ve ad salt okunur, `noindex`, parola eşleşmezse hata, belirleyince `/onay`, onay → sohbet; aynı bağlantı sonra "çalışmıyor" der; yatay kaydırma yok                                           |
| `landing.spec.ts` | oturumsuz `/tanitim` içeriği ve yatay kaydırma yok; telefonda form alanları 16 px / ≥ 44 px; boş gönderimde alan hataları, dolu gönderimde başarı mesajı (yığın `WAITLIST_OPEN=true` + `WAITLIST_IP_SECRET` ile açılmışsa; kapalıysa atlanır, bir IP saatte 5 kayıt ekleyebilir); oturumlu kullanıcı için "Sohbete dön" |
| `chat.spec.ts`    | giriş → yeni soru (SB-001) → "Sorudan aldıklarım" kartı + 1/6 soru → iki cevap, gerisi atlanır → koşullu cevap, "Şu durumda değişir" → Ayrıntılı → "Gerekçe" → dayanak → vurgulu metin → 👎 geri bildirim; her adımda yatay kaydırma yok; boş sohbette örnek soru kutuya yazılır, gönderilmez                           |

İki proje koşar: `chromium` (masaüstü) ve `chromium-mobile` (telefon: yatay kaydırma, dokunma). Fixture arka ucun
durumu bellektedir; her koşu kendi konuşmasını açar, sıfırlama gerekmez.

## Gerçek ajan köprüsü (çevrimdışı model)

`E2E_BACKEND=agent` yalnız `agent.spec.ts` çalıştırır; fixture senaryolarının
assertion'ları değiştirilmez. App `CHAT_BACKEND=agent`, agent ise
`PYTHONPATH=services/agent/tests TEST_STATUTE_VERSION_ID=<sentetik-sürüm-uuid> TEST_STATUTE_QUOTE=<test-metnindeki-alıntı>` ile
`uv run uvicorn serve:app --port 8182` üzerinden açılır. Bu yardımcı gerçek grafı,
Postgres checkpoint'lerini ve HTTP KB istemcisini kullanır; yalnız model scripted'dir.
Veritabanı yalnız sentetik test verisi içermelidir. Servis anahtarları ortamdan gelir.
`APP_BASE_URL=http://localhost:8181`, app tarafında
`AGENT_BASE_URL=http://localhost:8182` kullanılır. Web `PORT=3318` ile açılır.

`E2E_BACKEND=agent BASE_URL=http://localhost:3318 E2E_EMAIL=... E2E_PASSWORD=... pnpm e2e`

Bu koşu hukuki doğruluk veya gerçek model kabulü değildir; ücretli model koşusu
ayrı maliyet korumalı orkestrasyonla yapılmalıdır.
