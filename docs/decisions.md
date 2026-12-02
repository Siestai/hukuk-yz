# Kararlar ve açık öneriler

## Kararlar

### 2026-10-01 (WP grubu, ilk gün)

- **Hedef kitle önceliği** (İbrahim): 1) Mali müşavirler 2) İK uzmanları 3) Avukatlar 4) Kurumsal şirket İK personeli 5) Kariyer meslek mensupları (SGK müfettişi, iş müfettişi, SGK denetmeni). → İsim ve dil "hukuk" değil "iş + sosyal güvenlik + güven" ekseninde olmalı.
- **Uzman döngüsü** (İbrahim): Themis emin olmadığı noktayı grupta dar bir soru olarak sorar, ortaklar kabataslak cevap verir, Themis kaynak atıflı metne çevirip "X teyidiyle" notuyla paylaşır. Kabul edildi.
- **Kaynak sınırlama** (Baran): sistem tüm webde değil, ortakların belirlediği site listesinde arar. Liste ortaklardan gelecek.
- **Süreç aşaması muhakeme girdisidir** (İbrahim'in düzeltmesi): denetim aşaması (tespit öncesi / tutanak açık / kapandı / tebliğ) cevabı tamamen değiştirir. Örnek: 5510 m.102 "kendiliğinden verme" penceresi tutanak kapanana kadar açık, ceza ciddi düşüyor. Sistem aşamayı sormadan cevap vermemeli; hesaplama motorunda m.102 dalları ayrı olmalı.
- **Hitap**: Baran "abi" istemiyor, "Baran".

### 2026-10-02

- **Resmi kaynak teyidi** (İbrahim, WP grubu): Çalışma ve Toplum arşivi yalnızca ilk arama aracıdır. Bulunan her Yargıtay kararı karararama.yargitay.gov.tr'den esas/karar numarasıyla teyit edilir ve kullanıcıya gösterilen kaynak orasıdır. Teyit edilemeyen karar açıkça işaretlenir, sessizce geçilmez. Üründe karşılığı: `decision.verification` alanı (`data-model.md` §5.2); `unverified` kayıt atıf kapısından `verified` olarak geçemez.
- **Pazar araştırması** (Themis, İbrahim'in isteğiyle): Türkiye'de iş hukuku + SGK odaklı, kaynak atıflı ve deterministik hesaplama yapan ürün yok. Avukat odaklı içtihat YZ'leri (emsal.ai, hukuk.chat, Kazancı AI, Jupytr, HukukOS) ve mali müşavir radarları (Müşavir AI, MALİİK) kesişmiyor. Farklılaşma: olay tarihindeki mevzuat, deterministik hesap, SGK genelge katmanı, mali müşavir persona'sı, uzman eskalasyonu. Rapor: `docs/market-research-2026-10-02.md`.
- **Mimari ve veri modeli v0.1 onaylandı** (Orhan, PR #2, #3): 6 servis, bitemporal KB, atıf kapısında `not_found` her zaman düşer, KVKK için crypto-shredding, chunk indeksi.
- **İş yönetimi**: ortakların da kullanacağı araç olarak Notion önerildi (Orhan karar verecek). GitHub = kod, Notion = planlama/kararlar/sorular.
- **Hesap motoru ve atıf kapısı `app`'te** (Orhan, 2026-10-02): `packages/calc` ve `packages/citation` saf paket; HTTP'yi `app` sunar, `agent` çağırır, dashboard da kullanır.
- **Yargıtay teyit spike'ı** (Orhan + Claude Code, PR #5): karararama otomatik teyit çalışıyor; ~6 istek/dk sınırı; 2015+ tam, 2010-14 yarım, 2009 öncesi yok (arşivin ~%25'i). Ortaklara 3 soru: 2009 öncesi ne olacak, BAM/AYM/Danıştay hangi kaynaktan, toplu sorgu izni. `verification` enum'una `not_in_source` eklendi.
- **Resmî kaynak teyidi: Emsal yalnızca BAM, kaynak başına proxy** (Görev 06 implementasyonu, Orhan onayı PR'da): Emsal'deki Yargıtay/Danıştay girişleri dış bağlantıdır, bu mahkemeler kendi sitelerinden aranır. karararama.yargitay.gov.tr sunucudan açılmadığı için her kaynağa isteğe bağlı çıkış proxy'si (`VERIFY_PROXY_<KAYNAK>`) eklendi; varsayılan yok. Ayrıntı: `docs/tasks/06-decision-verification.md`.
- **Faz 1 geliştirme akışı** (Orhan + Themis): dilim = 1-3 saatlik Claude Code işi, tek PR. Themis görev dosyasını `docs/tasks/NN-*.md`'ye yazar, branch açar, `claude -p` ile çalıştırır, kabul kriterlerini kendisi koşar, PR açar; Orhan merge eder. Kabul kriteri koşulmadan PR yok.
- **Kullanıcı ve oturum** (Orhan, 2026-10-03, Görev 08): Faz 1'de iki rol yeter, `admin` ve `reviewer`; oturum süresi 12 saat. Giriş denemesi sınırlama (rate limit) yok: dashboard internete açılmadan önce ayrı görev olarak eklenecek, o zamana kadar açık risk. Reviewer rolü de yüksek güven bandını toplu onaylayabilir (Orhan, 2026-10-03); Görev 09'da uygulanır. Ayrıntı: `docs/tasks/08-auth.md`.

### 2026-10-03

- **Arayüz kuralları** (Orhan, Görev 10 öncesi): arayüz baştan i18n ile kurulur; varsayılan ve şimdilik tek dil Türkçe (`next-intl`, `messages/tr.json`, bileşende sabit metin yok). Hukuki içerik (karar metni, madde, özet) veri sayılır, çevrilmez. API kullanıcıya metin değil sabit hata kodu döner, metni arayüz çevirir. Arayüzde veritabanı yok: `dashboard-web` / `web` yalnızca `app` API'sini kullanır, `DATABASE_URL` almaz, tipler OpenAPI'den üretilir. Renk ve tipografi yalnızca design token'lardan. Ayrıntı: `.claude/skills/frontend-ui/SKILL.md`.
- **Proje skill'leri** (Orhan): Claude Code için tekrar eden kurallar `.claude/skills/` altında, iş türüne göre yüklenir: `task-pr-hygiene`, `db-migration`, `frontend-ui`. `AGENTS.md` her işte geçerli kuralları tutar.
- **Dashboard (Görev 10)** (Orhan): `dash-hukuk.siestai.com` (ilk taslakta `hukuk-dashboard.siestai.com`) altında internete açılır; bu yüzden giriş denemesi sınırı yayından önce eklenir (Görev 08'deki açık risk kapanır). Yalnız `dashboard-web` dışarı açılır, `app` iç ağda. Bileşenler shadcn/ui. Detay ekranında orijinal PDF de gösterilir (yalnız giriş yapmış reviewer'lara; dergi telifi). İş üçe bölünür: 10a API hazırlığı (hata kodları, giriş sınırı, PDF endpoint'i), 10b iskelet + giriş + kuyruk, 10c detay + onay/ret + toplu onay.
- **Dashboard tasarım yönü v0** (Orhan): HTML taslaktan yön A (kurumsal, lacivert + altın, IBM Plex) seçildi; detayda serif başlık. Çalışma adı **Libria** (test adı, sonra değişebilir; ad ve logo tek yerden). Giriş ekranında her yüklemede 100 ünlü sözden rastgele biri. Ayrıntı: `docs/design/dashboard-v0.md`.
- **Dashboard oturum katmanı** (Görev 10b-2): tarayıcı yalnız dashboard-web ile konuşur; `/api/auth/*` ve `/api/review/*` route handler ile `APP_API_URL`'e iletilir (başka önek 404), `X-Forwarded-For` istemci adresi gelen başlığın sağdan `TRUSTED_PROXY_HOPS`. girdisinden alınır (varsayılan 1 = uç proxy'nin eklediği son girdi; soldaki girdiler istemciden gelir, güvenilmez; geçerli IP değilse başlık gönderilmez). CSP script'leri istek başına nonce + `strict-dynamic` ile sınırlar (`unsafe-inline` yok; stil için `unsafe-inline` var). Çerezi `app` koyar; `proxy.ts` yalnız çerez varlığına bakar, API 401 verirse düzen `/oturum-sonu` ile çerezi silip girişe döner.
- **Yerel yığın, imaj ve e2e** (Görev 10d, Orhan'ın Mac'inde çalıştırma isteği): tüm yığın `make dev` ile (compose: postgres, migrate, app, worker, dashboard-web); özel arşiv olmadan denemek için `infra/demo` altında sentetik, tamamen kurgusal 12 kayıtlık fixture (`make demo-data`). `dashboard-web` imajı node:24-slim, standalone çıktı, root olmayan kullanıcı, `/healthz` ile; `pnpm start` standalone için `scripts/start.mjs`. Playwright e2e (`pnpm e2e`) canlı yığına karşı elle koşulur, CI'da yok (CI'da yığın yok; CI yalnız imajı derler ve `/healthz`'i kontrol eder). Ayrıntı: `docs/local-dev.md`, `docs/deploy.md`.

### 2026-10-04 (ortaklar toplantısı)

- **Hedef kitleye bilirkişiler eklendi** (Orhan, Baran, İbrahim). 1 Ekim'deki sıralamaya ek; öncelik sırası ayrıca konuşulacak.
- **Yeni özellik isteği: durumlara göre değişen formüller.** Bazı durumlarda belirli formüller kullanılıyor, formüller belli aralıklarla değişiyor ve belli siteler değişiklikleri duyuruyor. Kapsam (hangi durumlar, kaynak siteler, değişikliğin takibi) Themis tarafından İbrahim'le netleştirilecek. Muhtemel karşılığı: hesap motorunda tarihe göre sürümlü parametreler.

### 2026-10-05

- **Tüm UI projeleri responsive olacak, mobil dahil** (Orhan: "bütün UI projelerimiz responsive olmalı, mobil de düşünülmeli"). Mobil öncelikli yazılır; 360 px telefonda yatay kaydırma yok, dokunma hedefi en az 44 px, input yazısı en az 16 px. Kurallar `frontend-ui` skill'inin "Responsive" bölümünde, ekran kuralları `docs/design/dashboard-v0.md` "Mobil" bölümünde; dashboard için uygulama görev 10e (`docs/tasks/10e-responsive-dashboard.md`). 10b'de mobil kapsam dışıydı; bu karar onu geçersiz kılar.
- **Dashboard alan adı ve CDN** (Orhan, 2026-10-05): adres `dash-hukuk.siestai.com`, Cloudflare proxy arkasında (SSL Full strict). Ayrı API alan adı (`api-dash-hukuk`) açılmaz: `app` iç ağda kalır, tarayıcı yalnız dashboard-web ile konuşur; dışarıdan bir istemci (ör. mobil uygulama) gerekirse o zaman açılır. Önde Cloudflare + Traefik olduğu için `TRUSTED_PROXY_HOPS=2` ve Traefik'e Cloudflare aralıkları güvenilir proxy olarak verilir (deploy.md).
- **İlk yayın demo veriyle** (Orhan, 2026-10-05): dashboard önce 12 sentetik kararla yayına alınır (deploy hattını ve sunucu kurulumunu denemek için); gerçek 6.300 karar sonra yüklenir. Geçişte veritabanı sıfırlanır, demo onay/retleri atılır (deploy.md).
- **Yayın sunucusu: Siestai Dokploy makinesi** (Orhan, 2026-10-05): hukuk-yz, Dokploy'un kendi makinesinde (console.siestai.com) Siestai uygulamalarının yanında, ayrı `hukuk-yz` projesi ve kendi Postgres'iyle çalışır; yalnız CPU/RAM/disk ortaktır. Gerekçe: verimlilik; `personal-orhanors` küçük (4 GB) ve Themis'i çalıştırıyor, orada derleme ikisini de sıkıştırır. Önceki karar ("çalışma altyapısı Siestai'den ayrı", AGENTS.md) bununla değişti. Gerçek veriye geçişte (telifli PDF'ler, ileride kişisel veri) ayrı sunucu ihtiyacı yeniden değerlendirilir.
- **İnceleme kuyruğunda bilgi ipuçları ve karşılama kutusu** (Orhan, 2026-10-05, Görev 10f): dashboard kendini tanıtır; kuyruktaki her öğede küçük bir "i" ipucu, sebep rozetleri için açıklama, ilk açılışta kapatılabilir karşılama kutusu. Ortak `InfoTip` bileşeni `packages/ui`'da (yeni bağımlılık: `@radix-ui/react-popover`); tercih tarayıcıda (`localStorage`), sunucuda kullanıcı verisi yok. Metinler `messages/tr.json` → `review.queue.help.*` (25 sebep metni `confidence.py` ile tutarlı). Ayrıntı: `docs/tasks/10f-queue-help.md`, `docs/design/dashboard-v0.md` "Bilgi ipuçları".
- **Kuyrukta tüm kararlar durumlarıyla görünür** (Orhan, 2026-10-05, Görev 10g: "Reddedilen kararları göremiyorum. Onlar da görünüyor olmalı." ve "Onaylanan ve bekleyen de dahil."): inceleme sayfasında Bekleyen / Onaylanan / Reddedilen / Tümü sekmeleri (`?durum=`); onaylanan ve reddedilenlerde inceleyen, tarih ve ret notu görünür. `GET /review/decisions` `status` parametresi alır; `summary`'deki onaylanan / reddedilen sayıları artık liste toplamlarıyla aynı tanımı (kaynak durumu) kullanır. Toplu onay yalnız Bekleyen sekmesindedir. Reddi geri alma ve onaylananı geri çekme kapsam dışı (ayrı karar). Ayrıntı: `docs/tasks/10g-all-statuses.md`.
- **Kuyruk tablosu `xl`'den (1280 px) başlar; altında kart** (Themis ölçümü, 2026-10-05; Orhan'ın "yatay kaydırma olmasın, bilgi gizlenmesin" yönergesi): yan menüyle birlikte tablonun içerik alanı 1024 px'te 704, 1280 px'te 960 px; sekmelerdeki sütunlar sığmıyordu. Mahkeme, Karar sütununun alt satırına; İnceleme ve Ret notu, Durum sütununa (rozet, tarih · inceleyen, tek satır ret notu; tamamı `title`'da) taşındı; tabloda en fazla bir sebep + "+N". Detay sayfasındaki sarı "artık kuyrukta değil" notu durum şeridiyle birleşti. `frontend-ui` skill'indeki "tablo `lg`'den" kuralı `xl` oldu; tablet (`md`) 2 sütunlu kartlar aynen.

### 2026-10-08

- **Mevzuat sürümleme 11a: çizelge kuralları** (Themis, Görev 11a; Orhan onayına tabi): (1) Boundary'si açıklanamayan geçişte (not yok, `yururluk` kayıtta yok ya da pencere dışı) uydurma tarih kullanılmaz: eski sürüm `d1 + 1 gün`e kadar, yeni sürüm `d2`den başlar, arası `gap`. (2) `(Mülga: ...)` kalıntı maddesi `as_of` sorgusunda `not_in_force` döner (`reason: repealed`, kalıntı metin `version` içinde). (3) AYM iptal notları `law = "AYM"` ve karar tarihiyle aranır (`amending_acts.toml`'a aynı anahtarla yazılır); `Aynen kabul` notları metin değişikliği sayılmaz, `Değiştirilerek kabul` ve `Yeniden düzenleme` değişiklik sayılır. (4) Aynı numaralı ikinci madde (5510 Geçici 79, 7194 ve 7196 ile eklenen iki ayrı madde) `Geçici 79 (2)` adıyla ayrı madde olarak tutulur, `low` bandında. (5) 5510 sonundaki "kanuna işlenemeyen geçici maddeler" bölümü madde sayılmaz (değiştiren kanunların kendi geçici maddeleri). (6) Dipnotlardaki tarihli değişiklik bilgisi (örn. KHK değişiklikleri, satır içi notu olmayanlar) 11a'da çizelgeye girmez, dipnot hiçbir sürümü tarihlemez; ancak pencere içinde kabul tarihi olup satır içi notlarda geçmeyen dipnot kanunları boşluğu genişletir (`multi_amendment_in_window`). (7) Kısmi yürürlük: madde yalnız bir fıkra/bent/cümle için başka tarihte yürürlüğe giriyorsa (`amending_acts.toml`'da `partial = true`) iki tarih arası `gap` olur (`partial_entry_into_force`); tarihi belirsiz istisna ("ödeme dönemi başında", `yururluk` yok) kanun tarihine düşürülmez, o madde için `yururluk_unknown` sayılır. (8) `as_of` sonucu her zaman `latest_snapshot_date`, `stale` ve `found`ta sürümün `confidence` bandını taşır; son snapshot'tan sonraki tarihte durum `found` kalır, `stale: true` olur (ürün "metin <tarih> itibarıyla" der; 11b aynısını yapar). Birden fazla notlu `Ek`/`Geçici` madde ilk tam-madde `Ek` notuyla eklenmiş sayılır: önceki tarih `not_in_force`, ekleme ile en eski bilinen sürüm arası `gap`.
- **Mevzuat sürümleme 11b: yükleme ve tarihli sorgu** (Themis kararları, uygulayan Claude Code; Orhan onayına tabi): (1) İnceleme birimi madde: her madde çizelgesi bir `extraction` (parser `statutes`), kanun bir `source`; karar kuyruğu (`kb.queue`, `summary`, toplu onay, ayrıntı) yalnız `decisions` ve `decision` kategorisini görür, mevzuat extraction'ları orada çıkmaz (testli). `source` kanun için `analyzed` kalır, ilk madde yayımlanınca `approved` olur; madde başına onay durumu `review` satırı + canlı sürüm satırlarıdır (`extraction_id`), yeni tablo ya da enum yok. (2) `kb.publish_statute_article` kanunu (yoksa), maddeyi ve çizelgedeki her sürüm için bir `statute_article_version` yazar; `gap` satır üretmez; aynı extraction'ı yeniden yayımlamak işlemsizdir; aynı maddenin daha yeni extraction'ı eskisinin satırlarını `superseded_at` ile kapatır (silinmez), daha eskisi `StaleExtraction` ile reddedilir; sürümsüz çizelge ve `review.edits` yayımlanmaz. (3) Migration 0008: `statute_article_version`a `evidence` (snapshot tarihleri, dayanak not ve temel), `confidence` (11a bandı), `warnings`, `footnotes`; `gap` için tablo açılmadı, `fields`'ta kalır ve `kb.article_as_of` onu canlı sürümlerin `extraction_id`'sinden okur. (4) `article_as_of`, `hukuk_ingest.statutes.timeline.as_of` ile aynı durumları ve alanları döner (`found|gap|not_in_force|unknown_article`, `latest_snapshot_date`, `stale`, `found`ta `confidence`); fark yalnızca iki yerde: yayımlanmamış madde `unknown_article` + `reason: not_published` döner (yalnız yayımlanmış veri sayılır, atıf kapısı için) ve `amending_ref` "6552 (10/9/2014)" biçiminde etikettir (değiştiren kanun numarası + kabul tarihi; madde numarası çizelgede olmadığından yok, notların kendisi `evidence.amendments`'ta). API: `GET /statutes/{number}/articles/{article_no}?as_of=` (giriş yapmış herkes; `Ge%C3%A7ici%204`, `gecici-4`, `ek-2` kabul edilir; hata kodları `statute_not_found`, `invalid_date`). 11a'dan tek değişiklik: `statutes.jsonl` kayıtlarına `parser_version` alanı eklendi (yükleyicinin idempotency anahtarı; `hukuk_ingest.statutes.run.PARSER_VERSION`).
- **Mevzuat sürümleme 11c-1: madde inceleme API'si** (Themis kararları, uygulayan Claude Code; Orhan onayına tabi): (1) `/review/statutes` kararlardakiyle aynı sözleşmeyi izler (rol, sayfalama, toplu onay: `expected_count`, `limit` ≤ 100, `next_cursor`, `bulk_count_changed`); ortak parçalar `app/review_common.py`'dedir. Toplu onay imleci madde extraction id'sidir (kararlarda sha256), sıra id sırasıdır. (2) Durum: `pending` (en yeni extraction, yayında değil, reddedilmemiş), `approved` (canlı sürüm satırları ona bağlı), `rejected`; detayda ayrıca `superseded` (aynı maddenin daha yeni extraction'ı var ya da satırları değiştirildi; işlem yapılamaz, 409 `review_conflict`). Reddedilen extraction, daha yenisi gelmedikçe yayımlanamaz ve toplu onaya girmez; ret kaynağın durumunu değiştirmez (kanun tek kaynak). Düzelterek onay yok. (3) `kb.approve_statute_article` artık kilit altında bekleyen mi diye bakar (`kb.lock_pending_statute`; aynı extraction'ı iki kez onaylamak API'de 409, CLI'nin `idempotent` varsayılanı işlemsiz kalır). (4) Arama (`q`) madde numarası ve kenar başlığında, İ/I/ı/i tek harf sayılarak ve diğer Türkçe büyük harfler küçültülerek yapılır (veritabanının `lower`ı yalnız ASCII'yi bilebilir). (5) `statutes.jsonl` extraction'ına `snapshots` (`path`, `date`) alanı eklendi: ekran snapshot listesini ondan gösterir (kanıt alanları her snapshot'ı kapsamıyor). (6) Demo: `infra/demo/statutes.jsonl` (4857'den 7 madde, gerçek kamu metni) `make demo-data` ile onaysız yüklenir.

### 2026-10-11

- **Dosyalar app'te yönetilir** (Orhan, Görev 12: "bütün dosyalar da app üzerinden yönetilsin. Yeni dosyalar da oraya eklensin ve app ten taransın"): kaynak dosyaların tek doğru yeri app olur. Yetkili kullanıcı dashboard'dan yükler, `worker` tarar (tür tespiti, metin, OCR). Mevcut Drive arşivi bir kez içeri alınır; sonra Drive yalnız arşivdir, iki yönlü senkron yok (Drive için planlanan Mac'te `rclone` akışı kalkar). Saklama şimdilik sunucu diski (Docker volume), sonra ayrı bucket ("şimdilik sunucu sonra ayrı bucket alacaz"); kod `FileStore` arayüzü arkasında. Ayrıntı: `docs/tasks/12-file-management.md`.
- **Dosya saklama 12a: uygulama kararları** (Themis, uygulayan Claude Code; Orhan onayına tabi): (1) Migration 0010: `ingest_file.scan_status` NOT NULL, sunucu varsayılanı `'done'` (Görev 05 yükleyicilerinin satırları taranmış sayılır, yükleyiciler sütunu yazmaz); yüklemeler `queued`'ı açıkça yazar. (2) `sha256` yalnızca `storage_key` dolu satırlarda benzersizdir (kısmi unique index): yükleyiciler dergi yeniden basımlarında aynı içeriği iki satır tutabilir, dosya deposu içeriği bir kez tutar; yarış durumunda ikinci yükleme `IntegrityError` ile 409 `duplicate_file` alır. `supersedes_id` de benzersizdir: sürüm zinciri dallanmaz, zaten yeni sürümü olan ya da arşivlenmiş dosyaya yeni sürüm 409 `file_version_conflict`. (3) Çıkarılan metin `text/<sha256>.txt` anahtarında, ham metindir (`pipeline` önbelleğinin `.raw.txt`'i); `scan_result.text_sha256` metnin özetidir, `/text` uç noktası sunmadan önce onu doğrular. (4) Yükleme istemcinin adını yalnız üstveri olarak saklar (son yol parçası, en çok 255 karakter, kontrol karakteri yok); uzantı izinli listede olmalı ve içerik tespiti uzantıyla çelişmemeli. (5) Worker `running`'de `scan_result.started_at` damgası tutar; damgası olmayan ya da 15 dakikadan eski `running` satır yeniden `queued` olur; yeniden kuyruğa alınmış dosyanın geç gelen tarama sonucu atılır. `FILE_STORE_ROOT` yoksa worker taramaz, yalnız heartbeat basar. (6) Docker imajına `/filestore` (app kullanıcısı sahibi) eklendi ki yeni named volume yazılabilir olsun. (7) Tesseract (tur + osd) imajı 221,7 MB'tan 315,0 MB'a (314.990.513 bayt, CI ölçümü) çıkardı; `--no-install-recommends` zaten kullanılıyor, `tesseract-ocr` eng/osd verisini ve leptonica kütüphanelerini zorunlu bağımlılık olarak çekiyor, güvenle atılacak bir şey yok. İmaj bütçesi 300 MB'tan 350 MB'a (350000000) çıkarıldı.
- **Dosyalar ekranı 12b: uygulama kararları** (Themis, uygulayan Claude Code; Orhan onayına tabi): (1) **Çerezli çok parçalı yükleme CSRF kuralı** (12a'da yakalanmayan hata, 12a testleri yalnız Bearer kullanıyordu): `app.auth` çerezle gelen her durum değiştiren isteğe `Content-Type: application/json` şart koşuyordu; tarayıcı yüklemesi `multipart/form-data` olduğu için `POST /files` ve `/files/{id}/versions` çerezle 415 `unsupported_media_type` alıyordu. Çözüm: çerezli istek `multipart/form-data` ise `X-Requested-With` başlığı da taşımalı (bir sayfa betikle ekleyebilir, çapraz site HTML formu ekleyemez; çapraz site betik isteği de hiç verilmeyen CORS ön kontrolünü ister). Muafiyet yalnız yükleme yollarında (`POST /files`, `POST /files/{id}/versions`) geçerlidir, başka yol ya da yöntemde 415 sürer. Bearer muaf kalır. Dashboard BFF'i bu başlığı iletir. (2) BFF proxy'si `files` yolunu da geçirir; yalnız dosya yüklemesinde (`POST files`, `POST files/{id}/versions`) gövde sınırı 64 MB (API'nin 50 MB sınırı + çok parçalı zarf; asıl sınırı API uygular) ve cevap bekleme süresi 5 dk, diğer her yolda 1 MB / 30 sn. Dosya içeriği (`/api/files/{id}/content`) karar PDF'i gibi yalnız aynı kökenin çerçevesinde açılır. (3) Yükleme ilerlemesi için `fetch` yetmez; `XMLHttpRequest` kullanılır (`lib/upload-file.ts`), yanıt tipi OpenAPI şemasından gelir. (4) Roller yalnız `admin` ve `reviewer` olduğundan yükleme kutusu her oturum açana görünür; bir salt-okuma rolü eklenirse gizleme o zaman eklenir. (5) `origin_url` API'de doğrulanmadığından arayüz yalnız `http(s)` adresini bağlantı yapar. (6) Liste imleçle sayfalanır: toplam sayı yoktur, "Sonraki" ve "İlk sayfa" bağlantıları vardır. (7) `ic_emri` etiketi "İç emir" (anlamı Orhan'a sorulacak).
- **Arşiv aktarımı 12c: uygulama kararları** (Themis, uygulayan Claude Code; Orhan onayına tabi): (1) **`Eskiler/` ad kuralı:** `Eskiler/` altındaki dosya, üst klasördeki güncel dosyalardan **uzantısız adı aynı olan tek** dosyanın önceki sürümü olur; ad karşılaştırması aksan, büyük-küçük harf ve noktalama farkını yok sayar (`Kanun.pdf` = `KANUN.udf`). Sürüm zinciri dallanmadığı için (bir dosyanın en çok bir yeni sürümü) aynı ada sahip ikinci eski dosya, birden çok güncel aday, içeriği güncel bir dosyayla aynı çıkan eski dosya ve döngü yaratacak bağ bağlanmaz, raporda sebebiyle listelenir. Bağlama tüm dosyalar içeri alındıktan sonra yapılır, sıra fark etmez ve tekrar çalıştırmada aynı sonucu verir. **Tam Drive kopyasında bu kural 43 `Eskiler/` dosyasından hiçbirini bağlamadı:** gerçek adlar güncel dosyalarla örtüşmüyor (`5510 tarih 17.07.2024.pdf` ↔ güncel kanun adı gibi). Gevşek bir kural (ör. ortak sayı/belge numarası) yanlış sürümü bağlama riski taşır (md. 4, 25), bu yüzden 43 dosya tek başına kaldı ve liste İbrahim'e gösterilmek üzere raporda; elle bağlama ya da kural önerisi ortaklarla. (2) **`FILE_MAX_BYTES` aktarımda uygulanmaz:** aktarımı yönetici sunucuda çalıştırır; sınır tarayıcıdan gelen yüklemeyi korur. (3) Aktarım işi `ingest_job.kind=bulk` (karar yükleyicisiyle aynı; `upload` yüklemeler içindir). İş yalnız yeni kayıt eklenen koşuda açılır; hiçbir şey eklemeyen koşu iş bırakmaz. Özeti `stats`'a yazılır, worker ilk dosyayı taradığında `stats`'ı tarama sayılarıyla yeniden hesaplar (özet raporda ve ekranda kalır). (4) Yeni kaydın `path`'i göreli yoldur (karar yükleyicisininki gibi) ve `scan_result.import_path` ile aynıdır; worker ve yeniden tarama `scan_result`'ı yeniden yazdığından `import_path` her seferinde taşınır (`app.files.scan_result`). (5) Aynı SHA-256'lı birden çok kaydın yalnız biri (en eskisi) `storage_key` alır (`storage_key` kısmi unique index'i); `storage_key`'i boş kalan satırların PDF'i içerik adresli depodan (`sha256/…` blob'u, SHA-256 doğrulamasıyla) açılır; blob yoksa `ARCHIVE_ROOT` yoluna düşülür. (6) Karar PDF'i `storage_key` doluysa **yalnız** dosya deposundan sunulur (eksikse ya da SHA-256 tutmuyorsa 404, `ARCHIVE_ROOT`'a düşmez; ekrandaki `pdf` durumu da yalnız depoya bakar): bozuk depo sessizce eski dosyayla örtülmez. (7) Köke konan `MANIFEST.txt` gibi Drive'da olmayan dosyalar da dizin ağacında olduğu için `diger` olarak alınır; aktarılacak klasör temiz olmalı.

### 2026-10-12

- **Belge türü düzeltmesi 12d** (Orhan: her arşiv satırı Drive klasörüne göre türlensin; uygulayan Claude Code, Orhan onayına tabi): (1) **Yeni tür `gorus`** (Migration 0011): SGK / bakanlık görüşleri `Mevzuat/Görüş` klasöründedir ve ayrı bir kaynak türüdür (md. 28), `diger` değil. `Diğer mevzuat` açıkça `diger`. Postgres enum etiketi silemediğinden downgrade `gorus` satırlarını `diger` yapıp tipi eskisiyle değiştirir. (2) **Düzeltme CLI'dir, migration değil:** `python -m app.files.backfill_doc_type [--dry-run]`; migration'lar yalnız şema kalır, veri düzeltmesi dağıtımda gözle çalıştırılır, kuru çalıştırması vardır ve tekrarlanabilir. (3) İçe aktarma eşleşen satırın yalnız NULL `doc_type`'ını doldurur; kullanıcının yüklemede seçtiği tür asla ezilmez. (4) Yolu boş olan satır NULL kalır (uydurma tür verilmez), yolu olup klasörü eşleşmeyen `diger` olur. (5) **Canlıdaki Görüş satırları** (PR #60 review): 0011 öncesi kodla içe aktarılanlar `diger` aldı; düzeltme CLI'si ikinci bir geçişle yalnız sistem içe aktarması satırlarını (`uploaded_by` NULL ve `scan_result.import_path` dolu) `diger`→`gorus` yapar, kullanıcının seçtiği türe ve başka türlere dokunmaz; JSON özetinde `retyped`.
- **Yüklemede otomatik tespit + insan onayı** (Orhan: "sistem her şeyi benden bekliyor, bazı şeyler auto detect olmalı ve insan check edip onaylamalı"): kullanıcı yalnız dosyayı bırakır; tür, tarih, resmî sayı, başlık ve önceki sürüm / benzer dosya sistemce önerilir, kanıtıyla gösterilir, insan düzeltip onaylar. (1) Tespit önce kurallarla, kural bulamazsa LLM ("regex olmazsa llm"); LLM önerisi metinde geçen alıntıyla doğrulanmazsa atılır. (2) Onayı yükleyen de verebilir. (3) Onaylanmamış dosya silinebilir; onaylı dosya silinecekse önce onayı kaldırılır. Silme izi ayrı tabloda kalır. Onaylanmamış dosya kaynak olarak kullanılmaz. Ayrıntı: `docs/tasks/13-upload-detect-approve.md`.
- **Tespit, eşleşme, onay ve silme 13a: uygulama kararları** (Themis, uygulayan Claude Code; Orhan onayına tabi): (1) **Şema (Migration 0012):** `review_status` NOT NULL; mevcut satırlar migration'da `approved` yapılır, sonra sunucu varsayılanı **kaldırılır** (durum adı verilmeyen ekleme hata verir, onaylı geçmez); içe aktarma yükleyicileri `approved`'ı, yükleme `pending`'i açıkça yazar. `file_deletion.file_id` FK'sızdır. (2) **Kurallar** `packages/ingest/hukuk_ingest/classify/` altında saf fonksiyonlardır; sıra: kanun (mevzuat.gov.tr başlığı), karar (arşiv ayrıştırıcısı), genelge, yönetmelik / tebliğ, genel yazı (Sayı + Konu); xlsx/xlsm dosya türünden `hesap_tablosu`. Her kural önerisi, metinde geçen bir alıntıyla ve sayfa numarasıyla kanıtlanır; kanıtlanamayan alan yazılmaz. `doc_date` için kanunda Resmî Gazete tarihi (yoksa kabul tarihi), yönetmelik / tebliğde Resmî Gazete tarihi, genelge ve genel yazıda "Sayı" satırındaki tarih, kararda karar tarihi. `official_ref`: kanun numarası, `YYYY/N` genelge, `RG <sayı>` yönetmelik / tebliğ, `<esas> E., <karar> K.` karar. **Görüş (`gorus`) için kural yok:** İl müdürlüğüne yazılmış görüş yazıları ile genel yazılar yapı olarak ayırt edilemiyor (ikisi de Sayı + Konu); Görüş klasörünün çoğu "genel yazı" önerilir, insan düzeltir. (3) **LLM** yalnız `doc_type`, `doc_date`, `official_ref` ya da `title`'dan biri boş kaldığında sorulur (yalnız `issuer` eksikse sorulmaz), boş kalan her alan için. Sağlayıcı `Detector` arayüzünün arkasında; `FILE_DETECT_LLM_PROVIDER` (`anthropic` | `none`, varsayılan `none`), `FILE_DETECT_LLM_MODEL` (varsayılan `claude-haiku-4-5-20251001`), `FILE_DETECT_LLM_API_KEY`, bölge için `FILE_DETECT_LLM_BASE_URL`, `FILE_DETECT_LLM_TIMEOUT_SECONDS`. Anahtar yoksa adım sessizce atlanır. İstemci Anthropic Messages API'sine `httpx` ile doğrudan konuşur (zorunlu araç çağrısı = yapılandırılmış JSON); yeni bağımlılık değil, `hukuk-verify` zaten `httpx` getiriyordu, `app`'in bağımlılıklarına açıkça yazıldı. Gönderilen: ilk 2 sayfa ya da 6.000 karakter (kısa olan) + dosya adı. Doğrulama: alıntı metinde (büyük-küçük harf ve boşluk yok sayılarak) geçmiyorsa alan atılır; tarih alıntının gösterdiği tarihle tutmalı; `title` dahil serbest metin alanlarında değerin kendisi alıntıda geçmeli (alıntı 600 karakteri aşamazsa); tarih, alıntıdaki herhangi bir tarihle tutarsa kabul; `doc_type` kanıtsız ya da uydurma alıntıyla gelirse tutulur ama `evidence: null` (arayüz uyarır). Log: model, token, süre, dönen alan adları; metin yok. Hata: `scan_result.warnings`'e `detector_failed`, tarama `done`. (4) **Tespit worker'da, metin çıkarıldıktan sonra aynı iş içinde** koşar; yeniden tarama (`/rescan`) de koşturur. Kullanıcının formda yazdığı alan `suggestions`'ta `source: user` olur ve tespit sonrası korunur; tespit farklı bir değer bulduysa onu `detected` anahtarıyla yanında taşır (Orhan'ın rastgele yazdığı "kanun" ile metnin söylediği "karar" yan yana görünür). Eşleşmede tür olarak hem kullanıcının hem tespitin türü aranır: yanlış yazılmış tür, kopyası olduğu dosyayı gizlemez. (5) **Eşleşme:** aday = aynı tür + aynı normalize resmî sayı, ya da aynı normalize başlık / dosya adı (12c'deki `Eskiler/` normalizasyonu, `import_dir.name_key`); arşivlenmişler hariç. Adaylar SQL'de aynı normalize anahtarlarla süzülür (tüm satırlar Python'a yüklenmez), zincir id aramalarıyla yürünür; metin benzerliği yalnız adaylarda hesaplanır. Önceki sürüm: en güçlü sebep, sonra en yeni yükleme; zincirin en yenisi (arşivsiz) önerilir; kullanıcı sürümü seçmişse (`/versions`) önerilmez. Benzer: en çok 20 aday üzerinde metin benzerliği, eşik **0,5** (5 kelimelik dizilerin kapsama oranı; `classify/similar.py`). Gerekçe: 198 arşiv kararında 19.503 farklı karar çiftinin %99,9'u 0,35'in altında (en yüksek 0,85: iki kez basılmış bir karar); kelimelerinin %5'i bozulmuş ve başlık satırları atılmış ikinci bir döküm 0,65'in üstünde (ortanca 0,78), %15 bozulunca ortanca 0,48. Eşleşme bağ kurmaz. (6) **Onay:** gövdede `doc_type` zorunlu, öbür alanlar olduğu gibi yazılır (boş = temizle); `supersedes_id` gövdede yoksa yükleme sırasındaki bağ kalır, `null` ayrı belge yapar, değer bağ kurar. Bağ kuralları 12a'daki gibi (dallanma, arşivlenmiş) + kendine ya da döngüye bağlanamaz (409 `file_version_conflict`). `pending` değilse 409 `file_not_pending`. Onayı kaldırma yalnız `admin`; yeni sürümü varsa 409 `file_has_newer_version`; `pending` ise 409 `file_not_approved`. (7) **Silme:** yükleyen kendi dosyasını, `admin` her dosyayı siler (başkasınınki 403); onaylı 409 `file_approved`; yeni sürümü varsa 409 `file_has_newer_version`; `extraction` varsa 409 `file_processed`. **Taranmakta olan (`queued` / `running`) dosya silinmez** (409 `scan_in_progress`: worker sonucu yazarken satır kaybolmasın, metin dosyası yetim kalmasın); tarama bitince silinir. Satır `file_deletion`'a yazılır (`snapshot` = tüm satır), iş başka dosyası yoksa silinir; blob ve metin, **aynı sha256'yı kullanan başka satır yoksa** (arşiv yükleyicisinin anahtarsız satırı da sayılır) commit'ten sonra silinir; aynı baytların yükleme ile silmenin yarışmaması için ikisi de içerik (sha256) başına bir advisory kilit alır, silme kilit altında kullanımı yeniden denetler; silme başarısızsa log + yetim blob. (8) Sürüm yükleme (`/versions`) de `pending` başlar. (9) Ölçüm: PR açıklamasında (Mevzuat 280 dosya + 200 rastgele karar, tohum 13).
- **Yükleme ve onay ekranı 13b: uygulama kararları** (Themis, uygulayan Claude Code; Orhan onayına tabi): (1) Yükleme formu kalktı: dosya bırakılır ya da seçilir, **tek "Yükle" düğmesi** gönderir (bırakır bırakmaz göndermek, "Bilgileri kendim gireceğim" altına yazılan alanları göndermeyi imkânsız kılardı); tür artık zorunlu değil, o bölümde yazılan değer `user` kaynaklı öneri olur. Gönderilen her dosya yükleme listesinde "Taranıyor" → "Onay bekliyor" ilerler (dosya 5 sn'de bir, en çok 2 dk sorulur; 12b'nin tarama yenilemesiyle aynı sınır). (2) **Onay paneli** `pending` dosyanın detayında en üsttedir; tarama sürerken yalnız "taranıyor" notu gösterilir (öneriler gelmeden boş form göstermemek için). Alanlar öneriyle dolu ve düzenlenir; **kullanıcı değeri önerinden farklı yaparsa kaynak etiketi "Siz girdiniz" olur ve alıntı kalkar** (alıntı artık o değeri desteklemez). Kanıtsız LLM önerisi uyarıyla, kullanıcının yazdığına karşı tespitin okuduğu değer ("Dosyadan okunan: ...") yan yana gösterilir. (3) **Sürüm kararı:** önceki sürüm adayı varsa iki seçenek vardır ve **varsayılan "Ayrı belge olarak kaydet"** (`supersedes_id: null`); yanlış bağ kurmak, bağı kaldıracak bir uç nokta olmadığı için zor geri alınır. "Bağla" seçilirse aday `supersedes_id` olur; aday yoksa alan gönderilmez, yüklemedeki bağ kalır. Eşleşen dosyaların adları sunucu tarafında `GET /files/{id}` ile alınır (`matches` yalnız id taşır); bağlantılar yeni sekmede açılır. (4) **Silme:** "Sil" yalnız yükleyen ve admin için görünür (API zaten 403 verir), onay sorusu sorar; "Onayı kaldır" admin'in dosya yönetimi satırındadır. Her 409/403 kodu Türkçe mesaja çevrilir (`file_not_pending` ayrıca sayfayı yeniler). (5) **Sayılar:** API'de toplam yok; "Onay bekliyor" sekmesi ve ana menüdeki sayı `GET /files?review_status=pending&limit=100` yanıtındaki kayıt sayısıdır, 100'ü aşarsa "100+" yazılır (yeni uç nokta eklenmedi; sayı her sayfada layout'ta bir istek daha demektir). (6) Liste "Tümü" ve "Onay bekliyor" sekmelerine sahiptir (URL: `?onay=bekliyor`, filtreler korunur); her satır / kartta onay rozeti vardır. (7) e2e'nin admin kısmı (onaylı dosyayı silmek için önce "Onayı kaldır") `E2E_ADMIN_EMAIL` / `E2E_ADMIN_PASSWORD` ister, yoksa atlanır.

### 2026-10-26

- **Karar gövdesi işaretleri 04b** (Themis, uygulayan Claude Code; Orhan onayına tabi): gövde başlangıcını bulan yeni açılış kalıpları iki kademeye ayrıldı: güçlü olanlar `_BODY_RE`'ye, zayıf olanlar (taraf başlığı, "Bölge Adliye Mahkemesi kararı ... temyiz edilmekle", "İlk derece mahkemesince verilen karara karşı") yalnız başka işaret yoksa devreye giren `_FORMULA_RE`'ye girdi; böylece zaten bulunmuş gövdelerin başlangıcı kaymaz. Numaralı "1-Dosyadaki yazılara" maddesi, öncesinde temyiz formülü olan açılış paragrafını kesmesin diye ayrı bir kademede. İşareti olmayan 3 karar (özetin gövdeyi aynen tekrarladığı ya da gövdenin işaretsiz başladığı) `summary_only` kalır; sezgisel "özet nerede biter" tahmini kullanılmadı, çünkü yanlış kesim "tam metin" etiketiyle kirli veri üretir.
- **Onaylı kararların metni parser düzeltmesinden sonra yenilenir** (Orhan onayı, 2026-10-26; Themis uyguladı): onaylı kararlarda yalnız metin alanları (`full_text`, `text_completeness`, `outcome` yalnız boşsa) yeni parser çıktısından yenilenir; `review.edits` içindeki alanlara dokunulmaz. Onay, düzenlemeler ve doğrulama durumu aynı kalır. Eski `decision` satırı silinmez, `superseded_at` ile kapatılır; reddedilen kararlara dokunulmaz. Komut: `python -m app.loaders.refresh_text [--dry-run]` (Görev 04b).

### 2026-10-27

- **v1 = kapalı beta chat** (Orhan): amaç ajanın kalitesini ölçüp artırmak ve arayüzü iyileştirmek. Basit giriş (kayıt yok, admin davet eder, yeni `user` rolü); kullanıcı soru sorar, yapılandırılmış cevap alır, geri bildirim bırakır. KVKK metinleri ve LLM bölge şartı (EU) açık yayına kadar kapsam dışı.
- **Chat arayüzü yönü: Alternatif B "Önce netleştir"** (Orhan; `docs/design/chat-ui/alt-B.png`, masaüstü `alt-D.png`): olay özeti üstte, eksik bilgiler tek tek ve "neden soruyorum" ile sorulur, sorular atlanabilir (koşullu cevap), mod seçici üstte sabit (kısa / ayrıntılı / gerekçeli), gerekçeli modda hüküm haritası tablosu.
- **Betada onaysız kaynak** (Orhan): `analyzed` durumdaki kaynaklar aranır ve "onaylanmadı" etiketiyle gösterilir; `rejected` hiçbir zaman. Açık yayından önce ayarla kapatılır (`KB_SEARCH_INCLUDE_UNREVIEWED`). (2026-11-22 K1 ile değişti)
- **Embedding: OpenAI** (Orhan): `text-embedding-3-large`, 1024 boyut (mevcut şema).
- **Ajan çerçevesi** (Orhan onayı, Themis önerisi): LangGraph iskelet + düğümlerde Pydantic AI tipli çağrılar; sabit iş akışı, dar LLM düğümleri; "okunanlar" kodla üretilir; atıf kapısı kodla. `deepagents` ana yoldan çıkar (2026-10-03 kaydını değiştirir). Görevler: 14 arama, 15 sözleşme + eval, 16 web, 17 ajan, 18 bağlama.
- **Ortak web kodu `packages/web-core`** (Themis, Görev 16): iki arayüz (dashboard-web, `services/web`) için ortak API istemcisi ve üretilmiş OpenAPI tipleri, oturum/proxy, güvenlik başlıkları, hata kodu çevirisi, giriş formu ve test kurulumu `packages/web-core`'a taşındı; yeni `services/web` (chat) onu kullanır. Kopya yok.

### 2026-10-29

- **Chat bağlantı kurtarması (Görev 16, PR82; Codex, Orhan'ın düzeltme talebi):** md. 1–4'ün olgu/netleştirme akışını ve Görev 16'nın bağlantı kurtarma kabulünü korumak için, kesilen netleştirmede kullanıcı son metin sorusundan netleştirmeyi açıkça yeniden başlatabilir; bilgilerin tekrar girileceği belirtilir. Son kullanıcı turu yeniden yüklemede de kurtarma seçeneğini açar. Mevcut API'nin metin mesajı yolu kullanılır; Görev 15'e idempotency/replay sözleşmesi eklenmez. SSE ayrıştırıcısı UTF-8 ve CRLF sınırlarını chunk'tan bağımsız işler.

### 2026-10-29

- **Görev 17 inceleme düzeltmeleri** (uygulama; md. 4, 25, 31): fıkra atfı, okunan metindeki fıkra sınırı ve alıntıyla birlikte doğrulanır; bent sınırı doğrulanamıyorsa madde düzeyinde kalır. Eval fixture alıntılarına yapay fıkra işareti eklenmez. Modelin tarih olguları da soru metnine bağlanır; kesilen zorunlu metin eksik kaynak sayılır. Soru metni ve sağlayıcı hatasının içeriği yapılandırılmış loga yazılmaz. Gerçek model eval'i ayrı yetkilendirme ve üç vaka tablosu bekler; görev henüz tamamlandı sayılmaz.

## Açık öneriler (karar bekliyor)

- **2026-10-01, Baran (WP grubu):** Yüksek riskli / acil vakalarda (ör. SGK tespiti sonrası "ne yapalım") sistem otomatik cevap vermesin, uzman insana (Baran/İbrahim) eskalasyon yapsın. Bu eskalasyon ayrı paket veya kredi olarak ücretlendirilsin. Themis olumlu görüş bildirdi (hibrit model: makine + insan onayı). Tetikleme kullanıcı seçimi değil sistem tespiti olmalı: konu sınıfı + süre işliyor mu + belirsizlik düzeyi. Fiyatlandırma, SLA ve kapsam kararı Orhan + Baran + İbrahim'de.
- **2026-10-01, İbrahim:** Marka/isim/tasarım. Şu an sıfır. Palet yönü: lacivert temelli (SGK/ÇSGB akrabalığı), kurumsal ama soru sormaya cesaretlendiren. Themis isim adayı listesi çıkaracak, Orhan'la gruba sunulacak.

### 2026-10-29 — Görev 17 bağımsız inceleme takibi

- **Tarih düzeltmesi ve log mahremiyeti** (Orhan'ın PR81 takip talebi; md. 4, 31): aynı konudaki yeni olay tarihi, şablondaki tarih olgusuyla birlikte güncellenir. Açıkça bilinmiyor verilen, doğrulanamayan veya çelişen tarih düzeltmesi önceki tarihi geri getirmez; netleştirme ister. Tarih verilmemiş turda önceki olgu korunur. Kapının ayrıntılı hata metni modelin tekrar isteminde ve iç durumda kalır; düğüm izine yalnız sabit hata kodları ve adetler yazılır. Gerçek model değerlendirmesi ve Postgres kabul kapısı bu düzeltmenin yerel sahte model testlerinden ayrı kalır.

### 2026-10-30 (Görev 17, çevrimdışı hata düzeltmesi)

- **Soru bağlamının korunması:** Hüküm haritası ve taslak düğümlerine özgün kullanıcı sorusu olay verisi olarak aktarılır. Genel şablonun tarih/statü olguları sorunun konusunu taşımadığından, yalnız arama parçalarına dayanmak konu kaymasına yol açabilir. Kaynak uygunluğunu gözetme talimatı da korunur; bu değişiklik hukuki uygunluğun deterministik doğrulaması değildir (md. 22, 23, 25).
- **Eksik netleştirme:** İşe iade şablonunun mevcut tuzak kuralında zaten istenen toplu/bireysel sözleşmeyle kıdem şartının kısaltılması sorusu kritik olgu olarak eklenmiştir. Kaynak metni veya künye eklenmemiştir; bilinmeyen yanıt koşullu yolda kalır. Ücret değişikliği ve TİS alacağı için yeni özel şablonlar bu düzeltmenin kapsamında değildir; genel şablonun bu vakalarda özel eval beklentilerini karşılamadığı açıktır.

### 2026-10-30 — Görev 17 koşullu resmi dil sözleşmesi adayı

- **Çevrimdışı aday** (Orhan'ın dar talebi; Görev 17 kip kapısı, md. 22–23, 25): ortak dil talimatında koşullu ve yeterlikli koşullu -iyor biçimleri ile üretilen alanların kapsamı açıklaştırılır. Birebir kaynak/kullanıcı metni, atıf, yapı ve hukuki anlam korunur. Kapı, şema ve tekrar sayısı değişmez. Sahte model testleri yalnız talimat taşımasını gösterir; gerçek model itaati ve hukuki doğruluk kanıtlanmış değildir. Eksik kaynak kapsamı ve desteklenmeyen bildirim/kısaltma çıkarımları ayrı kabul açıklarıdır.

### 2026-10-30 — Görev 17 istek bazlı taslak sözleşmesi

- **Dar çevrimdışı uygulama** (Orhan'ın uygulama yetkisi; md. 1–4, 22–23, 25): ortak `ChatAnswer` ve statik `DraftOutput` korunur. Taslak ve kapı tekrarı, konu kartındaki olgu anahtarlarından türetilen istek bazlı Pydantic alt modelini kullanır; sağlayıcı şemasında anahtarlar enum, boş konuda yalnız null olur. Mevcut `critical_unknown` kümesinin kapsamı tip doğrulamasında aranır; bilinen/uygulanmayan olgular zorunlu değildir. Rewrite aynı kısıtları taşır; yalnız üretilen dil alanları değişebilir, durum, anahtarlar, atıflar (üretilen `used_for` açıklaması hariç), liste sayısı ve sırası korunur. Mevcut iki typed retry veya kapı denemesi artırılmaz; tip doğrulaması tükenirse mevcut servis hata yolu kullanılır. Bu sözleşme kaynakların semantik desteğini veya model kalitesini kanıtlamaz; gerçek model eval'i, kaynak kapsamı ve Görev 17/18/demo kabulü açık kalır.

### 2026-10-30 — Görev 18 bağlantı uygulaması

- **Kalıcılık ve kota** (uygulama, md. 25, 31): ajan modunda kullanıcı girdisi SSE
  başlamadan kaydedilir; başarılı assistant sonucu terminal olayda kalıcılaşır.
  Hatalı/yarım akış tamamlanmış cevap olarak kaydedilmez. Günlük kota UTC gününde
  yeni metin sorularını sayar, netleştirme cevaplarını saymaz.
- **Kaynak okuma** (md. 4, 25): servis anahtarı yalnız KB okuma yollarını açar;
  dashboard yetkisi sağlamaz. Zorunlu mevzuat arama parçalarından değil tarihli tam
  madde endpoint'inden alınır. Eksik madde arama parçasıyla tamamlanmış sayılmaz.
- **Açık kalite riski:** Görev 17'nin birleştirilmesi semantik kabul değildir.
  SB-001 başlık/gövde çelişkisi ve alıntılarca desteklenmeyen iki sonuç bulgusu
  açıktır; tam kaynak getirmek bunları giderdiğinin kanıtı değildir. Gerçek model
  değerlendirmesi ayrı, maliyet korumalı koşuda yapılmalıdır.

### 2026-10-31 — Görev 18 bağımsız inceleme düzeltmeleri

- **İdempotent teslim (S1; md. 1–4, 25, 31):** kalıcı konuşma teslim kaydı,
  istek kimliğini, seçilmiş bilgileri ve tamamlanmış sonucu tutar. Yeniden deneme
  yeni kullanıcı turu veya kota tüketmez. Ajan checkpoint alanında ayrı teslim
  makbuzu tutulur; tüketilmiş isteğin tamamlanmış olayları tekrar sunulur.
  Süreç kaybıyla yarım kalmış tüketimin durumu belirsizse ikinci graph yürütülmez.
  Fixture modunun eski açık yeniden başlatma davranışı korunur.
- **Akış kapasitesi (S2):** auth transaction'ı kimlik doğrulama biter bitmez
  kapatılır. App akış kilitleri normal KB/auth havuzundan ayrıdır; süreç başına
  dört teslim kabul edilir, doluyken 503 döner. Ajanın dört yürütme yeri ve
  checkpoint havuzundan bağımsız thread kilit bağlantıları vardır. TCP kopması
  kabul edilmiş teslimi iptal etmez; kilit tamamlanana veya upstream zaman
  aşımına kadar tutulur. Yeniden bağlanan istemci eşzamanlı graph başlatamaz.
- **Atıf sadakati (S3/S4; md. 4, 25):** UUID kaynak yalnız dönen sürüm kimliği
  aynıysa tam metindir. Eksik/değişmiş sürüm açık alıntı gösterimine düşer.
  Geçici/Ek, harfli madde ve sayısal fıkra ekleri ayrı ayrıştırılır.
- Gerçek-model kabulü ve önceki SB001 semantik bulguları açık kalır.

### 2026-10-31 — Görev 18 tamamlanmış hata teslimi (2026-11-22 kaydıyla değişti)

- **Terminal hata hidrasyonu** (Orhan'ın dar üretim düzeltmesi talebi; md. 25, 31):
  tamamlanmış `error` + `done(turn_id=null)` teslimi bekleyen istek değildir.
  Konuşma detayı son tamamlanmış teslimin tipli hata kodunu ve güvenli
  parametrelerini `terminal_error` ile taşır; assistant cevap/tur uydurulmaz.
  Kaynak yetersizliği canlı akışta ve yeniden yüklemede Türkçe gösterilir,
  tamamlanmış kaynak hatası tekrar model çağrısına yönlendirmez. Yeni soru
  sorulabilir; gerçek yarım teslim aynı istek kimliğiyle kurtarılabilir.
  Fixture modunun açık yeniden başlatma yolu korunur. Bu teslim düzeltmesi
  SB001 kaynak/başlık/desteklenmeyen sonuç bulgularını kapatmaz.


### 2026-10-31 — Görev 18 tamamlanmış hata politikası (2026-11-22 kaydıyla değişti)

- **Canlı teslim ile hidrasyon eşitliği** (dar inceleme düzeltmesi; md. 25, 31):
  kalıcı teslimde `error` + `done` tüm hata kodları için terminaldir. Yeniden
  deneme gövdesi temizlenir; otomatik yeni istek veya model çağrısı başlatılmaz.
  Kullanıcı yeni soru sorabilir. `done` gelmeyen kesinti ve bekleyen teslim aynı
  istek kimliğiyle sürdürülür; fixture yeniden başlatma davranışı korunur.
  SB001 kaynak/başlık/desteklenmeyen sonuç bulguları açık kalır.

### 2026-11-09 — Görev 18 kapsamı

- **Görev 18 bağlantı işi olarak kabul edilir** (Orhan): chat'in agent'a,
  kalıcılığa ve geri bildirime bağlanması, teslim ve hata politikası. Kabul
  kanıtı, boş KB ile gerçek model üzerinden dürüst kaynak yetersizliği yolu ve
  entegrasyon testleridir. Onaylı kaynaklarla esaslı SB-001 cevabı (onaylı
  kaynak kümesi, atıf ve başlık desteği, semantik eval) Görev 19'a taşınır.
- **Dergi taraması (Görev 20)** (Orhan, 2026-11-10): Çalışma ve Toplum'un yeni
  sayıları her cumartesi 11:00 (TR) app tarafından taranır, kararlar bekleyen ve
  teyitsiz olarak inceleme kuyruğuna girer. Kaynağın otomatik tarama olduğu
  `ingest_job.kind = crawl` üzerinden tutulur ve kuyrukta rozet / filtre olarak
  görünür. Her tarama dashboard'da "Taramalar" tablosunda listelenir; cumartesi
  WP grubuna kısa bilgi mesajı gider. Kapsam yalnız yeni sayılar; eski sayılardaki
  eksik kararlar ayrı iş. Siteden toplu çekmede şimdilik engel yok (robots.txt
  yalnız `/wp-admin/`'i kapatıyor), nazik hız sınırıyla. Dergi başlığı ve özeti
  yalnız arama içindir, kaynak mahkeme kararı metnidir (İbrahim, 2026-10-03).
  Canlıda ilk koşu 14.11.2026.

### 2026-11-10 — Görev 20a uygulama kararları (Orhan onayına tabi)

- **Dosya düzeyinde onay:** taramadan gelen `ingest_file`, arşiv yükleyicisi gibi
  `review_status = approved` (`approved_by` NULL, sistem) yazılır; insan kapısı karar inceleme
  kuyruğudur (`source.status = analyzed`, extraction bekleyen). Böylece gözden geçirenden aynı
  kararı iki kez (Dosyalar'da ve kuyrukta) onaylaması istenmez; dosya onayı yalnız tür ve
  künyeyi söyler, kararın kaynak olarak kullanılmasına karar vermez. Karar, onay ve yayın
  otomatik değildir; `verification` teyitsiz, `source_rank` editoryal.
  Seçenek: `pending` yazmak (Dosyalar ekranında da onay beklesin). Reddedildi: çift kapı, 70
  karar/ay için anlamsız yük.
- **Toplu onay bandı taramadan gelen kayıtlara uygulanmaz:** `POST /review/decisions/bulk-approve`
  ve yükleyicinin `--approve-band` yolu kuyruğu `origin != journal_scan` ile süzer. Tarama
  kayıtları tek tek incelenir.
- **Mükerrer adayı = yükleyicinin `duplicate_group`'u:** aynı mahkeme + daire + E/K arşivde varsa
  yeni kayıt yine açılır, `fields.duplicate_group` ile işaretlenir (kuyruk ve detay bunu zaten
  döner; güvenilirlik puanı düşer, dolayısıyla toplu onay dışıdır). Görev 13 `matches` yalnız
  Dosyalar ekranındadır; üçüncü bir mekanizma eklenmedi. Mevcut kaydın hiçbir alanı değişmez
  (onay, düzeltme, extraction): bu yüzden mevcut kaydın detayı yeni adayı **listelemez**
  (arşiv satırında grup anahtarı yok); yalnız aday mevcut olanı gösterir.
- **Sayaçlar `journal_scan`'de, `ingest_job.stats` boş:** aynı bilgi iki yerde tutulmaz.
  `duplicates` = zaten elde olan karar sayfası / dosya (aynı yazı kimliği ya da aynı sha256);
  "mükerrer adayı" (aynı E/K, kuyruğa alındı) raporda sayı bazında ayrı sayılır ve özetin
  `duplicate_candidates` alanında gelir. Böylece indirilen + mükerrer + hata = sitedeki karar.
- **"Yeni sayı" = arşivdeki en büyük `journal_issue`'dan büyük sayı.** Arşiv boşsa tarama
  `failed` (`archive_empty`) olur: tüm sayıları indirmek istenmez; elle `--issue N` çalışır.
  Yarıda kalan / başarısız son taramanın sayıları bir sonraki koşuda yeniden denenir
  (`completed_with_errors` taramanın hataları kendiliğinden yeniden denenmez; `--issue N`).
- **Aynı siteden olmayan PDF bağlantısı izlenmez** (karar sayfasıyla aynı ana makine); aksi
  halde sayfa içeriği uygulama sunucusuna rastgele adres çektirebilirdi.

### 2026-11-10 — Görev 20b uygulama kararları (Orhan onayına tabi)

- **Taramadan kararlara bağlantı iş kimliğiyle:** kuyruk uç noktasına `job_id` süzgeci eklendi
  (tarama kaydının `job_id`'si); "Bu taramadan gelen kararlar" bağlantısı kuyruğun "Tümü"
  sekmesini açar, böylece sonradan onaylanan / reddedilenler de görünür. Kuyruk iş kimliğinden
  taramaya geri bağlantı vermez (API'de eşleme yok).
- **Kaynak satırı:** karar detayında yalnız `journal_scan` için zaman, sayı ve dergi sayfası
  bağlantısı; yükleme ve arşiv yalnız adıyla ("Kaynak: Arşiv"), API'nin vermediği alan uydurulmaz.
- **E2E verisi:** `infra/demo/journal_scans.py` iki tarama satırı yazar ve Demo 09 / 10'u ilk
  taramanın kaydı yapar (ağ yok); `make demo-data` çalıştırır.

### 2026-11-22 — Test kaynak kuralı (K1)

- **Onaysız kaynak yalnız `high` / `medium` bantta okunur** (Orhan; md. 25): otomatik onay
  mekanizması gelene kadar TEST / kapalı betada, inceleme kuyruğunda onay bekleyen ama güven bandı
  `high` ya da `medium` olan kaynaklar (önce mevzuat maddeleri) aranır ve okunur. `low` bant ve
  reddedilmiş (`rejected`) kaynak hiçbir zaman okunmaz. Bu kaynaklar arama sonucunda ve madde
  okumada `review_status="analyzed"` ve `band` ile gelir; cevapta ve izde "onaysız (test)" diye
  işaretlenir. md. 25 kapısı aynen çalışır (okunmamış kaynağa atıf yok). Yayımlanmış madde varsa
  o okunur, onaysız çıkarım onun yerine geçmez; md. 4 gereği olay tarihinde yürürlükte olan sürüm
  döner, başlangıç tarihi bilinmeyen sürüm okunmaz.
- **Tek ayar: `KB_TEST_SOURCE_BANDS`** (varsayılan boş = yalnız onaylı kaynak; TEST'te
  `high,medium`). 2026-10-27 tarihli "Betada onaysız kaynak" kaydındaki
  `KB_SEARCH_INCLUDE_UNREVIEWED` anahtarı kalktı ve bu kaydın yerini bu kural aldı: eski anahtar
  artık okunmaz (ayarlı kalsa da onaysız kaynak açılmaz), bant ayrımı olmadan onaysız kaynak
  gösterilmez. `low` yazılırsa uygulama açılışta hata verir.
- **Açık yayından önce yeniden karar gerekir:** açık yayında ayar boş bırakılarak davranış
  kapatılır; onaysız kaynağın açık yayında gösterilip gösterilmeyeceği o zaman ayrıca kararlaştırılır.

### 2026-11-22 — Görev 19 B4: kaynak yetersiz cevabının içeriği

- **Fallback boş kalmaz** (Görev 19 spec'i, Orhan onayı; md. 25): kapıdan geçemeyen cevap ve
  `answer_not_verified` hatası `source_gap` taşır: konu, okunamayan `must_read` künyeleri ve
  nedenleri (retrieve izindeki `missing_source`), kullanıcının verdiği olgular (bilinmeyenler
  hariç), bir sonraki adım. Hepsi iz ve olay kaydından yazılır, modelden gelmez; künye yalnız
  okunamayan `must_read` listesinden çıkar.
- **Hata turu kaydedilir** (2026-10-31 "terminal hata hidrasyonu" kaydının yerine): ajandan
  gelen terminal hata, `Turn.error` taşıyan assistant turu olarak saklanır ve `done.turn_id`
  döner; böylece hata turuna da geri bildirim verilir. Cevap uydurulmaz: turda cevap yoktur,
  yalnız hata ve `source_gap`. `terminal_error` yalnız bu karardan önce kaydedilmiş teslimler
  için dolar. App tarafı yeniden denenebilir teslim hataları (`chat_unavailable`) tur olmaz.

### 2026-11-22 — Görev 19 B6 tur 1: doğrulanmış satır yoksa da kaynak yetersiz cevabı

- **Hata değil, dürüst cevap** (B6 tur 1 kök neden analizi; onay birleştirmede verilir; md. 25):
  hüküm haritasında doğrulanan satır kalmayınca ajan artık `answer_not_verified` hatası değil,
  B4'ün "kaynak yetersiz" cevabını döner (`source_gap` dolu, `holding_map.rows` boş). Sözleşmede
  boş hüküm haritası yalnız `source_gap` taşıyan cevapta geçerlidir. B4 kaydındaki "turda cevap
  yoktur" ifadesi artık geçersizdir: ajan `answer_not_verified` hatasını hiç üretmez. Kod ortak
  `ErrorCode` listesinde, app ve web'de yalnız bu karardan önce kaydedilmiş hata turları için
  durur. Beklenmeyen hatalar `internal_error` olarak kalır. Eval puanlamasında kaynak yetersiz
  cevabı durum ve başlık puanı almaz.
- **Okuma sınırı:** şablonun `must_read` listesinde adıyla geçen madde veya genelge bölümü
  20.000 karaktere kadar gösterilir (2020/8 m.2.8.1 yaklaşık 17.000 karakter); diğer kaynaklar
  6.000'de kalır. Bütün genelge künyesi ("2020/8") aramanın bulduğu en fazla 6 bölümü okur.
  `must_read` girdisi `when` ile yalnız bir dalda okunabilir (`asked_when` ile aynı anlam); dal
  dışında okunmaz ve okunamayan kaynak sayılmaz.
- **Seçenekli olgular:** seçenekleri olan her olguda (yalnız dal olgularında değil) seçeneğe
  uymayan serbest metin bilinmiyor sayılır; olgu kritikse sorulur. Giriş adımına her seçenekli
  olgunun seçenekleri verilir.
- **Model çıktısı strict olmayan output tool ile gönderilir:** Anthropic, strict şemayı (Native
  Output veya strict tool) bir grammar'a derler ve grammar büyüyünce isteği reddeder; 6 ve daha
  fazla kritik bilinmeyen olguda taslak şeması bu sınırı aşıp 400 döndürüyordu. Şema yine
  pydantic ile doğrulanır; uymayan çıktı yazılı yeniden denemeye girer. Sağlayıcının ret
  mesajı (400/422 gövdesindeki mesaj, istisna metni değil) en çok 500 karakterle log'a yazılır;
  soru ve kişisel veri log'a girmez.

### 2026-11-22 — Teyitsiz Yargıtay künyeleri aday listesinde (Görev 19 devri, açık konu 1)

- **Vaka dosyasına girmez** (Orhan; md. 25, 2026-10-02 doğrulama kuralı): karararama'da esas /
  karar numarasıyla teyit edilmemiş Yargıtay künyesi `eval/cases/*.yaml`'ın hiçbir alanında
  (`must_cite`, `must_not`, `traps`) yer almaz. Vaka analizinde bulunan böyle künyeler
  `eval/candidates/unverified-decisions.yaml`'da dergi sayısı ve kullanılacağı vaka / alanla
  bekler. SB-003 (3), SB-005 (2) ve SB-013'ün (2) yedi künyesi oraya taşındı.
- **Geri dönüş:** künye karararama'da teyit edilip KB `decision` tablosuna yüklenince vakadaki
  yerine döner ve listeden silinir; bulunamazsa ya da E/K tutmazsa listeden silinir. Teyit
  edilemeyen künye düzeltilmez, yerine benzeri aranmaz.
- **Puan etkisi yok:** yedi künye zaten `missing_in_kb`'deydi (must_cite paydasının dışında) ve
  ajan bunları okuyamıyordu. İçeriği taşıyan tuzak cümleleri künyesiz kalır, dayanak teyit
  bekliyor diye işaretlidir. Test, aday listesindeki teyitsiz numaranın vakalara dönmesini engeller.

### 2026-11-22 — Düşen hüküm satırlarının izi (Görev 19 devri, açık konu 6)

- **Satır satır iz:** `verify_rows` düşen her satır için neden kodunu (`dropped_by`'daki kod),
  taslağın verdiği `source_id`'yi (çözülemese de) ve alıntının ilk 300 karakterini toplar.
  `holding_map` düğümünün çıktısında `dropped_rows` olarak, eval sonuç JSON'unda `CaseResult.rows_dropped`
  olarak yer alır; md tablosuna girmez.
- **Gizlilik:** düşen satırın alıntısı modelin yazdığıdır ve soruyu ya da olguları yansıtabilir.
  Log/trace yalnız kaynakta birebir bulunan alıntıyı taşır (kaynak çözülemezse `source_id` =
  `unresolved`); aksi hâlde yalnız uzunluk + kısa özet (`quote_len`, `quote_sha8` = sha256 ilk 8).
  Ham alıntı yalnız eval koşucusunda (`Deps.keep_dropped_text`), sonuç JSON'unda
  (`rows_dropped_text`) tutulur, logda değil. SB-002 ve SB-014 düşüşleri bu izle tahmin yerine okunur.

### 2026-11-22 — Görev 19 kapandı (Orhan)

- **Kapanış:** r4 (20 vaka, 3,94 USD) tek eşikte düştü: SB-039 must_ask %0. Neden #101'de giderildi ve
  LLM'siz testle doğrulandı. Ayrı ücretli teyit koşusu yapılmaz; teyit bir sonraki işin eval turunda
  yapılır.
- **Sonraki aday işler:** intake'in serbest metni seçenek değerine bağlaması; 5510 m.102'nin KB'de
  okunur hâle gelmesi. Ayrıntı: `eval/results/2026-11-22-ozet.md` "Kapanış".

### 2026-11-23 — Chat arayüzü "Liman" teması (Görev 21, Orhan)

- **Yön:** chat web (`services/web`) "Liman" tasarımına taşınır; referans `design/glarus-ui/liman.html`.
  Marka Glarus + "by siestai"; Libria izleri chat arayüzünden kalktı.
- **Tema kapsamı:** Liman değerleri yalnız `services/web/src/app/globals.css` içinde `:root` üzerinde
  paylaşılan token adlarını ezer. `packages/ui` yalnız yeni token adlarını ve varsayılanlarını taşır
  (varsayılan "dudak" 0 px, navy = primary); dashboard görünümü değişmez.
- **Fontlar:** Newsreader + Figtree (OFL), `@hukuk/ui/fonts/glarus` ayrı modül; dashboard yüklemez.

### 2026-11-23 — Sidebar: kısa başlık ve sabitleme (Görev 22, Orhan)

- **Başlık:** agent prompt'u 2-5 kelime, en fazla 40 karakter, isim öbeği ister; deterministik sınır
  `hukuk_models.chat.clamp_title` (48 karakter, kelime sınırı, üç nokta yok). App başlığı konuşmanın
  ilk anlaşılan olayından bir kez yazar; sonraki turlar değiştirmez. Migration 0020 mevcut uzun
  başlıkları aynı kuralla kısaltır (geri alınamaz).
- **Sabitleme:** `chat_conversation.pinned_at`; kullanıcı başına en fazla 3 (`pin_limit`, 409), yalnız
  sahip sabitler (admin de başkasının konuşmasını sabitleyemez), PUT/DELETE idempotent. Liste: önce
  sabitler (ilk sabitlenen üstte), sonra `updated_at` azalan.

### 2026-11-28 — İbrahim test hesabı döngüsü (Görev 23, Orhan)

- **Döngü:** İbrahim'in test hesabı gerçek kullanıcı testidir. Soru → Themis hesabın geçmişini inceler → eksikler issue → uygulama + review + canlıya alma → aynı sorularla canlıda yeniden test → sonuç WP grubuna.
- **Eval kaynağı:** hesaptaki sorular eval vakası olur (`eval/cases/IB-*.yaml`, soru olduğu gibi; beklenti İbrahim'in geri bildirimine ve kaynak metnine dayanır, hukuki sonuç İbrahim onayına tabidir).
- **Her iterasyon bir issue'dur** (#125 ilk iterasyon); yeniden test canlıda aynı olgularla yapılır.
- **İterasyon 1:** SGK genelgesi 2018/38, 2020/8 ve 1475 m.14 mevcut yükleyicilerle `analyzed` olarak yüklenir. Soru yakalama ve olgu kaybı ayrı issue; 6356 / 7036 Orhan kararı bekliyor. Ayrıntı: `docs/tasks/23-ibrahim-iteration-1.md`.

### 2026-11-29 — Görev 24c: arama sıralaması, şartnameden iki sapma (Themis)

- **`header` ağırlığı B kalır** (şartname: A). Kanun maddesinde `header`, `ref` ve `title`'ı tekrar eder; A olursa aynı sözcükler iki kez sayılır ve künye/başlık eşleşmesi gövde-dışı sinyalleri boğar. Karar chunk'ında `header` atıf yapılan maddeler ve anahtar sözcüklerdir: başlıktan daha zayıf bir sinyal.
- **Normalizasyon `34` ve bulunan sözcük payı** (şartname: `32`). Bayrak `32` tek başına uzunluğu normalleştirmez (yalnız `rank / (rank + 1)` ölçekler); uzunluk için `2` gerekir, bu yüzden `2 | 32 = 34`. Skor ayrıca sorgudaki sözcüklerin chunk'ta bulunan payıyla çarpılır: `ts_rank_cd` tek başına sık geçen tek sözcüğü tekrarlayan chunk'ı, bütün sözcükleri bir kez geçiren chunk'tan üstte tutuyordu (testle gösterilir). Paydaya yalnız sözlüğün atmadığı (sözcük çıkaran) sözcükler girer; durdurma sözcüğü ("diye", "belki") bütün chunk'ların payını aynı oranda düşürmesin diye.
- **Sorgu sözcükleri:** 1 karakterlik parçalar atılır, **2 karakterlik sözcükler kalır** (şartname 1-2 karakter diyordu): "iş", "ek" gibi konu sözcükleri olabilir. `STOP_WORDS`'te "ne" durur: Postgres'in Türkçe sözlüğü de zaten atar, "ne bis in idem" "bis in idem" olarak aranır, kaybı yok.
- **Maliyet:** `found` ve `ts_rank_cd` yalnız düz `@@` eşleşmesinin `ts_rank` ile en iyi 200 adayında (`RANK_CANDIDATES`) hesaplanır; OR sorgusu bir sık sözcükle tabloyu eşleştirse de sözcük başına sorgu ve `ts_rank_cd` en çok 200 satırda çalışır.
- **Migration 0021 canlıda:** chunk tablosu ~47 bin satır + HNSW. Yeniden hesap 5000'lik id gruplarında, her grup ayrı transaction'da (`autocommit_block`). Sentetik ölçüm (47 bin satır, 1024 boyutlu embedding, HNSW): upgrade 90 s, downgrade 74 s. Deploy `alembic upgrade` koşar; canlıda birkaç dakika beklenir, yazma yapan yükleyiciler o sırada çalıştırılmaz.

### 2026-11-29 — Olay tarihi ve kural sorusu (Görev 24a, Themis)

- **Olay tarihi:** olay tarihi olayın kendi tarihidir (fesih, ölüm, kaza, tespit, ceza, başvuru); işe giriş, ilk sigortalılık veya statü değişikliği tarihi olay tarihi sayılmaz. Karar kodda verilir (`facts.py`), prompt'ta değil: uygulanacak kanun sürümünü model belirleyemez (md. 4). Anahtar sözcükler sözcük başından eşleşir ("dava" ≠ "davalı"); "işe giriş bildirgesi" başlangıçtır.
- **Kullanıcının verdiği olgu:** model sessizce "bilinmiyor" yazarsa önceki tur olgusu silinmez; yalnız kullanıcının kendi sözü siler ("bilmiyorum", "tarihi yok"). Mesajın başka yerindeki "yok" ("ihbar öneli yok") silmez.
- **Kural sorusu:** olgu vermeyen ve kuralın kendisini soran soruya (ceza, kanun, madde, dayanak anılan "nedir" / "ne kadar", ya da "dayanağı", "hangi madde") soru sorulmaz; cevap kuraldır, olguya bağlı dallar koşullu yazılır (İbrahim, IB-002). Hesap sorusu ("kıdem tazminatı hesabım ne kadar") kural sorusu değildir; eksik olguları sorulur.

### 2026-11-29 — Görev 25a: arama ölçümü (Themis)

- **Olay tarihi (as-of):** eval artık bir tarihle (varsayılan bugün) arar; ajanın aramasındaki gibi o gün yürürlükteki sürüm döner. Önceden tarihsiz olduğundan bir maddenin eski sürümleri listeyi dolduruyordu.
- **Künye başına tek sonuç:** aynı tür ve `ref`'in en iyi sıradaki sonucu sayılır; sonraki parçalar ve sürümler atılır (`ref`'i boş olan sonuçlar ayrı sayılır). R@5/10/20 ve MRR bu listeden hesaplanır. Eski `recall@5/10` satırları ham sonuç üzerindedir; yeni ölçülerle karşılaştırılamaz.
- **Okunabilir beklenti sayımı:** beklenen kaynak o gün aramanın döndürebildiği bandda değilse (`missing` / `not_readable`) "okunamayan beklenti" olarak ayrı raporlanır; tür içi metrikler yalnız okunabilir beklentileri sayar. Arama koduna dokunulmadı.

### 2026-11-29 — Tür başına arama ve karar alanı (Görev 25b, Themis; İbrahim'in önerisi, #133)

- **İbrahim 29.11:** sosyal güvenlik sorusu iş hukuku kararlarını, iş hukuku sorusu sosyal güvenlik kararlarını getirmemeli; kaynak türleri de birbirini bastırmamalı (md. 28: kaynak türleri ayrı aranır). Karar: `/kb/search?group_by_category=true` her türü kendi filtresiyle arar, tür başına kota 4 / 3 / 3, tür içinde tam metin : vektör = 1 : 3, künye başına tek sonuç. Varsayılan tek liste değişmez; ölçüm analizi `analiz/2026-11-29-arama-kalitesi.md` §3.
- **Karar alanı (`decision.domain`, `chunk.domain`; Migration 0022):** kural deterministik ve `app/decision_domain.py`'de sabit: (1) atıf yapılan kanun: sosyal güvenlik 5510, 506, 1479, 2925, 2926, 4447, 5502; iş hukuku 4857, 1475, 6356, 7036, 2821, 2822, 5521; ikisi birden `karma`; (2) kanun yoksa yalnız Yargıtay dairesi: 10. ve 21. HD sosyal güvenlik, 9., 22. ve 7. HD iş hukuku; (3) kalanı `bilinmiyor`. **Şartnamenin ötesindeki ekler** (5502, 2821, 2822, 5521 ve 7. HD): Themis önerisi, ortak onayı bekliyor. Şartnamedeki 6098 listede **yok**: TBK hem iş hem sosyal güvenlik kararlarında geçer, alanı ayırmaz. BAM/BİM daireleri numarayla eşlenmez (BAM'ın "9. HD"si Yargıtay 9. HD ile aynı alanı taşımaz). Filtre yalnız karar listesine uygulanır; `karma`, `bilinmiyor` ve doldurulmamış kararlar her iki alanda da döner (yanlış sınıflandırma bir kararı aramadan silmesin).
- **Neden `chunk.domain` (join değil):** onaylanmamış kararın chunk'ı `decision`'a değil `extraction`'a bağlı (K1 test kaynak kuralı); join onları kaçırırdı. Alan türetilmiştir (`tsv` gibi): yerinde güncellenir, geçmişi tutulmaz. `kb.approve_extraction` onayda hesaplar; eski satırlar `python -m app.loaders.decision_domain [--dry-run]` ile doldurulur (idempotent, 500'lük gruplarda, chunk güncellemesi HNSW'ye de yazdığı için ayrı transaction'lar).
- **Arşivdeki dağılım** (`data/decisions-v5`, 6.334 karar): iş hukuku %83,7 (5.299), sosyal güvenlik %14,1 (893), `bilinmiyor` %2,1 (133), `karma` %0,1 (9). Beklenti (%13-20 sosyal güvenlik) tutuyor.

### 2026-11-29 — Görev 25c: ajanın okuma bütçesi ve hüküm haritası birleşimi (Themis)

- **Serbest arama bütçesi:** `retrieve` `group_by_category` ile arar (sorgu başına kanun 3, genelge 3, karar 2); serbest aramadan okunan toplam kaynak en çok 15 (`FREE_SEARCH_SOURCES`). `must_read` ve künyesi sorulan kaynak sınıra dahil değil, önce okunur; zaten okunmuş kaynağa denk gelen serbest sonuç da sınırdan düşmez. Kural sorusunda ve sosyal güvenlik şablonlarında (`domain: sosyal_guvenlik`: `olum_yaslilik_aylik`, `sgk_bildirim_prim`, `hizmet_tespiti`, `idari_para_cezasi`) karar kotası 1; sosyal güvenlik şablonunda karar araması `domain` süzgeciyle. İş hukuku şablonlarına `domain` konmadı (kapsam dışı).
- **Hüküm haritası birleşimi:** düzeltme turundan sonra iki taslağın doğrulanan satırlarının birleşimi alınır. Satır kimliği: aynı kaynak (`citation.source_id`) ve aynı `condition_quote` (boşluk ve büyük/küçük harf farkı hariç); şart ve sonuç metni modelindir, ikinci satır saydırmaz. Aynı satırda düzeltme turunun yazımı kazanır. Düşen satır sayıları (`dropped_by`) düzeltme turununkidir; iz iki taslağın satır sayısını ayrı yazar (`first_draft_rows`, `rows`).
- **Hüküm haritası girdi bütçesi:** toplam 30 bin token tahmini; karakter/token oranı 3 (Türkçe hukuk metni için tutucu tahmin, tokenizer sayımı değil), yani 90 bin karakter. Kaynak başına: must_read 15 bin, serbest aramadan gelen 4 bin karakter. Sıra: must_read, kanun, genelge, karar; bütçe bitince sondakiler önce kesilir, 1000 karakterden az kalan kaynak hiç gösterilmez. Kesilen kaynak künye, önce/sonra karakter olarak ize yazılır. Model yalnız gösterilen kaynaklara satır dayandırabilir. Cevap taslağı (`draft`) bu görevde değişmedi, tüm okunan kaynakları görmeye devam eder.
- **5510 m.28** `olum_yaslilik_aylik` must_read'ine eklendi (İbrahim onayı bekliyor; test döneminde 28.11 kuralı geçerli). Eskimiş "low, okunamaz" notu düzeltildi.

### 2026-11-30 - Görev 26 planı: soru sınıflaması, şablondan bağımsız arama, cevap yazımı (Themis)

- **Genel çözüm ilkesi (Orhan, 30.11):** canlı doğrulama bulguları tek soruya göre değil, hata sınıfına göre kapatılır. Kodda soru metni ya da konuya özel eşleme olmaz; şablon içeriği veridir ve bütün şablonlar aynı denetimden geçer. Her PR geliştirme setiyle, eski setlerle ve uygulayıcının görmediği ayrı bir setle ölçülür.
- **Soru türü ve alan (#133):** tür `bilgi` / `olay`, alan `is_hukuku` / `sosyal_guvenlik` / `karma`. Karar iki katmanlıdır: önce kod (kesin olay işaretleri kazanır), sonra modelin etiketi. Tür akışın tamamını yönetir (kart, netleştirme, hüküm haritası, cevap biçimi, durum etiketi). Bilgi sorusunun cevabı yeni `general` durumudur.
- **Bilgi sorusu olan eski vakalar:** önceki beklenti "eksik olguyu sor" idi (ör. SB-003). #133 kuralıyla soru sorulmaz, aynı olgular "duruma göre değişenler" dalı olarak yazılır. Vaka beklentileri 26b'de buna göre güncellenir; değişen her vaka PR açıklamasında listelenir.
- **Hak kazanma koşulu / usul ayrımı (uzman geri bildirimi, 28.11):** hakkın doğumu için aranan şartlar (yaş, süre, gün, olay) `kosul`; hakkın kullanılması ya da ödemenin başlaması için yapılan işlemler (yazılı istek, başvuru, bildirim, belge, onay, sevk, ilişik kesme) `usul`. Koşul sorulduğunda usul satırı cevabın dayanağı olmaz, hüküm haritasında etiketli kalır. Uzman teyidi bekler; test döneminde varsayılan budur.
- **Kapsam dışı bırakılanlar:** low bant onayları, IB-001'in beklenen hukuki cevabı, eski madde numarası eşlemesi (1475 m.14), TL tutarı. Şartname: `docs/tasks/26-question-type-retrieval-answer.md`.

### 2026-11-30 - Görev 26b: soru türü ve alanı akışı yönetir (Themis, Claude Code)

- **Sınıflayıcı (`agent/classify.py`):** üç tür işaret. *Kesin olay* (tek başına `olay`): tam tarih; yan cümle sonunda birinci şahıs geçmiş zaman ("çıkardım,", "ettim ama"); birinci şahıs sıfat-fiil ("çalıştığım"); kendine soru ("miyim/miyiz"); kendi yükümlülüğü ("vermeliyim", "yapmam lazım"); sayı + çoğul birinci şahıs iyelikli birim ("12 işçimizin"); önceki turdan bilinen kişisel olgu. *Kişisel iz* (kodun `bilgi` demesini engeller, karar modele kalır): her birinci/ikinci şahıs biçimi ve zamir, "diyelim ki" ile kurulan anlatım, geçmiş ya da şimdiki zamanla anlatılan olay ("bildirmiş", "gitti.", "alıyor"), sayı + birim ("5 ay"; yazıyla sayı da: "beş yıldır", "bir" hariç, çünkü belirsiz tanımlıktır: "bir işçi"), sayı + tekil iyelikli biçim ("250 günüm"; aynı ek "5 dönem", "2 durumda" gibi adlarda da görüldüğünden kesin işaret değildir), "bu durumda / bu örnekte", önceki turun `olay` türü (o turun olayı yalnız seçenekli olgulardan kurulmuş olabilir: "kadınım, 4/a'lıyım"; eski kayıtlarda tür yoksa `olay` sayılır). *Kural işareti* (iz yokken `bilgi`): genel soru kalıbı ("nedir", "nelerdir", "hangi", "kaç", "nasıl", "ne kadar", yalın "mı"). Asimetri bilinçli: yanlış bir iz yalnız kodun karar payını düşürür, olay → bilgi hatası yaratmaz. Konuya özel sözcük listesi yoktur.
- **Kişisel olgu / kapsam olgusu:** şablonun seçenekli olgusu (dal, statü) kapsamdır; tarih, sayı ya da metin olgusu ve olay tarihi kişiseldir. Önceki turda kişisel olgu verilmiş bir sohbet `olay` kalır.
- **Spesten sapmalar (§26b.2, §26b.6):** spesin kesin olay örneklerindeki "müvekkil" ve "babam" kesin işaret değil, iz olarak işlenir (birinci şahıs iyeliği "babam" iz kalıbına düşer; "müvekkil" sözcük listesi olurdu, sınıflayıcıda konu ya da soru sözcüğü tutulmaz). Güvenli yöndedir: yalnız kodun karar payını düşürür, olay → bilgi hatası yaratmaz. Spesin `test_classify.py` adlı tablo testi `services/agent/tests/test_agent_classify.py` adını taşır (`packages/ingest/tests/test_classify.py` ile pytest modül adı çakışmasını önlemek için).
- **Gözden geçirme düzeltmeleri (t26b review):** "5 dönem prim ödenmesi şartı nedir?", "Son 2 durumda ne olur?" artık `olay` değil, modele kalır; önceki turu `olay` olan sohbette genel soru ("Kaç gün gerekir?") kodla `bilgi` yapılmaz. Düzeltmeler işaretleri kesin ile iz arasında taşır, soru kalıbı eklemez. Çevrimdışı ölçü (97 soru): kodun karar payı %62,9 (önce %63,9; QT-052 artık modele kalır), doğruluk %100, olay → bilgi 0. Kod katmanının alan doğruluğu (%1) alan kabulünü ölçmez: kod alanı yalnız soruda kanun numarası geçerse verir; alan eşiği (≥ %85) yalnız `--llm` ile ölçülür (`eval_types` çıktısı bunu yazar).
- **Bilgi sorusu taslağı ve arayüz:** taslak modeli bilgi sorusunda yalnız kullanıcının verdiği kapsamı görür (bilinmeyen olgu ve olay tarihi yok) ve hüküm haritası satırlarını `fact_value` / `result` olmadan alır. Web'de hüküm haritası, düzenleme ve "Duruma göre değişenler" başlığı (`answer-text.ts` dahil) `status` yerine `question_type === "bilgi"` ile seçilir: bilgi sorusunun md.25 kaynak yetersiz cevabı `conditional` durumdadır ama olaya uygulanan satır ve düzenlenebilir rozet göstermez.
- **Kanun → alan eşlemesi** tek kaynağa taşındı: `hukuk_models/law_domain.py`; `app/decision_domain.py` oradan alır. Her şablon (genel hariç) `domain` yazar: iş hukuku şablonları `is_hukuku`, `ucret_turu` `karma` (tazminat + SGK bildirimi). Sonuç: iş hukuku şablonlarında karar araması artık `domain=is_hukuku` ile yapılır (karma ve bilinmiyor kararlar yine gelir); `karma` alan karar aramasını süzmez.
- **Kural haritası:** bilgi sorusunda model yalnız koşul + birebir alıntı yazar (`RuleMapDraft`); satırın olay alanlarını kod koyar: `fact_value` boş, `result` nötr `unknown` (arayüz göstermez; `HoldingResult` değişmedi). Dar kural haritası: iki satırdan az (kanun ya da zorunlu kaynak gösterilmişse bir kez düzeltme istenir).
- **Kapı:** `general` cevapta başlıkta olay çerçevesi ("somut olay", "bilinmediğinden", "belirtilmediğinden", "verdiğiniz bilgi", olay/olgu/bilgi sözcüğüyle birlikte "belirlenememektedir") taslağı bir kez düzeltmeye gönderir; son taslakta da varsa öteki kapı sorunları gibi kaynak yetersiz cevabına düşer. "Asgari ücretin altında belirlenememektedir" gibi kural cümlesi çerçeve sayılmaz.
- **Eval:** `expected.question_type: bilgi` olan 16 vakanın ve etiket setinde `bilgi` olan SB-005, SB-035, SB-042'nin (gözden geçirmede eklendi; bu üçüne `question_type` ve `domain` de yazıldı) durumu `general` oldu; bunlardan netleştirme bekleyen 12'sinin `must_ask`'ı boşaltıldı, `asks: none` eklendi (liste PR açıklamasında). Şablon denetim testi (`test_topics.py`) bu olguları şablonun sorduğu olgular olarak ölçmeye devam eder. Fixture senaryoları olay akışını gösterdiğinden SB-016 ve SB-026 için `*.general.answer.json` eklendi.

### 2026-12-01 - Görev 26d: sorulan yön, koşul / usul, statü tespiti, zorunlu atıf (Claude Code)

- **Sorulan yön (`IntakeOutput.asked_aspects`, `agent/classify.py`):** `kosul`, `usul`, `tutar`, `sure`, `yaptirim`, `dayanak`. Önce kod kalıpları (genel soru sözcükleri: "şart / koşul / hak kazan / hangi hallerde / kimler", "başvur / nereye / hangi belge / nasıl yapılır", "tutar / hesapla", "süre / en geç / önel / zamanaşımı", "ceza / yaptırım / -mamanın", "dayanak / kaynağı / hangi madde"); kod bulamazsa modelin listesi; ikisi de yoksa boş (varsayılan `kosul` yok). Sıra sorudaki geçiş sırasıdır. Karşı vakalar: "başvuru şartı" koşul, "başvuru süresi" süre (usul değil); "süreli" (kısmi / belirli süreli) süre değil. **Zayıf sözcükler (inceleme düzeltmesi):** "ne zaman", "ne kadar" ve "işlem" çoğu kez başka bir yönü sorar ("Ne zaman emekli olabilirim?" ve "ne kadar prim günü gerekir?" koşul sorar, "Hangi işlemler idari para cezası gerektirir?" yaptırım sorar). Bu yüzden yalnız güçlü kalıp yoksa **ve** model yön vermediyse sayılırlar (iz: `aspects_by: code_weak`). Güçlü kalıp varsa zayıf sözcük atılır; model bir yön verdiyse onun listesi geçerlidir. Birleştirme yok, öncelik sırası: güçlü kod → model → zayıf kod. Hem usul hem başka anlam taşıyabilen sözcük usul sayılır: kural kapanır, 26d öncesi davranış (güvenli yön).
- **Satır yönü (`HoldingRow.aspect`, isteğe bağlı):** tanımlar talimatta geneldir; kaynak bir işlemi "şarttır" diye yazsa da işlem hakkın kullanılmasına ilişkinse satır usuldür (uzman geri bildirimi, 28.11). Bilinmeyen etiket satırı düşürmez, etiketsiz bırakır; eski cevaplar (`aspect` yok) geçerlidir. Migration yok (cevap JSON).
- **Kapı:** koşul sorulup usul sorulmadığında usul satırı başlığın dayanağı olamaz ve yalnız usul satırı alıntısına dayanan nokta yazılamaz: bir kez düzeltme; son taslakta nokta düşer, usul satırı başlık dayanağından sayılmaz (kalan satır yoksa başlık dayanaksız: mevcut kural; izde `unsupported_headline` yerine ayrı kod `usul_headline_final`, inceleme düzeltmesi). Bir alıntı, aynı kaynakta satırın alıntısını içeriyor ya da onun içindeyse o satıra dayanır; hiçbir satıra denk gelmeyen alıntı usul sayılmaz.
- **Zorunlu atıf (`MustRead.cite`):** kaynak okunduysa ve dalı **bilinen olgularla** tutuyorsa (dal olgusu bilinmediği için okunan kaynak "aktif dal" sayılmaz; ortak kaynak her zaman) cevabın bir noktası ya da dalı ona atıf yapmalıdır. Yapmıyorsa bir kez düzeltme; yine yoksa cevap geçer, ize `uncited_required`. Düzeltme yalnız bu yüzden istendiyse ve düzeltilen taslak kapıdan geçemezse ilk cevap kullanılır (atıf istemek cevabı kaybettirmez). Liste (uzman teyidi bekler): `idari_para_cezasi` 5510 m.102 (ortak), 5510 m.11 (işyeri bildirgesi dalı); `olum_yaslilik_aylik` 5510 Geçici m.2 ve 2018/38 K3-2 (yaşlılık dalı, birden fazla hal "evet"). **Uzmana sorular (inceleme):** (1) 2018/38 K3-2.3, K3-2 ile aynı dalda okunuyor ama `cite` değil; bilinçli mi, yoksa o da zorunlu atıf mı olmalı? (2) 4857 m.17, `kidem_ihbar` ihbar dalında `cite` olmalı mı? 26d kabulü m.17'yi iki ihbar sorusunda da bekliyor; şartname ise `cite`'ı ceza yükümlülüğü ve statü kaynaklarıyla sınırlıyor. Seçimler şimdilik değiştirilmedi.
- **Statü ve dönem tespiti:** sigortalılık geçmişi şablonda rolleriyle ayrı olgulardır (`status_role`: ilk hal, son hal, birden fazla hal, ilk sigortalılık tarihi); şema bunların birlikte bulunmasını, ilk ve son halin aynı seçenekleri taşımasını, birden fazla halin `evet` / `hayir` olmasını ister. İlk hal ve birden fazla hal hiç sorulmaz (giriş adımı seçer); yalnız okunanı değiştirir (birden fazla hal "hayır" ise Geçici m.2, K3-2, K3-2.3 okunmaz). Son hal ve ilk tarih şablonun 26c kuralıyla sorulmaya devam eder (`genel`de `statu` da). İlk ve son hal biliniyor ve farklıysa birden fazla hal kodla "evet" olur ; model "hayır" demiş olsa da öyledir, çünkü bu değer giriş modelinin okumasıdır ve kullanıcının kendi sözü olduğu burada ayırt edilemez, iki farklı hal daha güçlü kanıttır (inceleme düzeltmesi). Böylece belirleyici kaynaklar okunur ve sıra talimatı uygulanır. Birden fazla hal, farklı ilk / son hal ya da şablonun `status_transition` tarihinden (yaşlılıkta 2008-10-01, K3-2'nin ayrımı) önce ilk sigortalılık varsa taslağa genel sıra talimatı eklenir: önce hangi hüküm / hangi hal ve onu belirleyen olgu, sonra koşullar; belirlenemiyorsa iki dal. Kodda hukuki sonuç cümlesi yoktur.
- **Web:** hüküm haritasında `usul` satırı küçük "usul" etiketi taşır (tablo, kart ve kural listesi). Ekran okuyucu ve fareyle üzerine gelme için tam anlam verilir: "Usul adımı (hak kazanma koşulu değil)". Öteki yönler etiketsizdir.

### 2026-12-01 - Görev 26e: soru freninde tarih alıntıdan, dala bağlı zorunlu atıf (Claude Code)

- **Tarih alıntıdan (`facts.guard_fill`):** canlıda (IB-001) mesajdaki "1.2.2008" için soru freni mesajda birebir geçen alıntıyı verdi ama değeri farklı bir tarihti (büyük olasılıkla gün / ay yer değiştirmiş); tarih kuralı onu reddetti ve kullanıcıya yazdığı tarih soruldu. Artık tarih olgusunda (tarihsiz seçenek değilse) alıntıda tek bir geçerli tarih varsa değer odur, modelin değeri yok sayılır; alıntıda tarih yoksa eski yol (modelin değeri); iki ya da daha çok tarih varsa tahmin edilmez, ret: `ambiguous_quote_date`. Yazımlar: g.a.yyyy, gg.aa.yyyy, g/a/yyyy, g-a-yyyy, yyyy-aa-gg, "1 Şubat 2008"; sayısal biçimlerde gün önce (`topics.parse_date`, `topics.dates_in`). `build_facts` tarih kuralları değişmedi (mesajda yazılı, gelecekte değil, başlangıç tarihi olay tarihi değil). İz: dolan olgu `from: quote|model`; reddedilen tarih `value_shape` (ör. `d.m.yyyy`; tarihin kendisi ve rakamı yazılmaz, KVKK md.31). Bütün şablonların tarih olgularında geçerli.
- **Dala bağlı zorunlu atıf (`MustRead.cite_when`, `cite_group`):** `cite_when` `when` ile aynı biçimdedir, yalnız `cite: true` ile yazılır ve yalnız bilinen olgularda tutar (bilinmiyor durumunu listeleyemez). `cite_group`: aynı gruptaki zorunlu kaynaklardan birine atıf yeter; hiçbiri atıf almazsa `uncited_required` grubun bütün künyelerini listeler. Düzeltme döngüsü değişmedi (bir düzeltme, sonra iz ile geçer). Veri: `kidem_ihbar` 4857 m.24 ve m.25 `cite: true, cite_when: {soru_konusu: [ihbar]}, cite_group: fesih_hakli_neden` (canlıda iki madde okunup içerikleri kullanıldığı halde yalnız m.17 atıf alıyordu). **Uzman sorusu:** ihbar dalında m.24 / m.25'ten birine atıf zorunlu olmalı mı, yoksa ikisi ayrı ayrı mı? Kıdem dalında zorunlu tutulmadı. Teyit bekler.

### 2026-12-01 - Görev 27b: tek belge yükleyicisi, belge yürürlük durumu, 9 kanun (Claude Code)

- **Yol seçimi ve eşikler** (`hukuk_ingest/documents/split.py`, gerçek Mevzuat dosyalarıyla seçildi): yönetmelik / tebliğ önce madde, sonra başlık, sonra pencere; genelge / iç emri / talimat / genel yazı önce başlık, sonra madde, sonra pencere. Madde yolu: en az 3 madde, numara sorunu (atlama, tekrar, sıra dışı) madde başına ≤ 0,15, maddeler metnin ≥ %50'si. Başlık yolu: en az 2 başlık (numaralı ya da KISIM / BÖLÜM: 2013/11 yalnız bölümlerden oluşur), başlıklar metnin ≥ %50'si; sıraya uymayan numaralı satır (`unplaced_heading`) yolu reddetmez, bölümün uyarısı olur (2024/12'de 301 başlığa 165). Pencere 4-6 bin karakter, paragraf sonunda; 15 bin karakteri aşan birim ~10 bin karakterlik parçalara bölünür (`m.4/2`, `K1-B1/3`). Madde düzeni normalleştirilir ("MADDE1", "Amaç Madde 1 —", "Kapsam MADDE 2 –(1)").
- **Bant kuralı** (`hukuk_ingest/documents/confidence.py`): `low` yalnız metin kalitesi (taramanın OCR + `borderline_quality` uyarısı, işlev sözcüğü oranı bozuk metin, metinsiz sayfa); yapı uyarıları ve pencereler `medium`; tarih bilinmemesi bilgi amaçlı. Genelge A3 kuralından iki fark: numara atlaması / sıra dışı başlık `low` değil `medium` (şartname: "yapı uyarılı → medium"), okunamayan değişiklik notu `low` değil `medium` (yeni genelgelerde bunlar çoğunlukla başka genelgeye parantez içi atıf; `low` 2011/13, 2013/11, 2016/21'i okunamaz bırakırdı). 2018/38 ve 2020/8 bu yükleyiciye girmez, A3 kuralını korur.
- **Künye:** genelge türleri mevcut biçimde ("2020/20 m.2.3"; pencere "2011/13 b.4"; numarasız talimat için anahtar "talimat-calisma-talimati"). Yönetmelik / tebliğ anahtarı tür + dosya adı ("yonetmelik-yillik-ucretli-izin-yonetmeligi": dosya adı parser değişince değişmez, metinden okunan başlık değişebilir); genel yazı anahtarı tarih + sayının son grubu ("genel-yazi-2024-11-19-106354419"), ikisi yoksa dosya adı. Künye "<anahtar> <birim>"; etiket "Yıllık Ücretli İzin Yönetmeliği m.4", "SGK genel yazısı 19.11.2024 tarih ve ... sayılı, b.1".
- **Yürürlük durumu kaynakta** (`source.legal_status`, migration 0024): belge düzeyinde tek değer, yeni tablo gerekmedi. 506 `mulga` (dosya adı). Önceki 5 kanunun kaydına alan eklenmez (`Law.status_from_file`): 1475'in dosya adı da "mülga" der ama md. 14 yürürlükte; çıktıları bayt bayt aynı kaldı.
- **9 kanunun kendi kaydı** (`amending_acts.toml`): her kayıtlı kanunun kendi yürürlük tarihi olması kuralı (mevcut test) için 506, 854, 2829, 3713, 5953, 6098, 6735 eklendi; 4447 ve 6331 zaten değiştirici olarak kayıtlıydı, kendi maddeleri için istisnalar eklendi. Kaynak: dosyadaki kanunun kendi yürürlük maddesi; "izleyen aybaşı", "altı ay sonra" gibi kurallar RG tarihinden hesaplandı ve notta "hesaplanmış" yazıyor; tek tarihi olmayan maddeler (6331 m.6, m.7; 4447 m.24, m.56, m.62) tarihsiz bırakıldı. 506 için ortak teyidi gerekir (RG dört sayıda yayımlanmış, ilki alındı). Değiştirici kanunlar kaydedilmediği için değişiklik notu taşıyan maddeler `low` kalır (açık iş).
- **İnceleme düzeltmeleri (2026-12-01, Claude Code):**
  - Yürürlük durumu: "Bu Genelge ile 2008/77 sayılı Genelge yürürlükten kaldırılmıştır" belgeyi mülga yapmaz. Belge kaldırmanın aracıysa ("Bu X ile") ya da kaldırılan, sayı / tarihle anılan başka bir belgeyse cümle belge hakkında değildir. "Bu Yönetmelik, ... tarihli Karar ile yürürlükten kaldırılmıştır" ise belge hakkındadır.
  - Hariç tutma nedenleri: `draft` (başta büyük harfle "TASLAK / TASLAĞI" yazan ya da yalnız bu sözcükten oluşan satır) ve `fragment` (madde başlıkları `FRAGMENT_FIRST_ARTICLE` = 5 ya da sonrasından başlayan yönetmelik / tebliğ). Yüklenen dosyada da aynı neden hata olarak döner. Genel yazıda aynı tarih ve aynı sayı aynı yazıdır: ikincisi `duplicate`.
  - Word dosyası `--raw-dir` verildiğinde her zaman ham dosyadan yeniden okunur (önbellekteki metin eski olabilir). OCR'ın madde numarasında harf okuması ("Madde l", "Madde I", "1O") normalleştiricide rakama çevrilir. Madde yolunda ilk maddenin üstündeki metin başlık bloğundan uzunsa (`HEAD_BLOCK_CHARS` = 400, gerçek dosyalarda en çok 221) ya da başlıktan uzun bir satır içeriyorsa `Giriş` birimi olur (`text_before_first_article`, `medium`). Metin kaybolmaz.
  - Genel yazı anahtarı: sayının yazı yılı olmayan son rakam grubu ("19662804-MEV-EC 7103/2014" → 7103). İnceleme "en uzun grup" önermişti, ama eski biçimde en uzun grup birim kodudur ("79961784/ 045/2717986"), seri numarası değildir.
  - Kanun yüklemesi: `python -m app.loaders.statutes statutes.jsonl --only 506 854 2829 3713 4447 5953 6098 6331 6735` yalnız bu görevin 9 kanununu yükler. `hukuk-ingest statutes` her kayıtlı kanunu yazar; 5510'un 13.10.2026 snapshot'ı da bunlara dahildir ve `--only` olmadan yüklenir.
  - Kayıt: kanunun kendi metninden okunan istisnalar (6331 md. 38, 4447 md. 63, 7036 md. 38) o metnin mevzuat.gov.tr URL'sini taşır; bağlı oldukları yasanın `source_url`'si başka bir kanunun tablosudur.


### 2026-12-02 - Görev 27d: 8 kanunun yürürlük tablolarından değiştirici kanun tarihleri (Claude Code)

- **Kaynak:** 4447, 6331, 5953, 854, 2829, 6098, 3713 ve 6735 güncel metinlerinin sonundaki "... YÜRÜRLÜĞE GİRİŞ TARİHLERİNİ GÖSTERİR TABLO/LİSTE". Biçim 4857 / 5510 satırlarıyla aynı: kabul tarihi metindeki değişiklik notundan (tabloda yok), RG alanları metinde olmadığı için yazılmadı. "X tarihinden geçerli / itibaren uygulanmak üzere" satırlarında yürürlük X, kapsamda "geriye etkili; yayım ..."; "izleyen aybaşı / ayın başı" kuralları hesaplandı ("hesaplanmış"). Zaten kayıtlı bir kanunun tarihi bu tabloda farklıysa yalnız bu kanunun maddeleri için istisna eklendi; o kanunun başka kanunlar için söylediği değişmedi.
- **Genel tarihi yazılmayan yeni kayıtlar:** notu 5510, 4857 ya da 506 metninde de geçen yeni değiştiriciler (4571, 4958, 6462, 7179, 7418, 7447, 7499, 7566, 7577) `yururluk` almadı; tarih yalnız tablonun saydığı maddelere istisna olarak yazıldı. Genel tarih, 5510'un 6 maddesinin çizelgesini başka bir kanunun tablosundaki tarihle değiştiriyordu (5510 ve 4857 çıktısı bayt bayt aynı kalmalı; 506'nın 2008 öncesi geçmişi uzman ister). Bu tarihlerin 5510'a da uygulanması, 5510 tablosu okunarak ayrı bir işte karar verilir.
- **Aynı gün, başka AYM kararı:** 5953 tablosundaki 19/9/2019 (E.2019/48) ve 25/12/2019 (E.2019/108) kararları, kayıtta aynı tarihli başka kararlarla (4857 / 5510) aynı anahtarı paylaşır (`AYM` + tarih). 5953 maddeleri için istisna yazıldı; anahtar biçimi değişmedi.
- **Girilmeyen satırlar** (metinde notu yok, eşleşmiyor ya da tarih okunamıyor) görev raporunda listelendi. Bunlardan biri, 2829 tablosunda 4958 için yazan 6/8/2000 tarihidir: tarih kanunun kabulünden (29/7/2003) önce olduğu için girilmedi.
- **Test:** `tests/fixtures/statutes/inforce_tables/<kanun>.txt` (tablonun metinden kopyası); kayıttaki her tablo tarihi ve kanun numarası o kanunun tablosunda geçer. Sözle verilen tarihler (andiçme 9/7/2018, "izleyen aybaşı") testte ifadeleriyle listelidir.
