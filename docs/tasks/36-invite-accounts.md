# Görev 36: davet bağlantısıyla hesap açma (açılış C1)

Durum: spec (2026-12-15). Sahip: Claude Code. Onay: Orhan.
Bağlam: `docs/decisions.md` 2026-12-15 kayıtları (kapalı beta, hesabı biz açarız, açık kayıt yok); `docs/tasks/32-first-login-consent.md` (ilk giriş onayı `/onay`), `docs/tasks/34-landing-waitlist.md` (admin sayfa deseni), `docs/tasks/35-login-empty-state.md` (giriş ekranı, parola göster/gizle); `docs/data-model.md` (`app_user`, `user_session`).
Skill'ler: `task-pr-hygiene`, `db-migration`, `frontend-ui`.

## Hedef

Yönetici dashboard'dan seçili kişiler için hesap açar ve her biri için tek kullanımlık bir davet bağlantısı alır; bağlantıyı elle iletir (e-posta altyapısı yok). Kişi bağlantıyı açar, parolasını kendisi belirler, giriş yapmış olarak ilk giriş onayına düşer. Parola yöneticiye hiç görünmez.

## Kapsam

1. **Migration `0027` `user_invite`:** id, user_id (FK), token_hash (SHA-256 hex, benzersiz; ham token saklanmaz), created_by (FK), created_at, expires_at (`INVITE_TTL_DAYS`, varsayılan 7), used_at, revoked_at, ek olarak `failed_attempts` (10 reddedilen parola sınırı için). ORM + tutarlılık testi.
2. **Davetli hesap:** davet anında `app_user` satırı (rol `user`, ya da yöneticinin seçtiği `reviewer`; `admin` seçilemez), `is_active=true`, parolası kullanılamaz sabit değer (`UNUSABLE_PASSWORD_HASH`). Giriş bu hesapta her zaman genel `unauthorized` döner ve bilinmeyen e-postayla aynı sürede çalışır. `app_user`a davet sütunu eklenmez.
3. **API, yönetici (`/admin/users`):** `GET` (liste + davet durumu `pending` / `expired` / `accepted` / `none`), `POST /invite` (en çok 50 satır, satır bazında `created` / `exists` / `invalid`, aynı istekte yinelenen e-posta bir kez, bağlantı yalnız bu yanıtta), `POST /{id}/reinvite` (açık bağlantıları iptal eder; parolası olan ya da kapalı hesapta 409 `invite_not_applicable`), `POST /{id}/deactivate` (oturumlar ve açık bağlantılar da kapanır; CLI ile ortak kod; kendini 409 `cannot_deactivate_self`).
4. **API, oturumsuz (`/auth/invite/{token}`):** `GET` `{email, display_name}`; `POST {password}` parolayı yazar, bağlantıyı kapatır, oturum açar (login ile aynı çerez ve yanıt). Geçersiz her bağlantı 404 `invite_invalid`. Parola kuralı `hash_password` ile aynı (en az 12 karakter, 422 `validation_error`). Eşzamanlı iki gönderimde yalnız biri başarılı olur; aynı bağlantıda 10 reddedilen parola bağlantıyı iptal eder.
5. **Web `/davet/[token]`:** e-posta ve ad salt okunur, parola + tekrar, göster/gizle (`PasswordInput`, giriş ekranıyla ortak), Türkçe hata, `noindex`, `no-referrer`. `/davet/` oturumsuz açık yol (proxy'de önek girdisi). Başarıda `/` (oradan `/onay`).
6. **Dashboard `/kullanicilar`** (yalnız yönetici; nav'da yalnız yönetici görür, denetçide erişim yok ekranı): liste (1440 tablo, 360/768 kart; rozet Davet bekliyor / Süresi doldu / Aktif / Devre dışı), toplu davet formu (satır başına `e-posta, Ad Soyad`, rol, önizleme sayıları, sonuç listesi, Kopyala ve tümünü kopyala, "yeniden gösterilmez" uyarısı, `WEB_BASE_URL` yoksa uyarı), satır aksiyonları "Yeni bağlantı" ve onay diyaloglu "Devre dışı bırak".
7. **Ayar ve belge:** `WEB_BASE_URL`, `INVITE_TTL_DAYS` (`.env.example`, compose, `docs/deploy.md`); OpenAPI + TS tipleri üretilir; `docs/data-model.md`, `docs/decisions.md`.

## Kapsam dışı

E-posta ya da WhatsApp ile gönderim, "şifremi unuttum", açık kayıt; bekleme listesinden tek tıkla davet; geri bildirim ekranı (C2); davet metni; kota, onay ekranı ve landing davranışı; `ANTHROPIC_API_KEY` ve `CLAUDE_CODE_OAUTH_TOKEN_*`.

## Kabul kriterleri

- `uv run pytest services/app/tests/test_accounts.py` geçer: rol kapısı 401/403, toplu davet sonuç türleri ve yinelenen satır, veritabanında ham token yok, süresi dolmuş / kullanılmış / iptal / kapalı hesap hepsi aynı `invite_invalid` gövdesi, parola kuralı, eşzamanlı kabulde tek başarı, 10 hatalı denemede iptal, reinvite eskiyi iptal eder, deactivate oturum iptali ve kendini 409, davetli hesapta giriş yanlış parolayla aynı yanıtı verir.
- `test_orm_consistency.py` ve `test_schema.py` (0027 yukarı/aşağı, benzersiz özet, yabancı anahtar) geçer.
- `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm build`, `pnpm format:check` temiz; `pnpm openapi` farksız.
- Yerel yığında: yönetici 3 satırlık davet gönderir (1 yeni, 1 mevcut, 1 hatalı) → `created` / `exists` / `invalid`; bağlantı açılır, parola belirlenir, `/onay` görünür, onaylanır, sohbet açılır; aynı bağlantı ikinci kez "geçersiz"; yeni bağlantı eskisini geçersiz kılar. `/kullanicilar` ve `/davet/<token>` 360/768/1440'ta yatay taşmasız, dokunma hedefleri ≥ 44 px.
- e2e (web ve dashboard) geçer; yeni uçtan uca akış: yönetici davet eder → bağlantıyı açar → parola belirler → `/onay`.

## Notlar Claude Code için

- Geçersiz bağlantının nedeni (süresi dolmuş, kullanılmış, iptal, yok) istemciye hiçbir yolla sızmaz: durum kodu, kod ve gövde aynıdır.
- Bağlantı kapatma tek koşullu `UPDATE ... RETURNING`'dir (satırı okuyup yazmak değil); parola özeti kilidin dışında hesaplanır.
- Test dosyaları modülün adını taşır (`test_accounts.py`, `users-results.test.tsx`).
