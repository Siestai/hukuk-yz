import { authProxy } from "@hukuk/web-core/lib/auth-proxy";
import type { NextRequest } from "next/server";

// Pages only: static assets and the brand files (share image, icons, manifest) never reach this
// function, so a browser or a link preview gets them without a session. The API proxy has its own route handler.
// The brand paths are anchored (`$`) so only those exact files skip it: `/icon.svgx` or `/brand-icon`
// still get auth. A skipped path gets no CSP header either, which is fine for these static images and JSON.
export const config = {
    matcher: [
        {
            source: "/((?!api/|healthz$|_next/static|_next/image|opengraph-image$|apple-icon$|icon\\.svg$|manifest\\.webmanifest$|brand-icon/(?:192|512)$|favicon\\.ico$).*)",
            missing: [
                { type: "header", key: "next-router-prefetch" },
                { type: "header", key: "purpose", value: "prefetch" },
            ],
        },
    ],
};

// Wrapped on purpose: Next calls the proxy as `(request, event)`, and passing `authProxy`
// directly hands the event to its `publicPaths` parameter (every page then fails with a 500).
export const proxy = (request: NextRequest) => authProxy(request);
