# Görev 34: tanıtım sayfası (landing) ve bekleme listesi (açılış B2)

Durum: spec (2026-12-15). Sahip: Claude Code. Onay: Orhan.
Bağlam: `docs/decisions.md` 2026-12-15 kaydı (davetli kapalı beta, landing + bekleme listesi); `docs/tasks/32-first-login-consent.md` (metin sürümü, `/kvkk`), `docs/tasks/33-brand-metadata.md` (OG düzeni); açılış planı madde 5 ve analiz §7 Aşama B madde 2 (repo dışı).
Skill'ler: `task-pr-hygiene`, `db-migration`, `frontend-ui`.

## Hedef

Giriş yapmamış biri `/` açınca Glarus'un ne yaptığını, kime hitap ettiğini ve nasıl farklı çalıştığını tek sayfada okur (`/tanitim`) ve bekleme listesine yazılabilir. Kayıt yoktur: beta davetledir, hesabı biz açarız; liste yalnızca kimi davet edeceğimizi bilmemiz içindir. Form varsayılan **kapalıdır**; aydınlatma metni onaylanınca `WAITLIST_OPEN=true` ile açılır. Yönetici başvuruları dashboard'da görür ve durumunu işaretler.

## Kapsam

1. **Veri:** migration `0026`: `waitlist_entry` (id, full_name, email küçük harfe normalize ve benzersiz, profession, city, consent_version, consented_at, created_at, ip_hash, status). `profession` ve `status` Postgres enum'udur (`waitlist_profession`: `mali_musavir` / `ik_uzmani` / `avukat` / `diger`; `waitlist_status`: `new` / `invited` / `declined`, varsayılan `new`). `consent_version` kabul edilen aydınlatma sürümüdür (`Settings.terms_version`). `ip_hash` IP'nin `WAITLIST_IP_SECRET` ile HMAC-SHA256'sıdır, **düz IP saklanmaz**; istemci adresi yoksa NULL. ORM, `test_orm_consistency.py` ve `docs/data-model.md` güncel; downgrade tabloyu ve iki enum'u siler.
2. **Ayarlar:** `WAITLIST_OPEN` (varsayılan `false`), `WAITLIST_IP_SECRET` (en az 16 karakter, yer tutucu reddedilir; `WAITLIST_OPEN=true` iken zorunlu, yoksa `app` açılışta reddeder), `WAITLIST_MAX_PER_IP_HOUR` (varsayılan 5). compose, `.env.example`, `docs/deploy.md`.
3. **API (`services/app/app/waitlist.py`):**
   - `GET /waitlist/status` (oturumsuz): `{open, consent_version}`.
   - `POST /waitlist` (oturumsuz, 202 `{status: "received"}`): ad (2-120), e-posta (en çok 254, tek `@`, boşluk yok, alanda nokta; küçük harfe çevrilir), meslek (enum), şehir (2-80), `consent: true` zorunlu, `consent_version`, gizli `website` (honeypot). Boşluklar kırpılır, kontrol karakterleri reddedilir. Sıra: kapalıysa 403 `waitlist_closed`; honeypot dolu ise **sessizce 202, kayıt yok**; `consent_version` güncel değilse 409 `waitlist_version_mismatch`; IP sınırı aşıldıysa 429 `waitlist_rate_limited` (`retry_after` + `Retry-After`); kayıt. Aynı e-posta tekrar gelirse (`ON CONFLICT DO NOTHING`) yeni satır açılmaz ve **yanıt aynıdır**: e-postanın listede olup olmadığı sızmaz.
   - **IP sınırı seçimi:** ayrı bir deneme tablosu yok; `ip_hash` ile **son bir saatte açılan kayıtlar** sayılır (`ix_waitlist_entry_ip_hash_created_at`). Sayım ve ekleme hash başına `pg_advisory_xact_lock` altında yapılır, eşzamanlı istekler sınırı aşamaz. Gerekçe: amaç kayıt dolgusunu (spam satırı) sınırlamak; yeni satır açmayan istekler (honeypot, tekrar e-posta, geçersiz alan) veritabanına yazmadığı için sayılmaz, zararsızdır. Telafisi: sayım gerçek kayıtlara bağlı olduğundan bir NAT arkasındaki ofis 5 kişiyle sınırlanır; sınır ayardır. İstemci adresi `FORWARDED_ALLOW_IPS` + `TRUSTED_PROXY_HOPS` zincirinden gelir (giriş sınırıyla aynı).
   - `GET /admin/waitlist` (yalnız `admin`; reviewer ve user 403): en yeni önce, `limit`/`offset`, isteğe bağlı `status` süzgeci. `PATCH /admin/waitlist/{id}` gövde `{status}` (admin; bilinmeyen kayıt 404). **`ip_hash` hiçbir yanıtta dönmez.**
   - Yeni hata kodları (`ErrorCode`): `waitlist_closed`, `waitlist_rate_limited`, `waitlist_version_mismatch`. OpenAPI ve TS tipleri `pnpm openapi` ile yeniden üretilir.
4. **Web (`services/web`):**
   - **`/tanitim`** oturumsuz açılır (`proxy.ts` kamu yolu); oturumlu kullanıcı da açabilir, üst barda "Sohbete dön" görür. `authProxy`ye opsiyonel üçüncü parametre `{signedOutHome}`: oturumsuz `/` bu yola yönlenir (web `/tanitim`); diğer korumalı yollar `/giris`'e gider. Dashboard bu parametreyi vermez, davranışı değişmez (testle sabit).
   - **İçerik** (tek sayfa, Gece, yalnız token; metinler `messages/tr.json` `landing.*`): kahraman bölüm, "Neyle farklı" (kaynak ve madde, olay tarihindeki mevzuat, ayrı hesap motoru), "Nasıl çalışır" (3 adım), "Örnek görünüm" (statik kart, "Örnek görünüm" etiketli, **gerçek sohbet çıktısı değildir** notu; içindeki kaynak 4857 sayılı İş Kanunu m.17), "Sınırlar ve veri" (hukuki görüş değildir, kişisel veri yazmayın, sunucular AB'de, yurt dışı hizmet sağlayıcıya iletim Aydınlatma Metni'nde), 5 soruluk SSS (`details`), bekleme listesi, altbilgi (Kullanım Şartları, Aydınlatma Metni, Giriş yap). Kanıtsız büyük rakam, müşteri sayısı, kişi veya ortak adı **yok** (657 m.28 notu; testle sabit).
   - **Form:** ad soyad, e-posta, meslek (seçim), şehir, zorunlu kutu ("Aydınlatma Metni'ni okudum; bekleme listesi için bilgilerimin işlenmesini kabul ediyorum.", `/kvkk` bağlantısı yeni sekmede), ekran okuyucudan ve sekme sırasından gizli honeypot. İstemci doğrulaması alan alan Türkçe hata verir (`aria-invalid` + `aria-describedby`); API hataları kodlarından çevrilir. Başarı mesajı baştan DOM'da duran `role="status"` bölgesinde belirir. Sürüm 409 verirse sayfa yenilenir.
   - **Kapalıyken** (ya da `GET /waitlist/status` yanıtsızsa) form yerine "Bekleme listesi yakında açılıyor" notu; sayfa ayakta kalır.
   - `generateMetadata`: sayfaya özel `title` ve `description`; `brandMetadata` isteğe bağlı `title` alır, OG/Twitter düzeni ve `siteName` korunur. Web BFF'ye `waitlist` ve `waitlist/status` yolları eklendi.
   - 360 px'te yatay taşma yok, dokunma hedefi ≥ 44 px, giriş alanları 16 px, etiketler `label` ile bağlı, odak görünür, iki tema.
5. **Dashboard (`services/dashboard-web`):** yalnız admin için nav'da "Bekleme listesi" ve `/bekleme-listesi`: `xl`'den tablo, altında kart; ad, e-posta, meslek, şehir, tarih, durum; durum satırda değiştirilir (`PATCH`, ardından liste yenilenir). Reviewer nav'da görmez, adresi açarsa "Bu sayfaya erişiminiz yok" ekranı görür ve API'ye hiç sorulmaz (kontrol yine API'dedir). BFF'ye `admin/waitlist` yolları eklendi.
6. **Testler** ilgili modülün dosyasında: `test_waitlist.py` (yeni modül), `test_orm_consistency.py`, `test_schema.py`, `test_settings.py`; `auth-proxy.test.ts`, web ve dashboard `proxy.test.ts`; `waitlist-form.test.tsx`, `landing-sections.test.tsx`, `tanitim/page.test.tsx`, `waitlist.test.ts`; dashboard `waitlist-results.test.tsx`, `waitlist-status-control.test.tsx`, `bekleme-listesi/page.test.tsx`, `app-shell.test.tsx`, `messages.test.ts`; e2e `landing.spec.ts`.

## Kapsam dışı

- Aydınlatma metnini ve kullanım şartlarını değiştirmek. Bekleme listesinin kişisel verisi (ad, e-posta, meslek, şehir, IP özeti) için ayrı amaç ve saklama süresi gerekir: **hukuki metne eklenmeli** (PR açıklamasında not).
- E-posta gönderimi, davet akışı (C), toplu hesap açma, giriş ekranı (B3), boş sohbet örnek soruları (B3), kayıt silme / dışa aktarma ekranı.
- Logo, ikon, OG dosyaları (B1). Model çağrısı ve model anahtarları.

## Kabul kriterleri

- `uv run pytest services/app/tests/test_waitlist.py services/app/tests/test_orm_consistency.py services/app/tests/test_schema.py services/app/tests/test_settings.py`: status, kapalı 403, başarı (normalize e-posta, `ip_hash` var, düz IP satırda yok), tekrar e-posta aynı yanıt ve tek satır, honeypot, 409, geçersiz alanlar 422, 5 kayıt sonrası 429 (`retry_after`), bir saatten eski kayıt sayılmaz, admin liste (sıra, sayfalama, süzgeç, `ip_hash` yok), PATCH, reviewer ve user 403.
- `uv run alembic upgrade head && uv run alembic downgrade 0025 && uv run alembic upgrade head` hatasız.
- `env -u DATABASE_URL pnpm openapi` sonrası `git status --porcelain -- packages/web-core/openapi.json packages/web-core/src/api` temiz.
- `pnpm --filter web lint typecheck test build`, `pnpm --filter dashboard-web lint typecheck test build`, `pnpm --filter @hukuk/web-core lint typecheck test` ve kökten `pnpm format:check` yeşil.
- Gerçek koşu (`WAITLIST_OPEN=true`): status → POST 202 → aynı e-posta 202 (tek satır) → honeypot 202 (satır yok) → sınır 429; admin liste + PATCH; `WAITLIST_OPEN=false` iken 403 `waitlist_closed`.
- `git grep -nE "binlerce|yüzlerce|müşteri" services/web/messages` boş.

## Notlar Claude Code için

- Canlıya etkisi: migration `0026`; yeni env `WAITLIST_OPEN` (varsayılan `false`, form kapalı); açmak için `WAITLIST_IP_SECRET` de verilir. **Oturumsuz `/` artık `/tanitim`'e gider** (eskiden `/giris`); oturumlu kullanıcı için `/` değişmedi.
- Mevcut e2e beklentisi değişti: `login.spec.ts` oturumsuz `/` için `/giris` bekliyordu; artık `/tanitim` bekler, `/giris` yönlendirmesi başka bir korumalı sayfayla (`/konusmalar/...`) denenir.
- `WAITLIST_OPEN` açılmadan önce Orhan'ın aydınlatma metni kararı gerekir (metinler taslak, hukuki kontrol bekliyor).
