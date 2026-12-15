# Veri Modeli v0.2

Durum: v0.3, 2026-10-02 (v0.2: `decision` için `source_chamber`, `bam_region`; Alembic 0003. v0.3: `decision_verification` tablosu; Alembic 0004). Bu doküman Faz 1'in temelidir; şema buradan Alembic'e çevrilir.

## 1. İlkeler

1. **Kaynak türleri ayrı** (md. 28). Sekiz kategori, her biri kendi tablosu ve alanlarıyla. Ortak bir `source` üst tablosu kimlik, provenance ve lisans tutar. "Document + chunk" tarzı tek genel tablo doğruluk kaynağı **değildir**: atıf çözümleme için `4857 / madde 18 / 2019-03-01` gibi yapısal anahtar gerekir. `chunk` tablosu (§8) yalnızca tipli kayıtlardan türetilen, yeniden üretilebilir bir arama indeksidir.
2. **Bitemporal.** Her yayınlanan KB kaydı iki zaman ekseninde yaşar:
   - `valid_from / valid_to`: hukuken geçerlilik (madde ne zaman yürürlükteydi, genelge ne zaman değişti). md. 4.
   - `recorded_at / superseded_at`: bizim sisteme ne zaman girdi, ne zaman yenisiyle değiştirildi. Denetlenebilirlik: "bu cevabı verdiğimizde KB'de ne vardı" sorusu cevaplanabilir (md. 35).
   KB kaydı silinmez, `superseded_at` doldurulur. Bu kural kişisel veri için geçerli değildir: case belgeleri (F) ve memory crypto-shredding ile silinir (`architecture.md` §6.1, md. 31).
3. **Provenance zorunlu.** Her kayıt: hangi dosya (hash), hangi parser sürümü, hangi iş (job), kim onayladı, ne zaman.
4. **İnsan onayı olmadan yayın yok.** Durum makinesi aşağıda.
5. **Metin ve özet ayrı** (md. 20). Editoryal özet (Çalışma ve Toplum ÖZETİ) ayrı alan, ayrı lisans, atıf olarak kullanılmaz.
6. **Generic pipeline, tipli şema.** Pipeline aşamaları her kaynak türü için aynı arayüz; çıkardığı alanlar türe özel.

## 2. Kaynak kategorileri (md. 28)

| Kod | Kategori | Tablo | Örnek |
|---|---|---|---|
| A | Mevzuat | `statute`, `statute_article`, `statute_article_version` | 4857, 5510, yönetmelikler |
| B | Uluslararası / ILO | `treaty`, `treaty_article_version` | ILO 158, AİHS |
| C | Yargı kararları | `decision` | Yargıtay 9. HD, HGK, AYM, BAM, Danıştay |
| D | İdari düzenleme | `admin_act`, `admin_act_version` | SGK genelgesi, iç emri, talimat, görüş |
| D′ | Yönetmelik ve tebliğ (Görev 27b) | henüz tipli tablo yok: birim başına `extraction` (parser `documents`) | Yıllık Ücretli İzin Yönetmeliği, İşveren Uygulama Tebliği |
| D″ | Genel yazı (Görev 27b) | henüz tipli tablo yok: birim başına `extraction` (parser `documents`) | SGK genel yazıları |
| E | TİS ve protokoller | `collective_agreement`, `ca_article_version` | sektör/işyeri TİS |
| F | Somut olay belgeleri | `case_document` | kullanıcının yüklediği bordro, sözleşme (KVKK; org'a özel, KB'ye girmez) |
| G | Doktrin | `doctrine` | makale, kitap bölümü (lisans kontrolü) |
| H | Hesaplama araçları | `calc_method`, `calc_parameter_version` | asgari ücret tablosu, tavan/taban, formül sürümü |

F kategorisi KB'nin parçası değil; org/case scope'unda ayrı yaşar, `agent` onu `memory` + `app` üzerinden görür.

## 3. Ortak tablolar

### `source`
Her kaynak türü kaydının üst kimliği.

| alan | tip | not |
|---|---|---|
| id | uuid | |
| category | enum | A..H, DB etiketleri: `statute` / `treaty` / `decision` / `admin_act` / `collective_agreement` / `case_document` / `doctrine` / `calc`; Görev 27b (0024): `regulation` (yönetmelik, tebliğ), `general_letter` (genel yazı) |
| title | text | |
| official_ref | text | resmi künye (RG tarih/sayı, E/K no, genelge no) |
| source_rank | enum | `official_primary` / `official_secondary` / `editorial` / `academic` (md. 26) |
| license | enum | `public` / `licensed` / `internal_only` / `unknown` (md. 32) |
| origin_url | text? | |
| status | enum | bkz. durum makinesi |
| legal_status | enum | Görev 27b (0024): belgenin bütünü için `yururlukte` / `mulga` / `bilinmiyor`, varsayılan `bilinmiyor`. Yalnız dosya adındaki ya da belgenin başındaki açık ifadeden doldurulur (`hukuk_ingest.documents.status`: "MÜLGA", belgenin kendisi hakkında "yürürlükten kaldırılmıştır"); bir hükmün mülga notu ya da başka metni kaldıran madde sayılmaz, tarihlerden çıkarım yapılmaz. Sürüm değil, belge hakkında bir olgudur: yükleyici yeniden koşuda yerinde günceller. Okuma uçlarında ve arama sonuçlarında döner |
| created_at, updated_at | | |

### `ingest_job`, `ingest_file`, `extraction`
| tablo | alanlar |
|---|---|
| `ingest_job` | id, org_id, created_by, kind (`upload` / `crawl` / `bulk`), status, started_at, finished_at, stats jsonb |
| `ingest_file` | id, job_id, path, sha256, mime, detected_type, size, error? |
| `extraction` | id, file_id, source_id? (inceleme kuyruğu tipli kayıt oluşmadan kaynağı bulsun diye), parser_name, parser_version, extracted_at, fields jsonb, confidence jsonb, warnings jsonb, raw_text_ref |

`ingest_file.path` arşiv köküne göre **göreli** tutulur (karar yükleyicisi `source_path`'i olduğu gibi yazar, örn. `Yargi_Kararlari_Arsivi/...`; kök Drive kopyası `data/drive`). `app` orijinal PDF'i `ARCHIVE_ROOT` + `path` ile sunar (Görev 10a).

**Dosya onayı (Görev 13a).** `ingest_file.review_status` (`pending` / `approved`, NOT NULL) bir insanın dosyanın türünü ve künyesini onaylayıp onaylamadığını söyler; `approved_by` / `approved_at` kimin ne zaman onayladığıdır (`approved_by` NULL = sistem içe aktarması: 12c'den gelen satırlar ve 13'ten önceki yüklemeler `approved` sayılır). `suggestions` tespitin alan başına önerisidir (`{alan: {value, source: rule|llm|user, evidence}}`), `matches` önceki sürüm adayı ile benzer dosyalardır; ikisi de yalnız öneridir, asıl alanları (`doc_type`, `doc_date`, `official_ref`, `title`, ...) yalnız onay yazar. `title` belgenin başlığıdır (kanun adı, genelge konusu, karar için mahkeme + daire + E/K). **Onaylanmamış (`pending`) dosya hiçbir KB, arama ya da ajan akışında kaynak olarak kullanılmaz:** `ingest_file`'ı okuyacak her kod `review_status = 'approved'` süzer. Silinen yükleme `file_deletion` tablosunda iz bırakır (`file_id` FK'sızdır; `snapshot` satırın tamamıdır, md. 25 izi).

`extraction.fields` parser'ın çıkardığı ham alanlar; onaydan sonra tipli tabloya kopyalanır. Böylece parser değişince yeniden çıkarma eski onayı bozmaz.

### `review`
| alan | not |
|---|---|
| id, extraction_id | |
| reviewer_id | kim |
| decision | `approve` / `edit` / `reject` / `reopen` (onayı ya da reddi geri alıp yeniden incelemeye açma, Görev 10h; `reopen`'dan sonra kaynak `analyzed`, onaylı `decision` satırı `superseded_at` ile emekli) |
| edits jsonb | düzeltilen alanlar (fark) |
| note | |
| reviewed_at | |

### `app_user`, `user_session` (Görev 08)
| tablo | alanlar |
|---|---|
| `app_user` | id, email (benzersiz, küçük harfe normalize), display_name, role (`user_role`: `admin` / `reviewer` / `user`; `user` yalnız `/chat/*` kullanır, inceleme ve yönetim uçlarına erişemez), password_hash (argon2id), is_active, created_at, last_login_at?, terms_accepted_at?, terms_version? (ilk giriş onayı, Görev 32, Alembic 0025) |
| `user_session` | id, user_id → `app_user`, token_hash (SHA-256, benzersiz; ham token saklanmaz), created_at, expires_at, revoked_at?, last_seen_at? |

`review.reviewer_id` → `app_user.id` FK'si Görev 09'da (Alembic 0006) `NOT VALID` eklendi: yeni review satırları gerçek bir kullanıcıya bağlanmak zorunda; Görev 05'te CLI ile yazılmış eski satırlar (kullanıcısız UUID) doğrulanmaz. `VALIDATE CONSTRAINT` bu satırlarda başarısız olur. Oturum süresi sabittir (`SESSION_TTL_HOURS`, varsayılan 12), kullanımla uzamaz.

### `waitlist_entry` (Görev 34, Alembic 0026)
| tablo | alanlar |
|---|---|
| `waitlist_entry` | id, full_name, email (benzersiz, küçük harfe normalize), profession (`waitlist_profession`: `mali_musavir` / `ik_uzmani` / `avukat` / `diger`), city, consent_version (kabul edilen aydınlatma sürümü, `TERMS_VERSION`), consented_at, created_at, ip_hash? (IP'nin `WAITLIST_IP_SECRET` ile HMAC-SHA256'sı; düz IP saklanmaz), status (`waitlist_status`: `new` / `invited` / `declined`, varsayılan `new`) |

Davetli kapalı betanın bekleme listesi; kayıt değildir. İndeksler `(ip_hash, created_at)` (IP başına saatlik sınır: son bir saatteki satırlar sayılır, sayım ve ekleme hash başına `pg_advisory_xact_lock` altında) ve `(created_at)` (yönetici listesi). Aynı e-posta ikinci kez gelirse satır eklenmez (`ON CONFLICT DO NOTHING`), yanıt aynıdır. `ip_hash` API'den dönmez.

### `user_invite` (Görev 36, Alembic 0027)
| tablo | alanlar |
|---|---|
| `user_invite` | id, user_id (FK `app_user`), token_hash (SHA-256 hex, benzersiz; ham token saklanmaz), created_by (FK `app_user`, daveti açan yönetici), created_at, expires_at (`INVITE_TTL_DAYS`), used_at?, revoked_at?, failed_attempts (varsayılan 0) |

Yönetici dashboard'dan hesabı açar, kişi bağlantıyla parolasını belirler. Davetli hesap `app_user` satırıdır; parolası `!invited` (argon2 özeti değil, hiçbir parola doğrulanmaz). Davet durumu sütun değil türetilen değerdir: kullanılmış bağlantı varsa `accepted`; parola hâlâ `!invited` ise açık bağlantı (kullanılmamış, iptal edilmemiş, süresi dolmamış) `pending`, yoksa `expired`; diğer hesaplar `none`. Bir bağlantı tek koşullu `UPDATE` ile kapanır (eşzamanlı iki gönderimde biri kazanır); 10 reddedilen parola, yeni bağlantı üretimi ve hesabın devre dışı bırakılması bağlantıyı iptal eder (`revoked_at`). İndeksler: `token_hash` benzersiz, `user_id`.

### `login_attempt` (Görev 10a)
| tablo | alanlar |
|---|---|
| `login_attempt` | id, email (normalize; kullanıcı var olmayabilir), ip?, succeeded, attempted_at |

`POST /auth/login` her çağrıda bir satır yazar; sınır son `LOGIN_WINDOW_MINUTES` içindeki başarısız satırları sayar (e-posta başına `LOGIN_MAX_FAILS_PER_EMAIL`, IP başına `LOGIN_MAX_FAILS_PER_IP`). İndeksler `(email, attempted_at)`, `(ip, attempted_at)` ve temizlik için `(attempted_at)`. 30 günden eski satırlar `python -m app.users prune-login-attempts` ile silinir. Kalıcı tablo, çünkü `app` birden çok kopya çalışabilir. Aynı e-posta için denemeler `pg_advisory_xact_lock(hashtext(lower(email)))` ile sıraya girer (sayımdan satırın commit'ine kadar), eşzamanlı yanlış parolalar sınırı aşamaz.

Bilinen sınırlar:
- IPv6 adresi tam adres olarak sayılır; aynı /64 içindeki adresler ayrı sayaç alır.
- Yayın reddi (`ValueError`) `validation_error` ve boş `fields` döner; arayüz genel bir mesaj gösterir.

### `provenance` (her tipli kayıtta gömülü alanlar)
`source_id, extraction_id, review_id, recorded_at, superseded_at, recorded_by`

## 4. Durum makinesi

```
draft ──analiz──▶ analyzed ──onay──▶ approved ──yayın──▶ published ──▶ withdrawn
   │                 │                                        │
   └── failed        └── rejected                             └── superseded (yeni sürüm geldi)
```

- `draft`: dosya alındı, kuyrukta.
- `analyzed`: parser çalıştı, `extraction` var, inceleme bekliyor.
- `approved`: insan onayladı (düzeltmeler `review.edits`'te). Henüz aramada görünmez.
- `published`: tipli tabloya yazıldı, embedding + tsvector üretildi, atıf çözümlemeye açık.
- `superseded`: aynı kaynağın yeni sürümü yayınlandı; eski kayıt `superseded_at` ile kalır, tarih sorgularında hâlâ bulunur.
- `withdrawn`: hata/telif nedeniyle çekildi; aramada yok, loglarda var.

Toplu yüklemede (6.342 karar) onay tek tek olmaz: inceleme ekranı güven skoruna göre sıralar, yüksek güvenlileri toplu onaylama izni verir, düşük güvenlileri tek tek gösterir. Eşikler konfigüre edilir; ilk değer parser QA raporundan gelir.

## 5. Tipli tablolar

### 5.1 Mevzuat (A)

**`statute`**: id, source_id, number (4857), kind (`kanun` / `khk` / `yonetmelik` / `tuzuk` / `teblig`), short_name (İşK), full_title, rg_date, rg_number, repealed_at?

**`statute_article`**: id, statute_id, article_no (text: "18", "Ek 2", "Geçici 4"), ordinal (sıralama için)

**`statute_article_version`** (bitemporal çekirdek):

| alan | not |
|---|---|
| id | |
| article_id | |
| text | madde metni, o sürüm |
| heading | kenar başlığı |
| valid_from | yürürlük başlangıcı |
| valid_to | null = hâlâ yürürlükte; CHECK `valid_from < valid_to` (yarı açık aralık `[from, to)`) |
| amending_ref | değiştiren kanunların etiketi: `6552 (10/9/2014), 7036 (12/10/2017)` (kanun no + kabul tarihi; yoksa null). Notların kendisi `evidence.amendments`'ta |
| change_kind | `original` / `amended` / `repealed` / `added` |
| evidence jsonb | sürümü neyin tarihlediği (Görev 11b, migration 0008): `basis` (`act` / `exception` / `fallback`), `snapshots`, `snapshot_dates`, `amendments` (`{law, date, kind, scope}` listesi) |
| confidence | 11a bandı: `high` / `medium` / `low` (CHECK); null = statute hattından gelmeyen satır |
| warnings jsonb | sürümün 11a uyarıları (`exception_effective`, `yururluk_unknown`, ...) |
| footnotes jsonb | maddenin dipnotları (metne karışmaz, sürümle birlikte saklanır) |
| provenance alanları | |

Enum etiketleri DB'de ASCII ve `snake_case` (`yonetmelik`, `genel_yazi`); Türkçe karşılığı yalnızca arayüzde gösterilir.

Sorgu: `4857 m.18, 2019-03-01` → `article_version WHERE valid_from <= date AND (valid_to IS NULL OR valid_to > date)`. Tek satır dönmeli; birden fazla dönerse veri hatası, QA'da yakalanır.

**Yükleme ve inceleme birimi (Görev 11b).** `python -m app.loaders.statutes` her snapshot dosyasını `ingest_file`, her kanunu bir `source` (`statute`, `official_secondary`, `public`), her **madde çizelgesini** bir `extraction` yapar (`parser_name = statutes`; `fields` = çizelge: `versions`, `gaps`, `latest_snapshot_date`, ... + `statute_number`, `statute` başlığı, `snapshot_sha256`; `confidence = {band, reasons}`). İnceleme birimi maddedir. Karar kuyruğu bunları görmez (`parser_name = decisions` ve `decision` kategorisi). Madde onayı = `review` satırı + `kb.publish_statute_article`; `source` ilk yayımlanan maddeyle `analyzed` → `approved` olur, sonraki maddelerde değişmez; maddenin yayımlı olması canlı (`superseded_at IS NULL`) sürüm satırlarının varlığıdır, hepsi aynı `extraction_id`'yi taşır. Aynı extraction'ı yeniden yayımlamak işlemsizdir; aynı maddenin daha yeni extraction'ı yayımlanınca eski satırlar `superseded_at` alır (silinmez, EXCLUDE yalnız canlıları kapsar). Sürümü olmayan çizelge yayımlanmaz.

**`gap` (boşluk) satır değildir.** Metni elde olmayan aralık (`before_earliest_snapshot`, `multi_amendment_in_window`, ...) için `statute_article_version` satırı yazılmaz; çizelgedeki `gaps` (`{from, to, reason, known_amendments}`) yayımlı extraction'ın `fields`'ında kalır. `from = null`: kanunun kendi yürürlüğünden beri belirsiz.

**`kb.article_as_of(statute_no, article_no, as_of)`** (API: `GET /statutes/{number}/articles/{article_no}?as_of=YYYY-MM-DD`, giriş yapmış herkes) `hukuk_ingest.statutes.timeline.as_of` ile aynı sonucu verir: önce canlı sürümler (`valid_from <= as_of < valid_to`), bulunamazsa yayımlı extraction'ın `gaps`'ı, o da yoksa `not_in_force`.

| `status` | anlamı | alanlar |
|---|---|---|
| `found` | o tarihte yürürlükte metin | `version`, `confidence` (sürümün bandı; `low` ise tüketici gizlemez), `latest_snapshot_date`, `stale` |
| `gap` | bu aralık için metin elde yok | `gap` (`from`, `to`, `reason`, `known_amendments`), `latest_snapshot_date`, `stale`; **metin yok, `version` yok** (md. 25: `gap` atıf olamaz) |
| `not_in_force` | madde o tarihte yok (henüz eklenmemiş) ya da mülga | `latest_snapshot_date`, `stale`; mülgada ayrıca `reason: repealed` ve kalıntı metin `version` içinde |
| `unknown_article` | yayımlı veri yok | `reason: not_published` (madde bilinmiyor ya da henüz onaylanmadı; yalnız yayımlanmış veri sayılır) |

`stale = as_of > latest_snapshot_date`: son snapshot'tan sonra değişiklik olmuş olabilir, durum `found` kalır, ürün "metin <tarih> itibarıyla" der. `article_no` kanonik biçimdedir (`18`, `Ek 2`, `Geçici 4`); API ASCII takma adları da kabul eder (`ek-2`, `gecici-4`). Bilinmeyen kanun `statute_not_found` (404), geçersiz tarih `invalid_date` (422).

`Eskiler/` klasörü: aynı kanunun eski tam metinleri. Pipeline iki sürümü madde düzeyinde diff'ler, farklı maddeler için yeni `article_version` önerir; `valid_from` tarihi RG'den veya değişiklik kanunundan çıkarılır, bulunamazsa inceleme ekranında sorulur. **Burası Faz 1'in en zor işi**; önce 4857 ve 5510 ile başlanır.

### 5.2 Yargı kararları (C)

**`decision`**:

| alan | not |
|---|---|
| id, source_id | |
| court | enum: `aym` / `yargitay` / `danistay` / `bam` / `bim` / `ilk_derece` / `aihm` / `abad` / `foreign` |
| court_level | enum: `aym` / `ibk` / `hgk_iddk` / `daire` / `bam_bim` / `ilk_derece` / `international` (md. 15-16 otorite sırası) |
| chamber | Parser'ın ürettiği biçimler: Yargıtay `n. HD` / `n. CD`, Danıştay ve BİM `n. D`, BAM `n. HD` (+ `bam_region`). NOT NULL DEFAULT `''` (HGK, İBK, AYM gibi dairesiz kararlar boş string; unique indeks NULL'larda çakışmayı kaçırmasın diye) |
| source_chamber | HGK esası `YYYY/D-N` yazılır; `D` (kararın geldiği daire) burada tutulur, `esas_no` karararama biçimi `YYYY/N` kalır. Uygulanmıyorsa `''`; NOT NULL DEFAULT `''` |
| bam_region | BAM / BİM bölgesi ("İstanbul", "Ankara"...). Diğer mahkemelerde `''`; NOT NULL DEFAULT `''`. İki bölgede aynı daire ve aynı E/K bulunabildiği için canlı kayıt unique indeksine girer: `(court, bam_region, chamber, esas_no, karar_no)` WHERE `superseded_at IS NULL` |
| decision_kind | AYM için: `norm_denetimi` / `iptal` / `bireysel_basvuru` / `red`; diğerleri: `karar` / `ibk` (md. 17) |
| esas_no, karar_no | "2017/16188" |
| decision_date | |
| event_date_hint | metinden çıkarılan olay tarihi (varsa; md. 4 için) |
| jurisdiction | `adli` / `idari` |
| related_articles | jsonb: `[{statute: 4857, label: "4857 SK", articles: ["18","19","20","21"], raw: "..."}]` (parser çıktısı; `statute` tanınmayan kanunda null) |
| keywords | text[] |
| outcome | ASCII snake_case etiketler (ASCII enum kuralı): `bozma`, `onama`, `duzelterek_onama`, `kabul`, `red`, `ihlal`, `ihlal_yok`. Serbest metin kalır; parser `kismen_bozma` üretmez, o yüzden listede yok. Parser şu an "düzelterek onama" yazar; `duzelterek_onama` normalizasyonu yükleme sırasında yapılır |
| domain | enum `decision_domain` (Alembic 0022, Görev 25b): `sosyal_guvenlik` / `is_hukuku` / `karma` / `bilinmiyor`; NOT NULL DEFAULT `bilinmiyor`. Türetilmiş alan (kural `app/decision_domain.py`): önce atıf yapılan kanun (sosyal güvenlik: 5510, 506, 1479, 2925, 2926, 4447, 5502; iş hukuku: 4857, 1475, 6356, 7036, 2821, 2822, 5521; ikisi birden `karma`), yoksa yalnız Yargıtay dairesi için daire (10. ve 21. HD sosyal güvenlik; 9., 22. ve 7. HD iş hukuku), yoksa `bilinmiyor` (HGK, İBK, AYM, BAM/BİM, Danıştay, yabancı mahkeme dahil). Onayda hesaplanır; eski satırlar `python -m app.loaders.decision_domain [--dry-run]` ile doldurulur. Bu doldurma, yayınlanmış KB satırlarında izin verilen tek yerinde güncellemedir: türetilmiş sütundur (`tsv` gibi); inceleme durumu ve onay değişmez |
| full_text | |
| editorial_summary | Çalışma ve Toplum ÖZETİ; ayrı lisans; **atıf kaynağı değil**; yalnızca arama sinyali olarak gömülür (§8) |
| text_completeness | `full` / `excerpt` / `summary_only` |
| verification | `unverified` / `verified_official` (karararama, E/K eşleşti) / `verified_uyap` / `mismatch` (bulundu ama alanlar farklı) / `not_in_source` (resmi kaynakta yok; 2009 öncesi tipik) |
| verification_source, verification_ref, verified_at | `karararama_yargitay` / `uyap_emsal` / `aym_kbb` / `karararama_danistay`; resmî belge kimliği (BİGM `getDokuman?id=`, AYM UUID); son teyit zamanı (UTC). Özeti `decision_verification`'ın son başarılı satırıdır. Yalnızca teyit kodu (`app.verification`) yazar ve `source.source_rank` değerini `verified_*`'ta `official_primary`'ye çıkarır (md. 26) |
| journal_issue, journal_page | provenance ek |
| tsv (tsvector) | kayıt düzeyinde tam metin arama; vektör arama `chunk` tablosunda (§8) |

**`decision_verification`** (Alembic 0004, Görev 06): resmî kaynakta yapılan kontroller.

| alan | not |
|---|---|
| id, decision_id | |
| attempted_at, last_checked_at | aynı sonuç tekrarlanırsa yeni satır yazılmaz, `last_checked_at` güncellenir |
| source | `decision.verification_source` değerleri |
| outcome | `verified_official` / `verified_uyap` / `mismatch` / `not_in_source` / `error` (CHECK; `error` yalnızca bu tabloda, başarısız deneme) |
| official_ref, official_url | resmî belge kimliği ve bağlantısı |
| matched jsonb | alan bazında `match` / `fuzzy` / `mismatch` / `absent` ve sitedeki daire, E/K, tarih; `fuzzy`, `ambiguous`, `skipped` anahtarları |
| official_text_sha256 | resmî metnin özeti; metin DB'de tutulmaz, ham yanıt `data/official/<kaynak>/<ref>.json` altında (gitignored) |
| error | başarısız denemenin sınıf adı |

Parser'a özgü alanlar (`layout`, `journal_year`, `journal_no`, `missing`, `warnings`, `parser_version`, `sha256`, `source_path`) `decision` kolonu **değildir**; `extraction.fields` / `extraction.warnings` / `ingest_file` içinde yaşar, çünkü kararı değil çıkarma koşusunu tanımlarlar ve yeniden parse onaylı bir kaydı yeniden yazmamalıdır.

### 5.3 İdari düzenleme (D)

**`admin_act`**: id, source_id, issuer (`sgk` / `csgb` / `hazine` / ...), kind (`genelge` / `teblig` / `genel_yazi` / `gorus` / `talimat`), number ("2018/38"), subject

**`admin_act_version`**: id, act_id, text, valid_from, valid_to, superseded_by_ref, provenance. Genelgeler sık değişir ve birbirini açıkça yürürlükten kaldırır; `superseded_by_ref` zinciri burada tutulur.

**Görev 27b, onay yolu olmayan birimler.** `hukuk-ingest documents` yönetmelik, tebliğ ve genel yazıyı birim başına bir `extraction` olarak yazar (parser `documents`, `fields`: `doc_key`, `unit`, `heading`, `text`, `document` {kind, label, date, RG tarih / sayı, sayı, konu}, `file_sha256`, `content_hash`); belge bir `source`'tur (`regulation` / `general_letter`). Genelge, iç emri ve talimat `admin_acts` parser'ıyla aynı biçimde yazılır (künye "2020/20 m.2.3", pencere "2011/13 b.4"). Birim üç yoldan birinden gelir: madde (`m.N`; aynı numaranın ikincisi `m.N-2`; ilk maddenin üstünde başlık bloğundan uzun metin `Giriş`), numaralı başlık (numarası), pencere (`b.N`); 15 bin karakteri aşan birim parçalara bölünür (`m.4/2`). Bir anahtar tek dosyanındır: veritabanında başka bir dosyanın (başka sha256 ve yol) tuttuğu anahtarı taşıyan belge yazılmaz, hata olarak raporlanır; aynı dosyanın yeni sürümü (aynı yol) yeni yüklemedir. Okumada yazılan birim önce birebir aranır ("4" başlığı varsa "4", yoksa "m.4"). Okunabilirlik genelge bölümüyle aynı kuraldır (en yeni yükleme, birimin en yeni extraction'ı, `low` değil, reddedilmemiş; `app.admin_acts.newest_load_ids`). Okuma: `GET /documents/{key}/units[/{unit}?as_of=]`. Tarih: belgenin tarihi (yönetmelikte RG, genel yazıda yazı tarihi) `valid_from`; bilinmiyorsa null ve `as_of` süzgecinden geçer.

### 5.4 Uluslararası (B), TİS (E), Doktrin (G), Hesap (H)

Faz 1'de şema tanımlanır, veri girmez (elde yok). Hepsi aynı kalıp: üst kayıt + `*_version` (bitemporal). `calc_parameter_version` örnek: `(param: asgari_ucret_brut, value, valid_from, valid_to, source_ref)`; hesap motoru parametreyi tarihle çeker.

## 6. Atıf çözümleme

`GET /citation/resolve?ref=<string>&date=<YYYY-MM-DD>`

1. `packages/citation` ref'i ayrıştırır: `"4857 S. İşK/18-21"`, `"4857 m.18"`, `"İşK 18"`, `"Yargıtay 9. HD 2017/16188 E., 2018/1234 K."`, `"AYM 2015/58 E."`, `"2018/38 sayılı Genelge"`.
2. Türüne göre tabloya gider; mevzuat için `date` ile sürüm seçer.
3. Döner: `{status: verified|not_in_kb|ambiguous, record_id, category, display, valid_from, valid_to, url}`. `not_in_kb` için resmi kaynaklarda arama ve `external` / `not_found` ayrımı atıf kapısında yapılır (`architecture.md` §5.1).
4. `ambiguous` (birden fazla eşleşme) inceleme kuyruğuna düşer; veri hatası sinyali.

Parser'ın karar metinlerinden çıkardığı `related_articles` da aynı çözümleyiciden geçer; çözümlenemeyen referanslar QA raporunda listelenir.

## 7. Arama

`GET /kb/search?q=…&category=C&court_level=…&date_from=…&as_of=…`

- Hibrit: tsvector (Türkçe config + unaccent) + pgvector; RRF ile birleştirme.
- `as_of` verilirse bitemporal filtre (o tarihte geçerli olan sürümler).
- Kategori zorunlu değil ama sonuçlar kategori etiketli döner; agent her adımda kendi kategorisini ister (adım 8 mevzuat, adım 17 AYM, adım 20 daire...).
- Sıralamada `court_level` ve `source_rank` ağırlık (md. 18, 26).
- `domain=sosyal_guvenlik|is_hukuku|karma|bilinmiyor` (Görev 25b) yalnız karar chunk'larına uygulanır; `karma`, `bilinmiyor` ve henüz doldurulmamış (null) kararlar her filtrede döner, diğer kategoriler etkilenmez. Filtre `chunk.domain` üzerindedir: onaylanmamış kararın chunk'ı `decision` satırına değil extraction'a bağlıdır, join onları kaçırırdı. İndeks yok (karar payının büyük kısmı geçer; vektör aramada filtre HNSW taramasından sonra işler).
- `as_of`: tarihi bilinmeyen (null `valid_from`) karar dışı chunk her tarihte geçer (Görev 27b). Sonuç `legal_status` (kaynağın), yönetmelik / tebliğ / genel yazı / genelge biriminde `file_sha256` ve `unit` ("m.4", "b.2") taşır.
- `group_by_category=true` (Görev 25b, md. 28: kaynak türleri ayrı aranır): `statute`, `regulation`, `admin_act`, `general_letter`, `decision` (Görev 27c; `hukuk_models.KB_GROUP_CATEGORIES`, K10 sırası, kararlar sonda) her biri kendi filtresiyle ayrı aranır (tam metin + vektör, ağırlıklı RRF 1:3, tür başına 200 aday), cevapta `groups[tür]` listeleri ve tür başına `limit_statute` / `limit_regulation` / `limit_admin_act` / `limit_general_letter` / `limit_decision` kotası (varsayılan 4 / 2 / 3 / 2 / 3; 0 türü atlar; `category` verilirse yalnız o türler). Yeni bir belge türü kendi listesi ve kotasıyla eklenir, başka türün listesine girmez. Belge birimi ve genelge bölümü isabeti `kind` (yonetmelik, teblig, genel_yazi, genelge, ic_emri, talimat) ve `legal_status` taşır. Her liste künye başına tek sonuç verir: aynı `(category, ref)`'in sürümleri ve chunk'ları en iyi chunk'ta birleşir. `results`, listelerin art arda dizilişidir. Bayrak yoksa tek liste ve cevap değişmez (`groups` null).

## 8. Embedding

Kayıt başına tek embedding yetmez: uzun kararlarda birden fazla konu tek vektörde ortalanır, modelin token sınırı aşılır ve md. 20'nin istediği birebir alıntı için paragraf düzeyinde konum gerekir. Vektör arama bu yüzden ayrı bir `chunk` tablosunda yapılır.

**`chunk`**:

| alan | not |
|---|---|
| id | |
| source_id | FK `source` (CASCADE); her chunk kaynağına bağlı, arama `source.status` ile süzer |
| category | A..H; sonuçlar kategori etiketli döner (md. 28) |
| parent_kind, parent_id | ebeveyn kayıt (`decision`, `statute_article`, `admin_act`...) veya henüz onaylanmamış kayıt için `extraction`. Sonucun inceleme durumu `parent_kind`'dan çıkar: `decision` / `statute_article` onaylı, `extraction` analiz edilmiş; okunabilirlik `band` / `searchable`'da |
| version_id | sürümlü kayıtlarda ilgili `*_version`; `as_of` filtresi chunk düzeyinde çalışır |
| valid_from, valid_to | mevzuat sürümünün geçerlilik aralığı (`as_of` filtresi) |
| court_level, doc_date | kararlarda mahkeme seviyesi ve karar tarihi (`court_level`, `as_of`, `date_from`/`date_to` filtreleri) |
| title, ref | sonuç satırı: başlık ve künye |
| kind | `body` / `editorial_summary` |
| license | ebeveynden kopya; `internal_only` chunk metni kullanıcıya veya LLM'e gitmez |
| ordinal, char_start, char_end | ebeveyn metindeki konum; nokta atıf ve alıntı doğrulaması için |
| header | embedding'e giren künye: `Yargıtay 9. HD · 2018-03-12 · 4857/17,32 · Kıdem tazminatı`. Gösterilmez |
| text | |
| text_hash | header + text'in sha256'sı (gömme girdisi); değişmeyen chunk yeniden gömülmez |
| embedding (vector), embedding_model | model değişince yalnızca bu tablo yeniden üretilir |
| tsv (tsvector) | |
| band | `confidence_band` enum (`high` / `medium` / `low`), Görev 27a: chunk'ın extraction'ı incelemeyi bekleyen kayıtsa (kararın en yeni extraction'ı; madde için en yeni, yayında ve reddedilmiş olmayan; genelge bölümü için en yeni yüklemenin en yeni, `low` olmayan ve reddedilmemiş extraction'ı) onun bandı, değilse null; onaylı ebeveynde null. Her yazma yolu (`chunk_index` senkronları, karar / genelge / rescore yükleyicileri) aynı işlemde `app.searchable.refresh_bands` ile günceller; `python -m app.loaders.chunks --check-searchable [--fix]` referans mantıkla karşılaştırır |
| searchable | üretilmiş (`GENERATED ... STORED`): `parent_kind IN ('decision', 'statute_article') OR band IS NOT NULL`. Arama filtresi: `searchable AND (band IS NULL OR band = ANY(:test_bantları))` |

**İndeksler:** `ix_chunk_embedding_searchable` kısmi HNSW (`vector_cosine_ops`, `m = 16`, `ef_construction = 64`, `WHERE searchable AND embedding IS NOT NULL`; Görev 27a, migration 0023 tüm tablo üzerindeki `ix_chunk_embedding`'in yerine). Vektör sorgusu bu koşulu tekrarlar ve en yakın N'yi yalnız uzaklığa göre seçip `(uzaklık, id)` ile dışarıda sıralar; böylece planlayıcı kararlarda indeksi kullanır, küçük türlerde (kanun, genelge) kesin taramayı seçer. `ix_chunk_tsv` GIN, `ix_chunk_source_id`, `ix_chunk_version_id`. `chunk` yeniden üretilebilir bir indekstir, doğruluk kaynağı değildir (migration 0014 tabloyu boşaltıp sütunları ekler).

**Bölme kuralları:**

- **Mevzuat:** madde sürümü tek chunk; çok uzun maddeler fıkra bazlı. Yeni sürüm yeni chunk'lar üretir, eskiler sürümüne bağlı kalır.
- **Karar:** bölüm başlıkları varsa (yeni şablon `I. DAVA … V. GEREKÇE … VI. KARAR`) bölüm bazlı, uzun bölümler paragraf bazlı. Başlık yoksa paragraf veya ~300–500 token pencere, hafif örtüşmeli. ≤ ~500 kelimelik karar tek chunk. Not: arşivdeki 6.334 kararın yalnızca 431'inde `GEREKÇE` başlığı var (çoğu 76–90. sayılar); 2. düzende gövde `DAVA:` ile `SONUÇ:` arasında başlıksız akar. Arşiv boyutu: medyan 959, p90 2.400, maks. 14.902 kelime; toplam ~7,9 M kelime.
- **Genelge:** madde/bölüm bazlı.
- **Editoryal özet:** ayrı chunk, `kind = editorial_summary`, `license = internal_only`. Yalnızca arama sinyalidir: eşleşirse kayıt bulunur ama gösterilen ve LLM'e giden metin kararın kendi `body` chunk'larıdır. İzin gelirse `license` güncellenir, yeniden gömme gerekmez.

**Arama davranışı:**

- Arama chunk üzerinde yapılır, sonuç kayda göre gruplanır (kayıt skoru = en iyi chunk skoru); arama sonucu chunk değil kayıt döner, eşleşen chunk'lar konumlarıyla birlikte gelir.
- Model seçimi Faz 1 sonunda eval ile (çok dilli, Türkçe hukuk metni).

## 9. Memory servisiyle ilişki

`memory` aynı bitemporal kalıbı kullanır ama KB'den ayrı şemada: `(scope_type, scope_id, key, value jsonb, valid_from, valid_to, recorded_at, superseded_at, source)`. Hukuk dosyası bağlamı (statü, kritik tarihler, "işçi 30+ işyerinde çalışıyor" gibi doğrulanmış olgular) buraya yazılır; `agent` adım 3-6'da buradan okur. KB kurumsal ve paylaşımlı, memory org/kullanıcı/dosya özel. İkisi birbirine FK vermez.

Memory'deki `value` case anahtarıyla şifreli tutulur. `forget` ve case silme bitemporal geçmişi de kapsar ve crypto-shredding ile yapılır (`architecture.md` §6.1). KB'nin "silinmez" kuralı memory'ye uygulanmaz.

## 10. Faz 1 kapsamı (bu modelden)

1. Alembic: `source`, `ingest_*`, `extraction`, `review`, `statute*`, `decision`, `admin_act*`, `chunk`. Diğer kategoriler boş tablo olarak.
2. Parser: karar (4 düzen), kanun madde bölme, genelge. `.udf` ve e-imzalı PDF için çıkarma stratejisi ayrı iş.
3. 6.342 karar toplu yükleme + QA raporu + inceleme ekranı.
4. 4857 ve 5510 madde düzeyi, `Eskiler/` ile ilk sürüm denemesi.
5. `/citation/resolve` ve `/kb/search`.

## 11. Açık sorular

- ~~Karar `verification`: otomatik mümkün mü?~~ Evet; Yargıtay, BAM (Emsal), AYM, Danıştay için adaptörler Görev 06'da (`decision_verification`). Açık: 2009 öncesi kararlar (`not_in_source`) kullanıcıya gösterilsin mi; BAM/AYM/Danıştay teyit kaynağı; toplu sorgu izni.
- `valid_from` çıkarımı başarısız olduğunda varsayılan davranış: inceleme ekranına düşsün (öneri) / RG tarihini kullan.
- Çalışma ve Toplum özetleri `internal_only` kalırsa inceleme ekranında gösterilsin mi? (Faydalı, ama kullanıcıya gitmemeli.)
- Çok kiracılı KB: org'a özel kaynak (kendi TİS'i) ortak KB'ye mi, org scope'una mı? Öneri: `source.org_id` nullable; null = ortak.

## Chat kalıcılığı (Görev 18, md. 25, 31)

Migration 0016: `chat_conversation` kullanıcıya aittir; `chat_turn` sözleşmedeki
Turn JSONB verisini, modu, trace_id ve süreyi saklar. Model/token/maliyet alanları
terminal `done.usage` alanından alınır; sağlayıcı metrikleri gelmediğinde NULL kalır; sıfır maliyet uydurulmaz.
`chat_feedback` tur ve kullanıcı FK'leriyle yorum, düzeltme, tür ve puanı saklar.
Admin tüm konuşmaları okuyabilir ama yalnız konuşma sahibi mesaj gönderebilir; diğer roller yalnız kendi konuşmalarını görür.
Yeni metin soruları UTC gününde kullanıcı başına sayılır; PostgreSQL kilidi eşzamanlı
kota kontrolünü serileştirir. Netleştirme cevapları yeni soru sayılmaz.

### Chat teslim kaydı (0017; Görev 18)

`chat_conversation.delivery` nullable JSONB'dir. Son teslimin `body` alanı
`MessageRequest` (kalıcı UUID `request_id` dahil), `status` alanı `pending` veya
`completed`, tamamlandığında `events` alanı kaydedilmiş assistant sonucu ile
terminal olaydır. Kullanıcı turu ve kota rezervasyonu aynı transaction'da bu
kayıtla commit edilir; yeniden teslim aynı turu kullanır. API assistant sonucu olmayan
isteği `pending_request` ile sahibine/admin'e döndürür; tamamlanmış ajan hatası
yeniden yürütülmez, aynı hata makbuzu sunulur. Ajan, kendi checkpoint
şemasında ayrı `delivery:<thread>:<request>` makbuzunu `started`/`completed` ve
olaylarıyla tutar. `started` durumundaki belirsiz süreç kaybı tekrar graph
çalıştırmaz; tamamlanmış makbuz yeniden sunulur. Bunlar kişisel konuşma
verileridir, yayımlanmış KB sürümleri değildir.

### Chat turu `request_id` (0018; Görev 18)

`chat_turn.request_id` nullable UUID'dir: istemcinin teslim kimliği (idempotency anahtarı).
Tur kimliği sunucuda üretilir; `(conversation_id, request_id)` kısmi benzersiz indekstir,
böylece başka kullanıcının aynı `request_id` değeri çakışmaz ve varlığı sızmaz.

## Dergi taraması (0019; Görev 20)

`journal_scan`, haftalık taramanın her koşusudur: `id`, `job_id` (FK `ingest_job`, kind `crawl`),
`trigger` (`schedule` / `manual`), `started_at`, `finished_at`, `status` (`running` /
`completed` / `completed_with_errors` / `failed`; CHECK), `new_issues` int[], sayaçlar
(`discovered`, `downloaded`, `duplicates`, `queued`, `errors`) ve `report` JSONB (sayı bazında
sitedeki karar sayısı, PDF bağlantısı, indirilen, mükerrer, kuyruğa alınan, mükerrer adayı,
hata listesi `{url, reason}`; sayı dışı hata için `failure`). **Sayaçlar yalnız burada tutulur;**
tarama işinin `ingest_job.stats` alanı boş kalır (`status` / `finished_at` işin kendisinde).

Taramadan gelen karar: `ingest_job.kind = crawl`, `created_by` NULL; `ingest_file.origin_url`
PDF adresi, `uploaded_by` NULL, `uploaded_at` indirme zamanı,
`scan_result.journal = {issue_no, post_id, page_url, pdf_url}`, dosya depoda
(`storage_key`, metin `text/<sha256>.txt`). "Otomatik taramadan geldi" bilgisi ayrı bir bayrak
değil, işin türünden türetilir (`origin`: `journal_scan` / `upload` / `archive`).

### Chat sabitleme ve başlık (0020; Görev 22)

`chat_conversation.pinned_at` nullable timestamptz'dir; doluysa konuşma sahibinin listesinde
sabittir. Kullanıcı başına en fazla 3 sabit konuşma API'de denetlenir (kullanıcı satırı kilidiyle
serileştirilir). Migration 48 karakterden uzun başlıkları kelime sınırında kısaltır; bu veri adımı
geri alınamaz, `downgrade()` yalnız sütunu düşürür.
