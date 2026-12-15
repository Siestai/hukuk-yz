import { ImageResponse } from "next/og";

import { BRAND_COLORS } from "../lib/brand-colors";

/*
 * `ImageResponse` renders JSX with a flex-only CSS subset and no stylesheet: it takes `style`
 * objects and cannot read a CSS variable, so the colors come from BRAND_COLORS (the "Gece" tokens,
 * kept in step by a test). This is the one exception to the no-inline-style rule.
 */
/* eslint-disable no-restricted-syntax -- ImageResponse needs style objects */

/** The G mark (a rounded square, a G and an orange dot) at `size` px, like the app's `Logo`. */
export function BrandMark({ size }: { size: number }) {
    return (
        <div
            style={{
                position: "relative",
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                width: size,
                height: size,
                borderRadius: size * (10 / 44),
                background: BRAND_COLORS.ink,
            }}
        >
            <div
                style={{
                    display: "flex",
                    marginRight: size * 0.06,
                    fontSize: size * (32 / 44),
                    fontWeight: 600,
                    color: BRAND_COLORS.navy,
                }}
            >
                G
            </div>
            <div
                style={{
                    position: "absolute",
                    left: size * (32 / 44),
                    top: size * (29 / 44),
                    width: size * (6 / 44),
                    height: size * (6 / 44),
                    borderRadius: size,
                    background: BRAND_COLORS.primary,
                }}
            />
        </div>
    );
}

/**
 * One cache policy for every generated brand image (the URLs carry no content hash, so one day
 * rather than immutable): apple-icon, brand-icon/[size], opengraph-image and favicon.ico.
 */
export const BRAND_CACHE_CONTROL = "public, max-age=86400";

/** A square PNG icon: the mark on the dark background, with room around it. */
export function brandIconResponse(size: number): ImageResponse {
    return new ImageResponse(
        <div
            style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "center",
                width: size,
                height: size,
                background: BRAND_COLORS.bg,
            }}
        >
            <BrandMark size={Math.round(size * 0.68)} />
        </div>,
        { width: size, height: size, headers: { "Cache-Control": BRAND_CACHE_CONTROL } },
    );
}

const ICO_SIZE = 48;

/** `/favicon.ico`: an ICO file that holds one PNG of the mark (ICO allows PNG entries). */
export async function brandIcoResponse(): Promise<Response> {
    const png = Buffer.from(await brandIconResponse(ICO_SIZE).arrayBuffer());
    const header = Buffer.alloc(22);
    header.writeUInt16LE(1, 2); // type: icon
    header.writeUInt16LE(1, 4); // one image
    header.writeUInt8(ICO_SIZE, 6);
    header.writeUInt8(ICO_SIZE, 7);
    header.writeUInt16LE(1, 10); // color planes
    header.writeUInt16LE(32, 12); // bits per pixel
    header.writeUInt32LE(png.length, 14); // image size
    header.writeUInt32LE(header.length, 18); // image offset
    return new Response(Buffer.concat([header, png]), {
        headers: {
            "Content-Type": "image/x-icon",
            "Cache-Control": BRAND_CACHE_CONTROL,
        },
    });
}
