/**
 * The browser chrome color of a phone (`<meta name="theme-color">`) per color scheme: the
 * `--surface` token of the dashboard theme in src/app/globals.css (dark, then the light override),
 * the color of the mobile top bar. A meta tag cannot read a CSS variable, so the values are
 * repeated here once; theme-color.test.ts fails if they drift.
 */
export const THEME_COLORS = [
    // eslint-disable-next-line no-restricted-syntax -- the one place a color is written outside the tokens
    { media: "(prefers-color-scheme: dark)", color: "#141416" },
    // eslint-disable-next-line no-restricted-syntax -- the one place a color is written outside the tokens
    { media: "(prefers-color-scheme: light)", color: "#fafafa" },
];
