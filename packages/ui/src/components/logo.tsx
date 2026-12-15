import type * as React from "react";

type LogoProps = Omit<React.ComponentProps<"svg">, "aria-label"> & { label: string };

/**
 * Glarus mark: a rounded square with a G and an orange dot (the full stop that ends a
 * sentence), the same mark as the chat app's wordmark (`services/web/src/components/wordmark.tsx`).
 * Drawn like the chat's dark-column variant (light square, dark G) from the app's tokens
 * (`ink-inv`, `navy`, `primary-bright`). `label` is the
 * translated accessible name.
 */
function Logo({ label, ...props }: LogoProps) {
    return (
        <svg viewBox="0 0 44 44" role="img" aria-label={label} {...props}>
            <rect width="44" height="44" rx="10" className="fill-ink-inv" />
            <text
                x="21"
                y="33"
                textAnchor="middle"
                fontSize="32"
                fontWeight="600"
                className="fill-navy"
            >
                G
            </text>
            <circle cx="35" cy="32" r="3" className="fill-primary-bright" />
        </svg>
    );
}

export { Logo };
