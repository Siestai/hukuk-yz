# Görev 35: giriş ekranı, boş sohbet ve hata mesajları (açılış B3)

Durum: spec (2026-12-15). Sahip: Claude Code. Onay: Orhan.
Bağlam: `docs/decisions.md` 2026-12-15 kayıtları; `docs/tasks/32-first-login-consent.md` (composer uyarısı, `/kvkk`), `docs/tasks/31` (kota), `docs/tasks/34-landing-waitlist.md` (bekleme listesi bölümü `#bekleme-listesi`); UI+marka review'u G-1, G-5, G-6, G-7, B-1, B-2 (repo dışı).
Skill'ler: `task-pr-hygiene`, `frontend-ui`.

## Hedef

Davetle gelen ya da davet isteyecek bir mali müşavir giriş ekranında ürünün ne olduğunu görür, hesabı yoksa nereye yazacağını, parolasını unuttuysa kime yazacağını bilir. İlk sohbette ne soracağını bilmez ise örnek sorulardan birine dokunur; soru kutuya yazılır, göndermek kullanıcıya kalır. Hata ve kota mesajları kullanıcıya ne yapacağını söyler.

## Kapsam

1. **Giriş (`/giris`):**
    - Başlığın altında tek satır ürün tanımı (`login.tagline`).
    - "Hesabınızı yönetici açar." yerine "Hesabınız yok mu? Davet talebi bırakın" → `/tanitim#bekleme-listesi` (`WAITLIST_ID`, task 34).
    - "Parolanızı unuttuysanız ..." satırı **her zaman** görünür (açılır kapanır değil). `SUPPORT_EMAIL` env'i sunucuda, istek anında okunur (`src/lib/support-email.ts`): geçerli bir adres ise mailto bağlantılı cümle, boş ya da geçersizse adressiz genel cümle. Gerçek sıfırlama akışı yok. Env: `.env.example`, compose `web`, `docs/deploy.md`.
    - E-posta ve parola alanları ile "Giriş yap" düğmesi her genişlikte ≥ 44 px (`h-11`, G-5), alan metni 16 px.
    - Parola göster/gizle düğmesi (G-7): adı duruma göre "Parolayı göster" / "Parolayı gizle", 44 px hedef, odak halkası; form gönderilince parola tipine döner.
    - Altta "Kullanım Şartları" ve "Aydınlatma Metni" bağlantıları (mevcut `LegalLinks`). İlk giriş onayı değişmez.
2. **Boş sohbet (`/`, yeni sohbet), `EmptyState`:**
    - 4 örnek soru (`chat.empty.examples`, i18n): ihbar tazminatı, kıdem tazminatı, işe iade koşulları, SGK işe giriş bildirgesi. Tıklama soruyu composer'a yazar ve odağı oraya verir (`Composer` `draft` prop'u); **göndermez**.
    - "Nasıl sorulur?" notu: olayı ve tarihleri yazın; eksik bilgiyi sistem sorar. Kişisel veri uyarısı yalnız composer altında kalır (aynı cümle iki kez görünmez); eski "tek tek sorarım" cümlesi kalktı.
    - B-2: "Kaynaklı cevap verir; hukuki görüş değildir." tek satır.
    - Kota dolmuşsa (`remaining === 0`) ya da cevap beklenirken örnek düğmeleri **devre dışı** (composer'ın kapalı olmasıyla tutarlı); kota bilinmiyorsa (okunmadı, sınırsız rol) açık.
3. **Hata ve kota mesajları:** aşağıdaki tablo. Sunucu hata kodları ve `ErrorCode` değişmedi.
4. **Testler** modülün dosyasında (aşağıda).

## Kapsam dışı

Parola sıfırlama, e-posta gönderimi, davet akışı (C), dashboard; hukuki metin içeriği, onay ekranı davranışı, landing içeriği; API, hata kodları, migration; logo ve marka dosyaları; cevap ekranı (A-*), Dayanak paneli, HarbourMark, geçmiş.

## Hata ve kota mesajları (web tarafında kullanıcıya görünenler)

Eşleme `packages/web-core/src/hooks/use-error-message.ts` + `messages/tr.json` `errors.*`. Önceden eşlemesi olmayan, genel mesaja düşen kodlar "yeni" işaretlidir.

| Durum / kod                                             | Önce                                                      | Sonra (ne yapılacağı)                                                                              |
| ------------------------------------------------------- | --------------------------------------------------------- | -------------------------------------------------------------------------------------------------- |
| `unauthorized` (giriş formu)                            | E-posta veya parola hatalı.                               | değişmedi                                                                                          |
| `unauthorized` (sohbet içinde, 401)                     | "E-posta veya parola hatalı." (yanlış)                    | **`session_expired`:** Oturumunuzun süresi doldu. Sayfayı yenileyip tekrar giriş yapın.            |
| `too_many_attempts`                                     | Çok fazla hatalı deneme. N dakika sonra tekrar deneyin.   | değişmedi                                                                                          |
| `chat_daily_limit`                                      | Günlük soru sınırınız doldu. Yarın SS:DD'de yenilenir.    | değişmedi (composer'da da aynı)                                                                    |
| `terms_not_accepted` (onaysız kullanıcı, 403)           | Devam etmek için ... Sayfayı yenileyin.                   | değişmedi                                                                                          |
| `terms_version_mismatch`, `waitlist_*`                  | var                                                       | değişmedi                                                                                          |
| `forbidden`                                             | Bu işlem için yetkiniz yok.                               | + Gerekirse yöneticinize başvurun.                                                                 |
| `answer_not_verified`                                   | Kaynaklar doğrulanmış bir yanıt oluşturmak için yetersiz. | Kaynakları doğrulanmış bir yanıt oluşturulamadı. Soruyu daha ayrıntılı yazıp tekrar deneyin.       |
| `pin_limit`                                             | En fazla 3 konuşma sabitlenebilir.                        | + Önce birinin sabitlemesini kaldırın.                                                             |
| `upstream_unavailable` (ağ hatası, 5xx, bağlantı koptu) | Sunucuya ulaşılamıyor. Biraz sonra tekrar deneyin.        | değişmedi                                                                                          |
| `internal_error` (500)                                  | genel mesaj                                               | **yeni:** Sunucuda bir sorun oluştu. Biraz sonra tekrar deneyin; sürerse destekle iletişime geçin. |
| `http_error`                                            | genel mesaj                                               | **yeni:** İstek işlenemedi. Sayfayı yenileyip tekrar deneyin.                                      |
| `unsupported_media_type`                                | genel mesaj                                               | **yeni:** İstek biçimi desteklenmiyor. Sayfayı yenileyip tekrar deneyin.                           |
| `method_not_allowed`                                    | genel mesaj                                               | **yeni:** Bu işlem desteklenmiyor. Sayfayı yenileyip tekrar deneyin.                               |
| `statute_not_found`                                     | genel mesaj                                               | **yeni:** Bu numaralı kanun bulunamadı. Numarayı kontrol edip tekrar deneyin.                      |
| `file_not_previewable`                                  | genel mesaj                                               | **yeni:** Bu dosya önizlenemiyor. Dosyayı indirip açın.                                            |
| tanınmayan kod, gövdesiz yanıt                          | Beklenmeyen bir hata oluştu. Daha sonra tekrar deneyin.   | Beklenmeyen bir hata oluştu. Sayfayı yenileyip tekrar deneyin; sürerse destekle iletişime geçin.   |

Teknik ifade ("500", "network error", İngilizce) kullanıcıya görünen hiçbir yerde yok; test bunu her kod için denetler.

## Kabul kriterleri

- `pnpm --filter web lint typecheck test build`, `pnpm --filter @hukuk/web-core lint typecheck test`, `pnpm --filter dashboard-web lint typecheck test build` ve kökten `pnpm format:check` yeşil.
- Testler: `app/giris/page.test.tsx` (davet bağlantısı href'i, yasal bağlantılar, `SUPPORT_EMAIL` dolu ve boş), `lib/support-email.test.ts`, `login-form.test.tsx` (göster/gizle, gönderimde tipe dönüş, 44 px sınıfları), `empty-state.test.tsx`, `chat-app.test.tsx` (örnek kutuya yazar, odak, göndermez; kota doluyken ve cevap beklerken kapalı), `composer.test.tsx` (`draft`), `use-error-message.test.tsx` (**OpenAPI'deki `ErrorCode` kümesinin her üyesi** genel mesajdan farklı Türkçe mesaja eşlenir), `use-chat-session.test.ts` (401 → `session_expired`).
- e2e: giriş ekranında davet ve yasal bağlantılar görünür; örnek soruya tıklayınca composer dolar. Mevcut `getByLabel("Parola")` locator'ları `exact: true` (yeni düğmenin adı "Parolayı göster").
- Gerçek koşu: `SUPPORT_EMAIL` dolu ve boş iki koşuda `/giris` HTML'inde mailto var/yok; girişten sonra örnek soru → composer dolu, sohbet isteği gitmedi; 360/768/1440'ta yatay taşma 0, giriş alanları ve düğme ≥ 44 px.

## Notlar Claude Code için

- Canlıya etkisi: yeni isteğe bağlı env `SUPPORT_EMAIL` (`web`); boşken genel cümle. Migration yok, API değişmedi.
- Mevcut test değişikliği: `login-form.test.tsx` "an unknown code" durumu `internal_error` kullanıyordu; artık kendi mesajı var, tanınmayan durum `something_new` ile sürüyor, `internal_error` ayrı satır.
- Boş durumdaki "hukuki görüş değildir" satırı ile composer uyarısı aynı ekranda görünür; cümleler farklı, çelişmez.
