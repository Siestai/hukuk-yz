import { join } from "node:path";

import { staticSecurityHeaders } from "@hukuk/web-core/lib/security-headers";
import type { NextConfig } from "next";
import createNextIntlPlugin from "next-intl/plugin";

const withNextIntl = createNextIntlPlugin("./src/i18n/request.ts");

const config: NextConfig = {
    output: "standalone",
    // The chat answer is an event stream: gzip in the Next server would hold the steps back.
    compress: false,
    outputFileTracingRoot: join(import.meta.dirname, "../.."),
    transpilePackages: ["@hukuk/ui", "@hukuk/web-core"],
    // The repo's AGENTS.md and .claude/skills are the agent guidance; no generated copies.
    agentRules: false,
    headers: async () => [
        { source: "/:path*", headers: staticSecurityHeaders() },
        // The invitation link is a credential: no outgoing request may carry it as referrer.
        // Listed after the general rule, so its Referrer-Policy wins.
        { source: "/davet/:path*", headers: [{ key: "Referrer-Policy", value: "no-referrer" }] },
    ],
};

export default withNextIntl(config);
