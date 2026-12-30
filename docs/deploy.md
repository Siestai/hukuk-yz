# Yayın (Dokploy)

Durum: taslak, **henüz yayına alınmadı**. Yayını Orhan onaylar. Adres:
`dash-hukuk.siestai.com`. Yerel çalıştırma için: [local-dev.md](local-dev.md).
Sunucu ayrıntıları (adres, erişim) repoda tutulmaz.

## Düzen

Dokploy'da tek compose uygulaması: `infra/compose/docker-compose.yml`
(postgres, migrate, app, worker, dashboard-web).

- **Yalnız `dashboard-web` dışarı açılır**: Dokploy'un Domains sekmesinde
  `dash-hukuk.siestai.com` → servis `dashboard-web`, port `3000`, HTTPS açık (TLS'i
  Traefik/Dokploy sonlandırır; sertifika Let's Encrypt). Domain ve Traefik etiketi Dokploy'da
  `dashboard-web` servisinin 3000 portuna ayarlanır; compose dosyası dışarıya port yayınlamaz.
- `app` (8000) ve `postgres` (5432) yalnız compose iç ağında kalır: alan adı eklenmez. Ana makine
  port eşlemeleri (`127.0.0.1:...`) yalnız `docker-compose.local.yml`'dedir; Makefile yerelde onu
  ekler, Dokploy yalnız `docker-compose.yml`'yi kullanır. (Dokploy'un kendi paneli ana makinenin
  3000 portunu kullanır; bu yüzden tabandaki dosyada eşleme yoktur.)
- Tarayıcı yalnız `dashboard-web` ile konuşur; `/api/*` isteklerini o `app`'e iletir.

### DNS ve TLS (Cloudflare)

- `dash-hukuk` A kaydı sunucu adresine gider, **Proxied** (turuncu bulut). Sunucu adresi repoda
  tutulmaz. Ayrı API alan adı yoktur: `app` iç ağda kalır (bkz. decisions.md).
- Cloudflare SSL/TLS modu **Full (strict)**. "Flexible" Traefik'in HTTPS yönlendirmesiyle döngüye girer.
- Let's Encrypt sertifikası ilk alınırken HTTP doğrulaması Cloudflare'den geçemezse kaydı geçici
  olarak "DNS only" yap, sertifika alınınca Proxied'a döndür (ya da Traefik'e Cloudflare Origin
  Certificate ver).
- **İstemci adresi:** Cloudflare istemci adresini `X-Forwarded-For`'a yazar. Traefik varsayılan
  olarak güvenmediği kaynaktan gelen `X-Forwarded-For`'u atar, kendi gördüğü adresi (Cloudflare'in)
  yazar; bu hâlde IP başına giriş sınırı tüm kullanıcılar için Cloudflare adresleriyle sayılır.
  Düzeltmek için Dokploy Traefik ayarında `websecure` entrypoint'ine
  `forwardedHeaders.trustedIPs` olarak Cloudflare'in IP aralıkları
  (https://www.cloudflare.com/ips/) verilir; o zaman başlık `istemci, cloudflare` olur ve
  `TRUSTED_PROXY_HOPS=2` doğrudur. Bu ayar sunucudaki tüm Dokploy uygulamalarını etkiler.
  Kontrol: aşağıdaki "Kontrol" bölümündeki IP doğrulaması.

## Ortam değişkenleri

Dokploy'un **Environment sekmesinde** tanımlanır (`.env.example` her birini açıklar); Dokploy bunu
compose dosyasının yanına, `infra/compose/.env` olarak yazar (kök `.env` değil; compose ikisini de okur). Compose değerleri hem `${...}` yerine koymasıyla hem
`env_file` ile okur; `env_file` isteğe bağlıdır (`required: false`, compose v2.24+), dosya yoksa
hata vermez. Sır değerleri repoya yazılmaz.

| Değişken                                                                                                   | Üretim değeri                                                                                                                                                                                                                                                                                                                                                                        |
| ---------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `ENV`                                                                                                      | `production` (`dev` dışı: `FORWARDED_ALLOW_IPS` boşsa başlangıçta uyarı verir)                                                                                                                                                                                                                                                                                                       |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`                                                        | güçlü, benzersiz parola; `DATABASE_URL`'i compose bunlardan kurar                                                                                                                                                                                                                                                                                                                    |
| `COOKIE_SECURE`                                                                                            | `true` (varsayılan; **false yapma**)                                                                                                                                                                                                                                                                                                                                                 |
| `SESSION_TTL_HOURS`                                                                                        | `12`                                                                                                                                                                                                                                                                                                                                                                                 |
| `LOGIN_MAX_FAILS_PER_EMAIL`, `LOGIN_MAX_FAILS_PER_IP`, `LOGIN_WINDOW_MINUTES`                              | `5`, `20`, `15` (varsayılan)                                                                                                                                                                                                                                                                                                                                                         |
| `FORWARDED_ALLOW_IPS`                                                                                      | **`dashboard-web` VE `web`'in compose ağındaki adresleri ya da ağın CIDR'ı** (bekleme listesi formunu `web` çağırır) (`docker network inspect <proje>_default`); `*` değil. Boş kalırsa `app` istemci IP'sini hep `dashboard-web` adresi görür ve IP başına giriş sınırı ve bekleme listesinin IP sınırı herkes için tek sayaç olur                                                  |
| `TRUSTED_PROXY_HOPS`                                                                                       | `2`: önde Cloudflare proxy ve Traefik var (aşağıdaki DNS bölümüne bak). DNS kaydı "DNS only" yapılırsa `1`                                                                                                                                                                                                                                                                           |
| `FILE_STORE_ROOT`                                                                                          | Dosya deposunun konteyner içindeki yolu. Compose `app` ve `worker` için `/filestore` koyar (`filestore` adlı Docker volume, ikisine okuma-yazma bağlı); elle ayarlanmaz. Boşsa `/files` yükleme uç noktaları 503 verir, worker taramaz, karar PDF'i yalnız `ARCHIVE_ROOT`'tan gelir                                                                                                  |
| `FILE_DETECT_LLM_PROVIDER`, `FILE_DETECT_LLM_MODEL`, `FILE_DETECT_LLM_API_KEY`, `FILE_DETECT_LLM_BASE_URL` | Yüklemede tespitin LLM yedeği (Görev 13a). Varsayılan `none`: yalnız kurallar çalışır. `anthropic` + anahtar verilirse kuralların boş bıraktığı alanlar için belgenin ilk 2 sayfası (6.000 karakter) ve dosya adı Anthropic Messages API'sine gider (dosyanın kendisi gitmez). Sağlayıcı, bölge (`..._BASE_URL`) ve anahtar Orhan'ın kararıdır (`architecture.md`); worker'a verilir |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`                                                                          | `10`, `20` (varsayılan). `app`'in bağlantı havuzu: gruplu `/kb/search` aynı anda 5 bağlantı tutar (her kaynak türü için bir oturum, Görev 27c); 10 + 20 ile 6 gruplu arama beklemeden koşar (SQLAlchemy varsayılanı 5 + 10 ile 3). Toplam, Postgres `max_connections`'ın (varsayılan 100) altında kalmalı                                                                            |
| `KB_TEST_SOURCE_BANDS`                                                                                     | Kapalı test / beta: `high,medium` (test döneminde `high,medium,low`, görev 38). Açık yayın: **boş** (yalnız onaylı kaynak). Aşağıda "Test kaynakları (K1)"                                                                                                                                                                                                                                                                        |
| `ARCHIVE_HOST_DIR`                                                                                         | **İsteğe bağlı, eski.** Karar PDF'lerinin sunucudaki **mutlak** klasörü (aşağıda); compose bunu `app`'e salt okunur `/archive` olarak bağlar. Arşiv "Arşivin içeri alınması" adımıyla dosya deposuna alındıktan sonra gerekmez; `storage_key`'i boş kayıtlar için geçiş süresince kalır                                                                                              |
| `DASHBOARD_HOST_PORT`, `POSTGRES_HOST_PORT`                                                                | tanımlanmaz (yalnız yerel override dosyasında kullanılır; Traefik konteyner portuna ağdan ulaşır)                                                                                                                                                                                                                                                                                    |

`APP_API_URL` ayarlanmaz: compose `dashboard-web` için `http://app:8000` koyar. `ARCHIVE_ROOT`
da compose'dadır (`/archive`; **isteğe bağlı, eski**: yalnız dosya deposunda karşılığı olmayan karar
kayıtları için okunur, kaldırılması ayrı küçük iş).

## İlk kurulum

**İlk yayın demo veriyle yapılır** (Orhan, 2026-10-05), gerçek arşiv sonra yüklenir:

- Demo: `ARCHIVE_HOST_DIR`, Dokploy'un repoyu klonladığı klasördeki `infra/demo/archive`'ın
  mutlak yoludur. 3. ve 4. adımlar yerine yükleme `app` konteynerinde, `infra/demo` `/demo` olarak
  bağlanarak çalışır: `python -m app.loaders.decisions /demo/decisions.jsonl --files /demo/files.jsonl`
  (12 sentetik karar, [infra/demo/README.md](../infra/demo/README.md)).
- Gerçek veriye geçiş: demo kayıtları gerçek kayıtlarla karışmasın diye önce veritabanı sıfırlanır
  (yereldeki `make db-reset` gibi: postgres volume silinir, `migrate` yeniden çalışır; kullanıcılar da silinir, 2. adım tekrarlanır), sonra 3. ve 4. adımlar. Demo süresince yapılan onay/retler atılır; bunlar sentetik kayıtlar üzerinedir.

1. **Uygulamayı ayağa kaldır** (Dokploy'da Deploy). `migrate` servisi `alembic upgrade head`'i
   `app`'ten önce çalıştırır; sonradan elle: `docker compose ... run --rm app alembic upgrade head`.
2. **Kullanıcıları aç** (parola terminalde sorulur, argümanla verilmez): `app` konteynerinde
   (Dokploy terminali ya da `docker exec -it`):
   `python -m app.users create --email EPOSTA --name "Ad Soyad" --role reviewer`.
   Diğer komutlar: `set-password`, `deactivate`, `list` (`python -m app.users -h`).
3. **Karar arşivini yükle.** Ayrıştırma (`hukuk-ingest scan` ve `decisions parse`) veriye sahip
   makinede çalışır ([local-dev.md](local-dev.md), `make load-archive`); sunucuya yalnız şunlar gider:
    - `decisions.jsonl` ve `files.jsonl` (geçici bir klasöre), ve
    - karar dosyaları, aşağıdaki gibi.

    Yükleme `app` konteynerinde, o klasör `/work` olarak bağlanarak çalışır:
    `python -m app.loaders.decisions /work/decisions.jsonl --files /work/files.jsonl`
    (tekrar çalıştırılabilir; olan kaydı atlar). Dosya yolları (`ingest_file.path`) `ARCHIVE_ROOT`'a
    göredir: `Yargi_Kararlari_Arsivi/...`.

4. **Arşiv dosyalarını salt okunur bağla** (eski yol; 5. adımdan sonra gerekmez). Yalnız `Yargi_Kararlari_Arsivi/` klasörünü sunucuda bir
   dizine kopyala (örn. `rsync -a`; dizin yalnız okuyabilen bir hesaba ait olsun), `ARCHIVE_HOST_DIR`'i
   o dizinin **üst** klasörüne (içinde `Yargi_Kararlari_Arsivi/` bulunan) mutlak yol olarak ver.
   Dosyalar Çalışma ve Toplum'un sayfalarıdır (telif): yalnız giriş yapmış reviewer'lara, iç
   inceleme için sunulur; yayınlama ve çoğaltma yok. `app` her dosyayı sunmadan SHA-256'sını
   kontrol eder; eşleşmeyen dosya sunulmaz.
5. **Arşivin içeri alınması** (Görev 12c; tek seferlik, tekrar çalıştırılabilir). Karar kayıtları 3. adımla yüklendikten **sonra** yapılır. Drive'ın tam kopyası (`Mevzuat/`, `Yargi_Kararlari_Arsivi/`
   ve kökteki hesap tabloları) sunucuda bir dizine kopyalanır (örn. `rsync -a data/drive/ SUNUCU:/srv/arsiv-aktarim/`;
   Mac'ten gelen klasör adlarının NFC ya da NFD olması fark etmez). CLI, `filestore` volume'ünü
   bağlayan tek seferlik bir `app` konteynerinde çalışır (Dokploy terminalinde compose
   klasöründe; `/import` salt okunur bağlanır):

    ```bash
    docker compose run --rm -v /srv/arsiv-aktarim:/import:ro -v /srv/rapor:/rapor app \
      python -m app.files.import_dir /import --uploaded-by-system --report /rapor/ozet.json
    ```

    `/import` altındaki dosyalar `app` konteyner kullanıcısı tarafından okunabilir olmalıdır
    (okunamayan dosya hata olarak listelenir). `--report` yolu o kullanıcı için yazılabilir bir
    bağ olmalıdır (`/rapor` için `/srv/rapor` yazılabilir olsun); aksi halde özet yazılamaz.

    Her dosya dosya deposuna konur. SHA-256'sı 3. adımda yüklenen bir karar kaydınınkiyle aynıysa
    o kayda yalnız `storage_key` ve `original_name` yazılır (yeni kayıt açılmaz); diğerleri yeni
    kayıt olur (`doc_type` Drive klasör adından, yükleyen boş = sistem, tarama kuyruğunda; `worker`
    tarar). `Eskiler/` altındaki dosya, aynı adlı güncel dosyanın önceki sürümü olarak bağlanır
    (ad kuralı: uzantısız, harf/aksan/büyük-küçük harf farkı yok sayılan ad aynı olmalı); eşleşmeyenler
    özette listelenir. Özet (eklenen, eşleşen, atlanan, bağlanan, hatalı, eşleşmeyen `Eskiler/`
    dosyaları) ekrana basılır (Eskiler bağlama hatası da `errors`'a girer, çalışma sürer); bir dosyanın hatası çalışmayı durdurmaz. Çıkış kodu 1 hata olduğunu
    söyler. Komutu ikinci kez çalıştırınca eklenen 0 olmalıdır. Aktarım `FILE_MAX_BYTES` sınırına
    tabi değildir (yönetici sunucuda çalıştırır). İsteğe bağlı `--report YOL` özeti JSON olarak yazar (yol
    konteynerin içindedir; saklamak için ek bir `-v` ile bağla). Aktarımdan sonra dosyası depoya
    alınmamış karar satırı kalıp kalmadığına bak (özetteki `skipped` bunları göstermez):

    ```sql
    SELECT count(*) FROM ingest_file WHERE storage_key IS NULL;
    ```

    Sıfırdan büyük sayı, aynı SHA-256'lı ikinci satırlar (dergi yeniden basımı) olabilir; bunların
    PDF'i içerik adresli depodan açılır. Sayıyı `SELECT path FROM ingest_file WHERE storage_key IS
NULL` ile incele; deponun dışında kalan dosya varsa o satırlar için `ARCHIVE_HOST_DIR` gerekir.
    **Belge türü düzeltmesi (Görev 12d, bir kez):** 3. adımda yüklenen karar satırlarının `doc_type`'ı
    NULL'dır; içe aktarma da (yeni sürümle) eşleşen NULL satırları türler, ama eski satırlar için
    dağıtımdan sonra `app` konteynerinde önce `python -m app.files.backfill_doc_type --dry-run`,
    sonra `python -m app.files.backfill_doc_type` çalıştırılır (migration 0011 `gorus` türünü
    ekler, veriye dokunmaz; `ALTER TYPE ... ADD VALUE` migration'ın transaction'ı içinde çalışır,
    bu Postgres >= 12 ister). 0011 öncesi kodla içe aktarılan Görüş dosyaları `diger` almıştı:
    düzeltme ikinci bir geçişle bunlardan yalnız sistem içe aktarması satırlarını (`uploaded_by`
    NULL, `scan_result.import_path` dolu) `gorus` yapar; kullanıcının seçtiği türe dokunmaz.
    Çıktıdaki JSON'da tür başına güncellenen (`updated`), `diger`'den `gorus`'a çevrilen
    (`retyped`) ve NULL kalan (yolu boş) satır sayısı görünür; `--dry-run` ikisini de sayar;
    ikinci koşu 0 günceller ve 0 çevirir.

6. **Aktarım sonrası Drive salt arşivdir.** İki yönlü senkron yoktur; yeni dosyalar dashboard'daki
   Dosyalar ekranından yüklenir. `ARCHIVE_HOST_DIR` bağı, yukarıdaki kontrolde
   `storage_key`'i boş satır kalmadıysa ya da kalanların içeriği depoda varsa gerekmez (PDF
   uç noktası dosya deposundan sunar; `storage_key` doluysa `ARCHIVE_ROOT`'a düşmez). İçeriği
   depoda olmayan boş `storage_key`'li satırlar için eski yol çalışmaya devam eder.
7. **Giriş denemesi temizliği** (cron): `login_attempt` tablosu büyür. Dokploy'da Schedules ile
   `app` konteynerinde günlük: `python -m app.users prune-login-attempts` (30 günden eskiyi siler).

8. **Haftalık dergi taraması** (Görev 20; Orhan'ın onayından sonra açılır): Dokploy'da Schedules
   ile `app` servisinde: zamanlama `0 11 * * 6`, saat dilimi `Europe/Istanbul` (cumartesi 11:00),
   komut `python -m app.journal.scan`. `FILE_STORE_ROOT` app konteynerinde ayarlı olmalıdır
   (PDF'ler dosya deposuna konur); worker'a zamanlayıcı eklenmez. Etkinleştirmeden önce
   `python -m app.journal.scan --dry-run` (hiçbir şey yazmaz: yeni sayıları, karar sayfalarını ve
   PDF bağlantılarını listeler) ve gerekirse `--issue N` ile tek sayı elle koşulur. İstekler
   arası bekleme `JOURNAL_SCAN_DELAY_SECONDS` (varsayılan 2). İki tarama aynı anda koşmaz
   (ikincisi `skipped` döner, kayıt açmaz); yarıda kalan tarama bir sonraki koşuda kaldığı
   yerden devam eder. Sonuç dashboard'a gelmeden önce `GET /journal-scans` ve
   `GET /journal-scans/latest/summary` ile okunur. Dokploy'daki iş kaydı (kimlikler repoya
   yazılmaz) ve canlıdaki ilk `--dry-run` çıktısı PR'a / deploy notuna eklenir.

9. **Aranabilirlik kontrolü** (Görev 27a): her yükleyici / backfill koşusundan sonra (karar,
   genelge, mevzuat, `chunks`, `rescore`) ve şüphe olduğunda elle, `app` konteynerinde
   `python -m app.loaders.chunks --check-searchable` çalıştırılır; fark çıkarsa
   `--check-searchable --fix` ile düzeltilir. Neden: `chunk.band` yazma anındaki işlem
   görüntüsünden hesaplanır. Kaynak kilidi almayan bir karar yeniden yüklemesi aynı kaynağın
   onay / yeniden açma işlemiyle yarışırsa eski extraction'ın chunk'ları bandlı, yani
   aranabilir kalabilir (md. 25). Eşzamanlı yükleme zaten desteklenmez; kontrol bunu yakalar.

## Dosya deposu: yedek ve risk

Yüklenen ve aktarılan tüm dosyalar `filestore` Docker volume'ündedir. **Tek kopya sunucu
diskindedir**: disk ya da volume giderse dosyalar (ve Drive'dan başka kaynağı olmayan yüklemeler)
kaybolur; veritabanı yedeği dosyaları kapsamaz. Zamanlanmış yedek bu görevde yoktur; **12e olarak
önerilir ve 12c'nin hemen ardından yapılmalıdır**. O zamana kadar elle yedek (volume adı
`docker volume ls`'ten bakılır, Dokploy proje adıyla öneklenir):

```bash
docker run --rm -v PROJE_filestore:/filestore:ro -v /srv/yedek:/yedek alpine \
  tar czf /yedek/filestore-$(date +%F).tar.gz -C /filestore .
```

Yedek dosyasını sunucu dışına kopyala. Geri yükleme: aynı komutun `tar xzf` karşılığı, boş
bir volume'e. Dosyalar içerikle adreslendiği için (`sha256/ab/cd/<sha256>`) geri yüklenen bir
dosya yanlışsa uygulama onu sunmaz (SHA-256 kontrolü).

## Kontrol

- `https://dash-hukuk.siestai.com/healthz` → `ok` (API'ye bağlı değil).
- Giriş sayfası açılır, yanlış parola Türkçe hata verir, doğru parola kuyruğa götürür.
- Çerez `Secure` ve `HttpOnly`; yanıtlarda `Content-Security-Policy`, `X-Robots-Tag: noindex`.
- `app` ve `postgres` dışarıdan erişilemez (`curl` ile bu alan adının başka bir yolu yok).
- Birkaç yanlış girişten sonra `app` günlüğünde istemci IP'sinin `dashboard-web` adresi değil
  gerçek adres olduğunu doğrula (`FORWARDED_ALLOW_IPS` + `TRUSTED_PROXY_HOPS` doğru mu).

## Doğrulanmadı

Bu belge sunucuda denenmedi; Docker imajı CI'da derlenir ve `/healthz` kontrol edilir ama Dokploy
alan adı ve ağ ayarı, `FORWARDED_ALLOW_IPS` değeri ve Traefik'in tek proxy olması ilk yayında
elle doğrulanmalıdır. Aktarım komutu ve yedek komutu da sunucuda denenmedi (aktarım yerelde tam Drive kopyasıyla denendi, sayılar PR'da).

## Test kaynakları (K1)

Karar: `docs/decisions.md`, 2026-11-22. Otomatik onay mekanizması gelene kadar kapalı testte ajan,
inceleme kuyruğunda onay bekleyen kaynakları da okuyabilir; hangilerini okuyacağını `app`'in tek
ayarı belirler:

- `KB_TEST_SOURCE_BANDS` boş (varsayılan): yalnız onaylı / yayımlanmış kaynak aranır ve okunur.
- `KB_TEST_SOURCE_BANDS=high,medium`: güven bandı `high` ya da `medium` olan onaysız kaynaklar da
  `/kb/search` sonuçlarında ve `/statutes/{no}/articles/{madde}?as_of=` yanıtında döner; yanıtta
  `review_status="analyzed"` ve `band` bulunur, ajan bunları "onaysız (test)" diye işaretler.
  Yayımlanmış madde varsa her zaman o okunur.
- Genelge bölümleri (`/admin-acts/{ref}/sections` ve `/admin-acts/{ref}/sections/{bölüm}?as_of=`,
  aramada `category=admin_act`) aynı ayara bağlıdır. Genelge bölümleri için henüz onay ekranı
  olmadığından ayar boşken hiçbir genelge bölümü aranmaz ve okunmaz.
- `KB_TEST_SOURCE_BANDS=high,medium,low`: test döneminde (görev 38, `docs/decisions.md` 2026-12-30)
  `low` bantlı onaysız kaynak da okunur; cevapta aynı "onaysız (test)" işaretiyle gelir. Tanınmayan
  bir değer `app` açılışta hata verir. Reddedilmiş kaynak hiçbir ayarda dönmez. Ajan ayrıca bant
  süzmez: app'in döndürdüğünü okur. **Görev 38 deploy sonrası:** `low` genelge bölümleri ve
  doküman birimleri artık "bekleyen" sayılır, ama 0023 backfill'i (değiştirilmez) `low` genelge
  bölümünü dışarıda bırakmıştı; canlı DB'de `python -m app.loaders.chunks --check-searchable --fix`
  bir kez koşulur (önce `--fix`siz çalıştırıp farkı görmek serbest; çıkış 0 olmalı).
- Eski `KB_SEARCH_INCLUDE_UNREVIEWED` kalktı ve okunmaz. Ortamda tanımlıysa silin; onaysız kaynak
  isteniyorsa yerine `KB_TEST_SOURCE_BANDS=high,medium` yazın (eski anahtar `true` kalsa bile
  onaysız kaynak açılmaz).

**Açık yayından önce** bu ayar boşaltılır ve onaysız kaynağın gösterilmesi yeniden kararlaştırılır.
Değişiklikten sonra `app` yeniden başlatılır; arama indeksinin yeniden kurulması gerekmez.

## Chat ve ajan (Görev 18)

`web` tarayıcı girişidir; yalnız `APP_API_URL` ile app'e bağlanır.
`CHAT_BACKEND=agent`, `AGENT_BASE_URL=http://agent:8000`,
`CHAT_DAILY_LIMIT=20`, `AGENT_TIMEOUT_SECONDS=180` app ayarlarıdır.
`CHAT_DAILY_LIMIT` yalnız `user` rolünün günlük yeni soru sayısıdır (`admin` ve `reviewer` sınırsız);
gün Türkiye saatiyle 00:00'da yenilenir (Görev 31). Canlı ortamda bu değişken açıkça
(ör. 50) verilmişse varsayılan 20 onu değiştirmez.
`TERMS_VERSION` (varsayılan `2026-12-taslak-1`) ilk giriş onayının metin sürümüdür (Görev 32): kullanıcının
kabul ettiği sürüm bundan farklıysa ya da yoksa onay ekranı yeniden çıkar ve `user` rolü onaya kadar soru
gönderemez. Metinler değişince bu değer birlikte değiştirilir. Migration `0025` `app_user`a iki boş sütun
ekler: mevcut kullanıcıların hepsi bir sonraki girişte onay görür.
`WAITLIST_OPEN` (varsayılan `false`) tanıtım sayfasındaki (`/tanitim`) bekleme listesi formunu açar (Görev 34):
kapalıyken sayfa "yakında" notu gösterir ve `POST /waitlist` 403 `waitlist_closed` döner. Aydınlatma metni
onaylanmadan açılmaz. Açmak için `WAITLIST_IP_SECRET` (en az 16 rastgele karakter, repoya yazılmaz) da verilir:
IP adresi düz saklanmaz, bu anahtarla HMAC'lenir (saatlik IP sınırı için); `WAITLIST_OPEN=true` ve anahtarsız
açılış `app`'in başlangıcında reddedilir. IP başına saatlik yeni kayıt sınırı `WAITLIST_MAX_PER_IP_HOUR` (5).
İstemci adresi `FORWARDED_ALLOW_IPS` ve web'in `TRUSTED_PROXY_HOPS` ayarlarından gelir (giriş sınırıyla aynı).
Migration `0026` `waitlist_entry` tablosunu ve iki enum'u ekler.
`SUPPORT_EMAIL` (isteğe bağlı, `web` servisi; Görev 35) giriş ekranındaki "Parolanızı unuttuysanız ... adresine yazın"
satırının adresidir. Çalışma anında okunur (`NEXT_PUBLIC_` değil): değeri değiştirmek yeniden build değil, `web`'i
yeniden başlatmak ister. Boşsa (ya da geçerli bir adres değilse) satır adres vermeden "sizi davet eden kişiye ya da
yöneticinize yazın" der. Parola sıfırlama akışı yoktur; e-posta altyapısı gelene kadar parolayı yönetici elle sıfırlar.
`WEB_BASE_URL` (`app` servisi; Görev 36; ör. `https://glarus.siestai.com`, sonunda `/` ve yol olmadan; `COOKIE_SECURE` açıkken `https://` olmalı, yoksa uygulama açılmaz) dashboard'dan
açılan davet bağlantılarının başına konan sohbet adresidir: bağlantı `<WEB_BASE_URL>/davet/<token>` olur. Boşsa API
yalnız `/davet/<token>` yolunu döner ve dashboard yöneticiye "WEB_BASE_URL ayarlı değil" uyarısı gösterir (bağlantının
başına adresi elle eklemek gerekir). `INVITE_TTL_DAYS` (varsayılan `7`) bir davet bağlantısının geçerlilik süresidir.
Migration `0027` `user_invite` tablosunu ekler (ham token saklanmaz, yalnız SHA-256 özeti); geri alınırsa bağlantılar
kaybolur, hesaplar kalır. İlk yönetici hâlâ CLI ile açılır (`python -m app.users create --role admin`).
Son aktif yönetici dashboard'dan kapatılamaz (`409 last_admin`). Hiç aktif yönetici kalmışsa (ör. veritabanına elle
dokunulduysa) kurtarma yalnız CLI iledir: `app` konteynerinde `python -m app.users create --email EPOSTA --name "Ad Soyad" --role admin`
yeni bir yönetici açar (parola terminalde sorulur); kapatılmış bir hesabı açan komut yoktur, bu yüzden yeni hesap açılır.
Davet bağlantısındaki token `uvicorn.access` günlüğüne `/auth/invite/[redacted]` olarak yazılır.
`AGENT_SERVICE_KEY` app → agent, `KB_SERVICE_KEY` agent → app içindir;
aynı değerleri ilgili iki servise secret olarak verin, repoya yazmayın; en az 16 karakter olmalı, `change` ile başlayan yer tutucular app ve agent açılışında reddedilir.
Agent anahtarı en az 16 karakter ve gerçek rastgele değer olmalıdır.
Agent'ın portu dışarı açılmaz; app tek chat veri yazarıdır, agent checkpoint'leri
aynı Postgres'in `agent` şemasında kalır. Önce `alembic upgrade head` çalışır.
Web alan adı ve sağlayıcı anahtarları dağıtım ortamında tanımlanır.
`CHAT_BACKEND=fixture` eski bellek içi UI senaryolarını korur; kalıcı beta için agent
modu gerekir. Docker derlemesi CI'da kontrol edilir; yerel daemon yoksa gerçek
imaj çalıştırma doğrulanmış sayılmaz.

Chat SSE kilit bağlantıları normal app KB/auth havuzunu kullanmaz. Her app ve
agent sürecinde en çok dört etkin teslim vardır; kapasite doluyken 503 döner.
Toplam DB bütçesinde worker başına dört app kilit bağlantısı ve dört agent thread
kilit bağlantısı normal app/checkpoint havuzlarına ek olarak hesaba katılır.
Tarayıcı kopsa da kabul edilmiş teslim upstream zaman aşımına kadar tamamlanır;
istemci aynı `request_id` ile tekrar deneyebilir. Süreç çökmesi sonrası tüketimi
belirsiz makbuz 409 verir; otomatik ikinci graph yürütmesi yapılmaz.

## Test süreci: abonelik OAuth token'ı (görev 28)

Gerçek kullanıcıdan önce kaldırılır (`docs/decisions.md`, 2026-12-06).

- **Token:** kendi makinenizde `claude setup-token` çalıştırın; çıktı `sk-ant-oat` ile başlar.
- **Nereye:** Dokploy → proje `hukuk-yz` → compose servisi → **Environment** sekmesi:
  `CLAUDE_CODE_OAUTH_TOKEN_1=<token>`. İsteğe bağlı tavanlar: `CLAUDE_OAUTH_LIMIT_5H_1`,
  `CLAUDE_OAUTH_LIMIT_7D_1` (0 ile 1 arası; `.env.example`). Kaydedip yeniden deploy edin. Değişkeni
  yalnız `agent` servisi okur; ortak `env_file` yüzünden `app`, `worker` ve `migrate`
  kapsayıcılarının ortamında da bulunur. Numarasız `CLAUDE_CODE_OAUTH_TOKEN` okunmaz.
- **Kontrol:** agent açılış logunda `subscription OAuth mode with 1 key(s)` uyarısı; bir sorudan
  sonra düğüm satırlarında `"auth_modes": ["oauth"]`. Token loglara yazılmaz.
- **Kota:** abonelik kotası token sahibinin kendi Claude Code kullanımıyla ortaktır. Tavan dolunca
  ve `ANTHROPIC_API_KEY` boşsa chat hata döner (`reason: model_quota`), eval `quota_exhausted` ile
  durur.
- **Geri alma:** `CLAUDE_CODE_OAUTH_TOKEN_*` değişkenlerini silin, `ANTHROPIC_API_KEY` yazın,
  yeniden deploy edin.
