# Görev 33: marka üst verisi, ikonlar, paylaşım görseli ve HarbourMark Gece (açılış B1a)

Durum: spec (2026-12-15). Sahip: Claude Code. Onay: Orhan.
Bağlam: `docs/decisions.md` 2026-12-15 kaydı (ikon ve üst veri); PR #170 (Glarus adı, G işareti, `icon.svg`); açılış planı madde 4 (B1) ve UI/marka review'u 3.2, 3.3, G-4 (repo dışı, `analiz/2026-12-15-ui-marka-review.md`).
Skill'ler: `task-pr-hygiene`, `frontend-ui`.

## Hedef

Sohbet bağlantısı WhatsApp'ta paylaşılınca başlık, tek cümlelik tanım ve görsel çıkar; iki uygulama için tarayıcı ve telefon ikonları (favicon, apple-touch, manifest) eksiksizdir ve `favicon.ico` 404 vermez. G işareti koyu temada zeminle kaynaşmaz, HarbourMark iki temada görünür. Asıl logo kararı sonra (Orhan); G işareti geçicidir.

## Kapsam

1. **Üst veri (`services/web`):** `title`, `description` (i18n `brand.description`), `applicationName`, `openGraph` (title, description, `siteName: "Glarus"`, `locale: "tr_TR"`, type website), `twitter` `summary_large_image`. **`metadataBase` sabittir:** `https://glarus.siestai.com` (`src/lib/brand-metadata.ts`). Env değil: kapalı betada tek alan adı var, yanlış bir env değeri paylaşım önizlemelerini sessizce bozar; alan adı değişirse tek sabit değişir. Yeni env yok.
2. **Paylaşım görseli:** `src/app/opengraph-image.tsx` (`ImageResponse`, 1200x630): Gece zemin, G işareti, "Glarus", tanım (metinler i18n'den). Renkler tek modülde, `packages/web-core/src/lib/brand-colors.ts` (`ImageResponse` CSS değişkeni okuyamaz; istisna orada yorumlu). Bir test değerleri iki uygulamanın koyu token'larıyla eşler.
3. **İkonlar (iki uygulama):** `apple-icon.tsx` (180x180) ve manifest ikonları `brand-icon/[size]` route'u (192, 512 PNG), hepsi ortak `packages/web-core/src/components/brand-image.tsx` ile `ImageResponse`'tan üretilir. Seçim gerekçesi: depoya ikili dosya girmez, G işareti tek yerde (`BrandMark`) çizilir, renkler tek sabit modülden gelir. `manifest.ts` (`name`, `short_name`, `description`, `start_url: "/"`, `display: "standalone"`, `background_color` ve `theme_color` Gece `--bg`, 192 + 512 ikon) ortak `brandManifest` ile.
4. **Favicon:** `favicon.ico` route'u (48 px PNG içeren ICO), `icon.svg` ile aynı işaret. `proxy.ts` matcher'ı `favicon.ico`, `icon.svg`, `opengraph-image`, `apple-icon`, `brand-icon/`, `manifest.webmanifest` yollarını oturumsuz bırakır (önceden `icon.svg` oturumsuz `/giris`'e yönleniyordu).
5. **Dashboard:** `description` ("Glarus yönetim paneli") ve `robots: { index: false, follow: false }`.
6. **HarbourMark Gece:** halka `stroke-ink-3` (eskisi `navy` koyu temada zeminle aynı renkti), ufuk `accent`, nokta `primary`; şekil, animasyon ve reduced-motion aynı; "turquoise / gold" yorumu düzeltildi.
7. **G-4:** `Wordmark` her yerde tek sürüm: `ink-inv` kutu, `navy` harf (favicon ve `Logo` ile aynı); `dark` yalnız metin renklerini belirler.
8. `frontend-ui` skill'ine kısa not.
9. **Testler** ilgili modülün dosyasında: `brand-colors.test.ts`, `brand-manifest.test.ts` (web-core), `brand-metadata.test.ts` (iki uygulama), `harbour-mark.test.tsx`, e2e `brand.spec.ts` (iki uygulama).

## Kapsam dışı

- Asıl logo seçimi ve yeniden tasarım (Orhan kararı), landing (B2), giriş ekranı metinleri (B3), sekme başlığına konuşma adı, glarus-education sitesi.
- `packages/ui` token adları ve renk paleti.
- Model anahtarları ve model çağrısı.

## Kabul kriterleri

- `pnpm --filter web lint typecheck test build`, `pnpm --filter dashboard-web lint typecheck test build`, `pnpm --filter @hukuk/web-core lint typecheck test`, `pnpm format:check` yeşil.
- `next start` ile oturumsuz: `/opengraph-image`, `/apple-icon`, `/brand-icon/192`, `/brand-icon/512`, `/manifest.webmanifest`, `/icon.svg` 200 ve doğru content-type, `/favicon.ico` 200 `image/x-icon`; `/giris` HTML'inde `description`, `og:image`, `twitter:card`, `apple-touch-icon`, `manifest` var; dashboard `robots` `noindex`.
- G işareti kutusu / sayfa zemini iki temada ≥ 3:1 (hesap PR açıklamasında).
- `git grep -nE "#[0-9a-fA-F]{6}" services/*/src packages/web-core/src` yalnız `theme-color.ts`, `brand-colors.ts`, `icon.svg` ve testlerde bulur.

## Notlar Claude Code için

- Canlıya etkisi: yeni env yok, migration yok.
