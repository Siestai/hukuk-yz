/* eslint-disable no-restricted-syntax -- the one place (with theme-color.ts) a color is written outside the CSS tokens */
/**
 * The "Gece" colors for the places that cannot read a CSS variable: the share image, the app icons
 * (`ImageResponse` renders without a stylesheet) and the web app manifest. Each value is a dark
 * token of the apps' globals.css; brand-colors.test.ts fails if one drifts.
 */
export const BRAND_COLORS = {
    /** `--bg`: image and manifest background, manifest theme color. */
    bg: "#0b0b0c",
    /** `--ink` / `--ink-inv`: the square of the G mark and the headline. */
    ink: "#ededef",
    /** `--ink-2`: secondary text. */
    ink2: "#b9b9bf",
    /** `--navy`: the letter of the G mark. */
    navy: "#0f0f11",
    /** `--primary-bright`: the dot of the G mark. */
    primary: "#ff9e3d",
} as const;
