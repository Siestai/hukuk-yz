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
