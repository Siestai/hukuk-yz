# Görev 30: dashboard "Gece" teması (yalnız renk ve font jetonları)

Durum: spec (2026-12-15). Sahip: Claude Code. Onay: Orhan.
Bağlam: `docs/tasks/29-answer-ui-v3.md` madde 1 (chat uygulamasındaki Gece jetonları), tasarım (repo dışı) `design/glarus-ui-v3/NOTES.md`, `design/glarus-ui-v2/NOTES.md` (yön E "Gece"); `docs/design/dashboard-v0.md`.
Skill'ler: `task-pr-hygiene`, `frontend-ui`.

## Hedef

Dashboard, chat uygulamasıyla aynı görünümü alır: koyu varsayılan, açık tema sistem ayarını izler, tek sans aile (Geist), tek turuncu vurgu. Değişen yalnız renk ve font jetonlarıdır.

## Kapsam

1. Bu görev dosyası.
2. `services/dashboard-web/src/app/globals.css`: chat'teki Gece paleti, aynı jeton adlarıyla. Paylaşılan `packages/ui/src/styles.css` değişmez. Güven rozetleri (high / medium / low), seçili satır, odak halkası iki şemada okunur kalır; kontrast WCAG AA (metin 4.5:1, büyük metin ve ikon 3:1), değerler PR açıklamasında.
3. Font: Geist (`glarusFontVariables`, `--font-sans`); mono (künye, esas no, kod) IBM Plex Mono kalır; serif kalkar, Geist'e döner. Kullanılmayan Plex Sans ve Serif dosyaları silinir.
4. Telefon tarayıcı çubuğu: `themeColor` iki şema için `--surface` jetonuyla eşleşir (mobil üst çubuk `bg-surface`); drift testi `src/lib/theme-color.test.ts`. `packages/web-core`'daki tek renkli `THEME_COLOR` yalnız dashboard'da kullanılıyordu; yerine dashboard'a yerel dosya geçer ve o silinir.
5. Bileşenlerde sabit renk (hex, rgb, palet sınıfı) jetona çevrilir; yeni hardcode renk yok.
6. PDF sayfası (PDF.js çizimi) beyaz kalır; çevresindeki çerçeve ve zemin jetonla.

## Kapsam dışı

- Yerleşim, bileşen yapısı, metinler, yeni özellik, i18n.
- Chat uygulaması (`services/web`) ve `packages/ui` paylaşılan jeton değerleri.
- Elle tema seçici; yalnız sistem ayarı.

## Kabul kriterleri

- `pnpm --filter dashboard-web lint typecheck test` ve `pnpm --filter web lint typecheck test` yeşil; `pnpm format:check` yeşil; `pnpm --filter dashboard-web build` geçer.
- `git grep -nE "#[0-9a-fA-F]{3,6}\b|rgb\(" services/dashboard-web/src` yalnız `globals.css` jeton tanımlarını, `theme-color.ts`'i ve bir test açıklama satırını bulur (bileşende sonuç yok).
- `git grep font-serif services/dashboard-web/src` yalnız "serif yok" doğrulayan testleri bulur.
- Kontrast tablosu (jeton çifti, iki şema) PR açıklamasında.

## Spec sapması (15.12.2026)

Review turunda (PR #168) netleştirilen, spec'in dışına çıkan değişiklikler:

- `packages/ui/src/fonts/fonts.ts` içinden Plex Sans ve Plex Serif export'ları (`fontVariables`, `sansLatin`, `sansExt`, `serifLatin`, `serifExt`) ve `packages/web-core/src/lib/theme-color.ts` (+ testi) silindi. Kullanan kalmadığı repo genelinde doğrulandı:
  `git grep -nE "fontVariables|sansLatin|serifLatin|sansExt|serifExt|web-core/lib/theme-color" -- . ':!pnpm-lock.yaml'` → boş (`monoFontVariables` bu desene uymaz; kendi kullanımı `layout.tsx`'te). Chat (`services/web`) `@hukuk/ui/fonts/glarus` ve kendi `@/lib/theme-color`'ını kullanır.
- `fonts.ts`'te yalnız `monoFontVariables` (IBM Plex Mono) kaldığı için dashboard `layout.tsx` Geist'i `@hukuk/ui/fonts/glarus`'tan, mono'yu `@hukuk/ui/fonts`'tan ayrı import eder.
- "packages/ui değişmez" kuralı bilinçli ve tek olarak esnetildi: `packages/ui/src/styles.css` içindeki silinmiş `--font-plex-sans-*` / `--font-plex-serif-*` başvuruları temizlendi (`--font-sans` sistem yedek yığını, `--font-serif: var(--font-sans)`). `git grep font-serif services/web` boş; chat kendi Geist'ini `--font-sans` olarak ezdiği için görünümü değişmez. Jeton değerleri değişmedi.
- `packages/ui/src/fonts/OFL.txt` yalnız Plex Mono lisansını taşır (Sans ve Serif bölümleri silindi).

## Kontrast (açık tema, WCAG 2.x oranları)

`--primary` açık temada `#b45309`, aşağıdaki zeminlerde:

| Çift                                     | Oran               |
| ---------------------------------------- | ------------------ |
| primary / `--bg` #ffffff                 | 5.02               |
| primary / `--surface` #fafafa            | 4.81               |
| primary / `--surface-2` #f6f6f6          | 4.65               |
| primary / `--primary-soft` #f4f4f4       | 4.57               |
| primary / `--sunken` #ededed             | **4.29 (AA altı)** |
| `--primary-foreground` #ffffff / primary | 5.02               |

`git grep -nE "bg-sunken" services/dashboard-web/src packages/ui/src` yalnız şunları bulur: PDF kaydırma kutusu (`pdf-viewer.tsx`, içinde çizilen beyaz sayfalar), `progress.tsx`, `skeleton.tsx`, `band-distribution.tsx` (`fill-sunken` çubuk zemini). `bg-muted` (= `--sunken`) ve `bg-secondary` kullanan metinde `text-primary` / `text-accent` yok (`--secondary-foreground` dashboard'da `--ink`). Hover ve seçili satırlar `surface-2` / `primary-soft` kullanır. Yani turuncu metin hiçbir yerde `--sunken` üzerinde değildir; `--primary` değişmedi. Kural: `--sunken` üzerine turuncu metin konmaz; gerekirse `--primary` `#a84a07` olur (sunken 4.92, soft 5.23, bg 5.76, beyaz 5.76), o zaman `theme-color` etkilenmez (yalnız `--surface` ona bağlıdır).

## Bilinçli karar: `--input` sınırı

`--input` = `--line-strong`; form alanı sınırı iki şemada da 1.59:1. Chat ile aynı değer, bilinçli karar; WCAG 1.4.11 (≥3:1) için ayrı iş.
