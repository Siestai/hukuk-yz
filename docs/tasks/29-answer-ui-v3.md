# Görev 29: Cevap ekranı v3

Durum: spec (2026-12-08). Sahip: Claude Code. Onay: Orhan (06.12.2026: UI v3 ve iki adımda uygulama).
Bağlam: tasarım taslağı (repo dışı) `design/glarus-ui-v3/` (NOTES.md "Yapı" ve "services/web'de değişecekler"), görsel yön v2 "Gece" (E) `design/glarus-ui-v2/NOTES.md`; `docs/tasks/21-glarus-ui.md`, `docs/tasks/26-question-type-retrieval-answer.md`. Taslaktaki kod kopyalanmaz, tasarım uyarlanır.
Skill'ler: `task-pr-hygiene`, `frontend-ui`.

İki adım:

- **29a (bu belge, uygulanıyor): yalnız UI.** Bugünkü payload ile yapılabilenler. `services/web`; ajan (`services/agent`) ve payload değişmez.
- **29b (ayrı spec, burada yalnız başlık): ajan payload'ı.** `decisive_facts`, `branches`, `conditions`, `differences`, `question_type` (`general` / `concrete`), `assumption`, `clarification.both_branches`, tek soru + "her iki durumda cevapla", çekincesiz tek cümle başlık, `read_sources` süre alanı. 29b'ye kalan her şey aşağıda "Kapsam dışı"da.

## Hedef

Cevap ekranı önce cevabı, sonra yalnız sonucu belirleyenleri gösterir; kutular, durum rozetleri ve 30 çiplik "Okunanlar" listesi kalkar. Görünüm v2 "Gece" (E): koyu varsayılan, açık tema sistem ayarını izler, tek sans aile (Geist), tek turuncu vurgu.

## Kapsam (29a)

1. **Gece jetonları** (`services/web/src/app/globals.css`): renk jetonları koyu ve açık; Geist (`packages/ui/src/fonts/glarus.ts`, değişken yazı tipi, OFL, Newsreader ve Figtree dosyaları kalkar); cevap alanında ve başka yerde serif yok. Telefon tarayıcı çubuğu rengi (`THEME_COLORS`) iki şema için jetonla eşleşir (test).
2. **İz satırı:** "Okunanlar" çip listesi yerine tek satır "<alan> · N kaynak incelendi" (`domain` tur alanından; yoksa yalnız sayı); tıklanınca tür dökümü (madde, yönetmelik/tebliğ, idari düzenleme, genel yazı, karar sayıları). Hiç kaynak okunmadıysa satır yok.
3. **Mod:** Kısa / Ayrıntılı, 2 parça, 44 px. Gerekçeli kalkar; hüküm haritası (`holding-map`) cevap ekranından çıkar (bileşen silinir, veri payload'da durur). `reasoning_summary` (ve atıfları) Ayrıntılı'da "Gerekçe" başlığıyla görünür.
4. **`bilgi` (genel soru):** başlık, numaralı maddeler (`points`), kaynak çipleri. Olgu kartı, durum hapı, `status_note`, "bilinmiyor" satırı yok. "Duruma göre değişenler" yalnız Ayrıntılı'da.
5. **`olay` (somut soru):** olgu kartı "Sorudan aldıklarım": yalnız değeri bilinen olgular, en çok 4; `unknown` olgular gizlenir (kart, bilinen olgu yoksa hiç çizilmez). "Şu durumda değişir": `missing_info`'dan en çok 3 dal, kaynak çipleriyle. Durum hapı yalnız `conditional` ise tek sessiz kelime ("Koşullu"). `status_note` Ayrıntılı'da.
6. **Kaynak:** rozetsiz küçük çip, 44 px dokunma hedefi (çip küçük, düğme büyük); masaüstünde sağ panel, telefonda tam sayfa (`citation-viewer` korunur). "Onaysız (test)" ve "teyitsiz" yalnız panelde.
7. **`question-card`:** aynı veriyle daha sade. Tek tek soru akışı korunur; "Soru 1 / N" sessiz bir satır, ilerleme çubuğu ve harf rozetleri yok; "Neden soruyorum" açılır liste değil, tek satır. "Bilmiyorum" ve "Soruları atla, koşullu cevabı göster" kalır.
8. **Altbilgi** tek sessiz satır: "<uygulanan mevzuat> · Hukuki görüş değildir."
9. **Kaybolmayanlar:** hata, kota/hata kutusu, yükleniyor, netleştirme, geri bildirim, hesap kutusu, kaynak açığı notu, olgu düzeltme (kartta bilinen değere dokunarak) çalışmaya devam eder.

## Kapsam dışı

- Tüm 29b maddeleri (yukarıdaki liste). Özellikle: uzun başlığın tek cümleye inmesi, `decisive_facts` ile "sorudan alıntı", `branches`, sormadığı bilgiyi söyleyen netleştirme, tek soru + "her iki durumda da cevapla", `assumption` satırı, iz satırında süre.
- Ayarlar ekranı ve elle tema seçimi (tema şimdilik sistem ayarını izler); ⌘K paleti; kaynak panelinde gezinme ve tam madde metni.
- `app` / `agent` değişikliği, `pnpm openapi` (şema değişmez).

## Kabul kriterleri

- `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm format:check` yeşil.
- Bileşen testleri: `answer-view.test.tsx` (bilgi ve olay düzenleri, gizlenen `unknown` olgular, en çok 3 dal, 2 mod, iz satırı, tek satır altbilgi), `facts-card.test.tsx` (yalnız bilinenler, en çok 4), `mode-tabs.test.tsx` (2 parça, 44 px), `citation-link.test.tsx` (rozetsiz, 44 px), `question-card.test.tsx` (tek satır neden), `theme-color.test.ts`.
- Ekran görüntüleri repo dışında (Themis'te, `design/glarus-ui-v3/pr162-shots/`; public repoya png konmaz): 390 ve 1440 px, koyu ve açık; bilgi, olay (Kısa ve Ayrıntılı), kaynak paneli, soru kartı. Gerçek İbrahim akışı verisiyle (`turns.json`), geçici sahte API üzerinde alındı. Hiçbir ekranda yatay kaydırma yok, ana düğmelerin hepsi ≥ 44 px (betikle ölçüldü).
- e2e belirleyicileri yeni metinlere uyarlandı (`chat.spec.ts`, `agent.spec.ts`); canlı yığın olmadığı için bu PR'da koşulmadı.

## Notlar Claude Code için

- Olgu kartında bilinmeyen olgular kasıtlı gizlenir; 4'ten fazla bilinen olgu varsa sonda "+N bilgi daha" (44 px, dokununca hepsi) çıkar. Bilinmeyen olguyu doldurma yolu: yeni mesaj ve "Şu durumda değişir"; kart üzerinden doldurma 29b'de tek soru akışıyla gelir.
- Açık tema `prefers-color-scheme: light` ile gelir; elle seçim 29a'da yok.
- `navy` / `ink-inv` jeton adları korunur: yan sütun ve çekmece artık "yan yüzey" anlamında (koyu temada koyu, açık temada açık gri).
- Gerçek veride başlık hâlâ çok uzun (3-8 satır); bu bir içerik sorunu, çözümü 29b'de.
