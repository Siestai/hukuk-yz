import { brandIconResponse } from "@hukuk/web-core/components/brand-image";
import { MANIFEST_ICON_SIZES } from "@hukuk/web-core/lib/brand-manifest";
import type { NextRequest } from "next/server";

// The icons the web app manifest points at (192 and 512 px PNG).
export async function GET(_request: NextRequest, ctx: { params: Promise<{ size: string }> }) {
    const { size } = await ctx.params;
    const px = MANIFEST_ICON_SIZES.find((allowed) => String(allowed) === size);
    if (px === undefined) return new Response(null, { status: 404 });
    return brandIconResponse(px);
}
