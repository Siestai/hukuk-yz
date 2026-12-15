# Görev 32: ilk giriş onayı, kişisel veri uyarısı ve metin sayfaları (kapalı beta)

Durum: spec (2026-12-15). Sahip: Claude Code. Onay: Orhan.
Bağlam: `docs/tasks/31-daily-quota.md`, `docs/decisions.md` 2026-12-15 kaydı; açılış planı madde 3 ve metin taslağı `hukuk-metinleri/v1-taslak.md` (repo dışı); UI/marka review'u G-2 ve 4.1 / 4.4 (repo dışı, `analiz/2026-12-15-ui-marka-review.md`).
Skill'ler: `task-pr-hygiene`, `db-migration`, `frontend-ui`.

## Hedef

Davetli bir kullanıcı ilk girişte Kullanım Şartları'nı kabul eder, Aydınlatma Metni'ni okuduğunu işaretler ve sorumluluk reddini görür; kabul tarihi ve metin sürümü veritabanında durur. Her yazım kutusunun altında kişisel veri uyarısı kalıcı olarak görünür. Metinler `/kvkk` ve `/kullanim-sartlari` sayfalarında oturumsuz da okunur. Metinlerin hukuki kontrolü yapılmadı: her yerde "Taslak: hukuki kontrol bekliyor" işareti taşırlar.

## Kapsam

1. **Veri:** migration `0025`: `app_user.terms_accepted_at timestamptz NULL`, `app_user.terms_version text NULL`; ORM ve `test_orm_consistency.py` güncel; downgrade iki sütunu siler. Mevcut kullanıcıların ikisi de NULL'dır: hepsi bir sonraki girişte onay görür.
2. **Sürüm:** `Settings.terms_version` (`TERMS_VERSION`, varsayılan `2026-12-taslak-1`; compose, `.env.example`, `docs/deploy.md`). Kayıtlı sürüm güncelden farklıysa ya da NULL ise onay gerekir. Bu hesap tek yerde yapılır (`app.auth.terms_required`).
3. **API:**
   - `UserOut`: `terms_accepted_at`, `terms_version`, `terms_required` ve `terms_current_version` (istemcinin `accept-terms`e göndereceği güncel sürüm).
   - `POST /auth/accept-terms` gövde `{version}`: oturum gerekir (401); `version` güncel değilse 409 `terms_version_mismatch` (sayfa eskimiştir, hiçbir şey yazılmaz); başarıda sunucu saatini ve sürümü yazar, güncel `UserOut` döner. **Idempotent, zamanı yenilemez:** güncel sürüm zaten kabul edilmişse ilk kabul zamanı korunur (kayıt, "ne zaman kabul etti"yi göstermeli).
   - `user` rolü onaysızken `POST /chat/conversations/{id}/messages` (yeni soru ve netleştirme cevabı) 403 `terms_not_accepted`. Okuma uçları, `/chat/quota`, `/auth/me`, logout açık kalır. `admin` ve `reviewer` API'de engellenmez (dashboard akışı bozulmaz), ama web onlara da onay ekranını gösterir.
   - OpenAPI ve TS tipleri `pnpm openapi` ile yeniden üretilir.
4. **Web (`services/web`):**
   - **Onay ekranı `/onay` rotası** (tam ekran bileşen yerine rota: bağlantılar geri dönülebilir, yenilemede ekran kalır). `loadChat` (sohbet sayfalarının ortak yükleyicisi) `terms_required` ise `/onay`'a yönlendirir; `/onay` onay gerekmiyorsa `/`'e döner. İçerik: sorumluluk reddinin uzun hâli, iki metne bağlantı (aynı sekme), iki kutu (Kullanım Şartları "okudum, kabul ediyorum"; Aydınlatma Metni "okudum"), "Devam et" yalnız ikisi işaretliyken etkin; başarıda sohbete geçer; hata Türkçe (hata kodundan).
   - **Metin sayfaları** `/kvkk` ve `/kullanim-sartlari`: oturumsuz açılır (`proxy.ts` bunlara kamu yolu olarak izin verir, ortak `authProxy` varsayılanı değişmez, dashboard etkilenmez). Metin `src/content/legal.ts` içinde veri olarak durur (hukuki içerik veridir, UI metni değildir; frontend-ui kuralı), bileşende gömülü uzun string yok. Taslaktaki iç notlar (`[AÇIK SORU ...]`), "Ürün gerçekleri" ve "Karar ve bilgi bekleyen alanlar" bölümleri alınmaz; `[...]` yer tutucuları "(belirlenecek)" olarak görünür. Sayfa üstünde "Taslak: hukuki kontrol bekliyor" bandı.
   - **Composer altı** kalıcı tek satır: "Ad, T.C. kimlik no, sicil no gibi kişisel bilgi yazmayın. Cevaplar hukuki görüş değildir." Kota satırıyla (A2) aynı alt blokta, ayrı satır; composer yüksekliği büyümez (satır kota satırının altına, aynı bloğa, tek `text-xs` paragraf).
   - **Giriş ekranı altı:** tek satır, iki metne bağlantı.
   - Yalnız tasarım jetonu; 360 px'te yatay taşma yok; dokunma hedefi 44 px; kutular `label` ile bağlı ve klavyeyle kullanılır.
5. **Testler** ilgili modülün dosyasında: `test_auth.py`, `test_chat_api.py`, `test_orm_consistency.py`, web birim testleri, e2e (`onay.spec.ts`; mevcut `signIn` yardımcısı onay ekranı çıkarsa kutuları işaretleyip geçer).

## Kapsam dışı

- Metinlerin hukuki içeriğini değiştirmek (yalnız taslaktan aktarım), metin sürümü için yönetim ekranı.
- Landing, bekleme listesi, marka ve logo (PR #170), konuşma silme, onaysız kaynak gösterimi.
- Dashboard değişikliği, model çağrısı ve model anahtarları.

## Kabul kriterleri

- `uv run pytest services/app/tests/test_auth.py services/app/tests/test_chat_api.py services/app/tests/test_orm_consistency.py`: `me` alanları; `accept-terms` başarı, 409, 401, idempotent (zaman değişmez); sürüm değişince yeniden gerekli; onaysız `user` 403 (yeni soru ve netleştirme), okuma uçları açık; `admin`/`reviewer` serbest.
- `uv run alembic upgrade head && uv run alembic downgrade 0024 && uv run alembic upgrade head` hatasız.
- `pnpm openapi` sonrası `git status --porcelain -- packages/web-core/openapi.json packages/web-core/src/api` temiz.
- `pnpm --filter web lint typecheck test build` ve `pnpm format:check` yeşil.
- `git grep -nE "AÇIK SORU|Ürün gerçekleri|Karar ve bilgi" services/web/src` boş; `/kvkk` ve `/kullanim-sartlari` sayfa testi iç notların görünmediğini ve "(belirlenecek)"in göründüğünü doğrular.
- Gerçek koşu: `user` rolüyle `/auth/me` `terms_required: true` → soru 403 → `accept-terms` → soru kabul.

## Notlar Claude Code için

- Metin sürümü değişince (`TERMS_VERSION`) herkes yeniden onay görür; metinler hukuki kontrolden geçip kesinleşince sürüm adı `taslak`sız bir değere alınır ve bu da herkese yeniden onay sorar (istenen davranış).
- Canlıya etkisi: migration 0025, yeni env `TERMS_VERSION` (verilmezse varsayılan), mevcut kullanıcılar ilk girişte onay görür.
