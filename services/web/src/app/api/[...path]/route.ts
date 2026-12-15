import { createApiProxy } from "@hukuk/web-core/lib/api-proxy";
import { frameHeaders } from "@hukuk/web-core/lib/security-headers";

// The chat, the login, the statute article the basis viewer reads and the waitlist form of the
// landing page (`waitlist` is the POST, `waitlist/status` the open flag); nothing is framed.
const forward = createApiProxy({
    allowedPrefixes: ["auth/", "chat/", "statutes/"],
    allowedPaths: ["waitlist", "waitlist/status"],
    frameHeaders: () => frameHeaders(false),
});

export const GET = forward;
export const POST = forward;
export const PUT = forward;
export const DELETE = forward;
