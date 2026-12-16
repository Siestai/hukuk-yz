# Görev 37: geri bildirimleri okuma ekranı (açılış C2)

Durum: spec (2026-12-15). Sahip: Claude Code. Onay: Orhan.
Bağlam: `docs/decisions.md` 2026-12-15 kayıtları (kapalı beta, geri bildirim ekranı yalnız admin); `docs/tasks/36-invite-accounts.md` (admin sayfa ve API deseni), `docs/tasks/34-landing-waitlist.md`; `docs/data-model.md` (`chat_feedback`, `chat_turn`).
Skill'ler: `task-pr-hygiene`, `frontend-ui` (migration yok).

## Hedef

Yönetici, beta kullanıcılarının cevaplar için bıraktığı geri bildirimi dashboard'da okur: kim, hangi soruya, hangi cevap (ve hangi nokta) için, ne işaretledi ve ne yazdı. Haftalık hata raporu ve eval'e yeni vaka çıkarmak için ham girdi bu ekrandan okunur. Ekran salt okunurdur.

## Kapsam

1. **API (`require_role("admin")`, `app/feedback.py`):**
    - `GET /admin/feedback`: `created_at desc, id desc` sıralı sayfa. `limit` (varsayılan 50, en çok 200), `cursor` (önceki sayfanın son satırından türeyen opak değer; geçersizse 422 `validation_error`), filtreler `rating` (`up` / `down` / `none`), `kind` (`FeedbackKind`), `since` (dahil) ve `until` (hariç). Yanıt `{items, next_cursor}`.
    - Her satır: feedback alanları, gönderen (`user_id`, e-posta, görünen ad), cevap turu (`turn_id`, `conversation_id`, `mode`, `model`, `turn_created_at`), cevabın başlığı (`answer_headline`), `point_index` doluysa o noktanın metni (`point_text`) ve aynı konuşmada cevaptan önceki son kullanıcı sorusunun metni (`question_text`). Bir sayfa tek sorgudur (join + ilişkili alt sorgu).
    - Eski kayıt: turun payload'ı bugünkü `Turn` şemasına uymasa da satır düşmez; okunamayan alanlar `null` döner (payload düz JSON olarak okunur, `Turn` ile doğrulanmaz).
    - `GET /admin/feedback/summary`: aynı filtrelerle `total`, `up`, `down`, `unrated` ve beş türün sayısı (sıfırlar dahil).
    - `GET /chat/feedback` (dışa aktarma) değişmez.
2. **Dashboard `/geri-bildirim`** (yalnız yönetici; nav'da yalnız yönetici görür, denetçide erişim yok ekranı): özet (toplam, olumlu, olumsuz, puansız, türe göre); filtreler (değerlendirme, tür, tarih aralığı; URL'de `degerlendirme`, `tur`, `baslangic`, `bitis`, geçersiz değer yok sayılır; tarihler Türkiye günüdür); liste (1440'ta tablo, 360/768'de kart; tarih, kullanıcı, rozet, tür, yorumun ilk 120 karakteri); satır açılınca soru, cevap başlığı, ilgili nokta, tam yorum, "doğrusu"; "Daha fazla yükle"; boş durum "Henüz geri bildirim yok".
3. **Demo verisi:** `infra/demo/feedback.py` (`make demo-data`) e2e için bir demo kullanıcı, bir sohbet ve üç geri bildirim yazar.
4. OpenAPI ve TS tipleri üretilir; `docs/decisions.md`.

## Kapsam dışı

"İşlendi" işareti, yanıtlama, silme, CSV indirme, migration. Kullanıcı tarafı (web) gönderimi. Davet, kota, onay ve landing davranışı. Davet metni (C3). Model çağrısı. Haftalık rapor ve eval vakası üretimi (ayrı iş).

## Kabul kriterleri

- `uv run pytest services/app/tests/test_feedback.py` geçer: rol kapısı 401/403 (denetçi ve kullanıcı 403, iki uçta), sıralama ve sayfalama kararlılığı (araya yeni satır girse sayfa kaymaz, eşit zamanlarda id'ye göre), filtreler (`rating`, `kind`, `since`, `until`, geçersiz değer 422), soru eşlemesi doğru tur, `point_index` metni, eski/bozuk payload'da 200, özet sayıları ve filtreli özet, sayfa başına tek `chat_*` sorgusu, dışa aktarma gövdesi aynı.
- `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm build`, `pnpm format:check` temiz; `pnpm openapi` farksız.
- `ruff check`, `ruff format --check`, `mypy` temiz.
- Yerelde: yönetici `/geri-bildirim`de özet sayılarını, filtreleri, satır açmayı ve "Daha fazla yükle"yi görür; denetçi "erişim yok" ekranını görür. 360/768/1440'ta yatay kaydırma yok, dokunma hedefleri ≥ 44 px, mobilde giriş alanları 16 px.
- e2e `feedback.spec.ts`: yönetici listeyi görür, filtre URL'de kalır, bir satırı açar.

## Notlar Claude Code için

- Soru metni kişisel veri içerebilir (md. 31): yalnız yönetici okur, uç ve ekran `admin` dışına kapalıdır.
- "Soru", cevap turundan önceki son **metinli** kullanıcı turudur; açıklama cevabı (`clarification_answers`) ya da atlama turu soru sayılmaz.
- Test dosyaları modülün adını taşır (`test_feedback.py`, `feedback-list.test.tsx`).
