# Görev 31: kullanıcı başı günlük soru kotası (kapalı beta)

Durum: spec (2026-12-15). Sahip: Claude Code. Onay: Orhan.
Bağlam: `docs/tasks/18-chat-wiring.md` madde 3 (bugünkü kota), `docs/decisions.md` 2026-12-15 kaydı; açılış planı madde 2 (repo dışı, `loops/acilis-v1.md`).
Skill'ler: `task-pr-hygiene`, `frontend-ui`. Migration yok: sayım mevcut `chat_turn` kayıtlarından yapılır.

## Hedef

Kapalı betada her `user` rolündeki hesap günde en çok 20 yeni soru sorabilir. Kullanıcı kalan hakkını görür; hak bitince açık bir Türkçe mesaj alır ve ne zaman yenileneceğini bilir. Bu, ücretsiz betada model maliyetini sınırlar.

## Kapsam

1. `Settings.chat_daily_limit` varsayılanı 20 (`CHAT_DAILY_LIMIT`; compose, `.env.example`, `docs/deploy.md` aynı).
2. Sınır yalnız `user` rolüne uygulanır. `admin` ve `reviewer` sınırsızdır: reddedilmez, `/chat/quota` yanıtında `limit` ve `remaining` null olur.
3. Gün Türkiye saatiyle (`Europe/Istanbul`) gece yarısı başlar ve biter; sayım yalnız yeni soru metinlerini sayar (netleştirme cevabı ve `skip` saymaz). Sayım tek fonksiyondadır (`chat_quota`); hem gönderim denetimi hem uç onu kullanır. Kullanıcı başına advisory lock aynen kalır.
4. Sınır aşılınca HTTP 429 + `chat_daily_limit` kalır; `params`: `limit`, `resets_at` (Türkiye gece yarısının UTC karşılığı, ISO).
5. Yeni uç `GET /chat/quota` → `{limit, used, remaining, resets_at}`.
6. Web: composer altında "Bugün kalan soru: 7/20" (`role=status`, yalnız sınırlı kullanıcıda); her cevap bittikten sonra yenilenir; 0 olunca composer kapalı ve "Günlük soru sınırınız doldu. Yarın 00:00'da yenilenir." (saat `resets_at`'ten, Türkiye saatiyle). `chat_daily_limit` hata metni aynı bilgiyi taşır.
7. OpenAPI ve TS tipleri `pnpm openapi` ile yeniden üretilir.

## Kapsam dışı

- Dashboard'da kota ekranı, kullanıcı başına özel sınır, ücretli plan.
- İlk giriş onayı, landing, marka.
- Model çağrısı ve model anahtarları.

## Kabul kriterleri

- `uv run pytest services/app/tests/test_chat_api.py services/app/tests/test_settings.py`: `user` 20. soruda durur, 21.'de 429 ve `params`; `admin` ve `reviewer` 25 soruda reddedilmez; Türkiye gün sınırı (UTC 20:30 / 21:30 / 22:30, saat dondurularak); netleştirme cevabı ve `skip` sayılmaz; `/chat/quota` üç rolde.
- `pnpm openapi` sonrası `git status --porcelain -- packages/web-core/openapi.json packages/web-core/src/api` temiz.
- `pnpm --filter web test`: `composer.test.tsx` ve `use-quota.test.ts` yeşil; lint, typecheck, build geçer; `pnpm format:check` yeşil.
- `git grep -nE "#[0-9a-fA-F]{3,6}\b|rgb\(" services/web/src/components/composer.tsx` boş (yalnız jeton).

## Notlar Claude Code için

- Eski `test_daily_quota_excludes_previous_utc_day` UTC gününe bağlıydı; Türkiye gününe göre yeniden yazıldı (gerekçe PR açıklamasında).
- Canlıda `CHAT_DAILY_LIMIT` açıkça verilmişse (ör. 50) varsayılan onu değiştirmez; Themis prod env'ini kontrol eder.
