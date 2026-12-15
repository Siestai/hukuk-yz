import { authProxy } from "@hukuk/web-core/lib/auth-proxy";
import type { NextRequest } from "next/server";

// Pages only: static assets never reach this function. The API proxy has its own route handler.
export const config = {
    matcher: [
        {
            source: "/((?!api/|healthz$|_next/static|_next/image|favicon.ico).*)",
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
