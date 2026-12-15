// @vitest-environment node
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";

import { authProxy } from "./auth-proxy";

const get = (path: string, cookie?: string) =>
    authProxy(
        new NextRequest(`http://localhost:3000${path}`, {
            headers: cookie ? { cookie } : {},
        }),
    );
const session = "hukuk_session=abc";
const target = (response: Response) => {
    const location = new URL(response.headers.get("location") ?? "", "http://x.invalid");
    return location.pathname + location.search;
};

describe("authProxy", () => {
    it("sends a request without a session to /giris", () => {
        const response = get("/");
        expect(response.status).toBe(307);
        expect(target(response)).toBe("/giris");
    });

    it("keeps the intended path in ?next=", () => {
        const response = get("/inceleme?band=high");
        expect(target(response)).toBe(`/giris?next=${encodeURIComponent("/inceleme?band=high")}`);
    });

    it("lets the login page and the stale-session route through without a session", () => {
        for (const path of ["/giris", "/oturum-sonu"]) {
            const response = get(path);
            expect(response.status).toBe(200);
            expect(response.headers.get("location")).toBeNull();
        }
    });

    it("lets the public paths of an app through without a session, and only those", () => {
        const open = (path: string) =>
            authProxy(new NextRequest(`http://localhost:3000${path}`), ["/kvkk"]);
        expect(open("/kvkk").status).toBe(200);
        expect(open("/kvkk").headers.get("location")).toBeNull();
        expect(target(open("/kvkk/x"))).toBe(`/giris?next=${encodeURIComponent("/kvkk/x")}`);
        for (const path of ["/kvkkfoo", "/kvkk-x"]) {
            expect(target(open(path))).toBe(`/giris?next=${encodeURIComponent(path)}`);
        }
        expect(target(open("/"))).toBe("/giris");
    });

    it("treats a public path ending in / as a prefix, and only below the slash", () => {
        const open = (path: string) =>
            authProxy(new NextRequest(`http://localhost:3000${path}`), ["/davet/"]);
        expect(open("/davet/abc").headers.get("location")).toBeNull();
        for (const path of ["/davet", "/davetx", "/x/davet/abc"]) {
            expect(target(open(path))).toBe(`/giris?next=${encodeURIComponent(path)}`);
        }
    });

    it("sends a signed-in user from /giris to /", () => {
        const response = get("/giris", session);
        expect(response.status).toBe(307);
        expect(target(response)).toBe("/");
    });

    it("lets a signed-in user through", () => {
        expect(get("/", session).status).toBe(200);
    });

    it("sends / to the signed-out home when the app has one, and only without a session", () => {
        const home = (path: string, cookie?: string) =>
            authProxy(
                new NextRequest(`http://localhost:3000${path}`, {
                    headers: cookie ? { cookie } : {},
                }),
                ["/tanitim"],
                { signedOutHome: "/tanitim" },
            );
        for (const path of ["/", "/?utm_source=x"]) {
            const response = home(path);
            expect(response.status).toBe(307);
            expect(target(response)).toBe("/tanitim");
            expect(response.headers.get("content-security-policy")).toBeTruthy();
        }
        // Signed in: the chat; the other protected paths still go to /giris.
        expect(home("/", session).status).toBe(200);
        expect(home("/", session).headers.get("location")).toBeNull();
        expect(target(home("/konusmalar/1"))).toBe(
            `/giris?next=${encodeURIComponent("/konusmalar/1")}`,
        );
        expect(home("/tanitim").status).toBe(200);
        expect(home("/tanitim", session).status).toBe(200);
    });

    it("keeps sending / to /giris when no signed-out home is given (the dashboard)", () => {
        for (const publicPaths of [undefined, ["/kvkk"]]) {
            const response = authProxy(new NextRequest("http://localhost:3000/"), publicPaths);
            expect(target(response)).toBe("/giris");
        }
        expect(target(get("/?x=1"))).toBe(`/giris?next=${encodeURIComponent("/?x=1")}`);
    });

    it("sets a CSP whose script nonce is passed to the page and differs per request", () => {
        const [a, b] = [get("/giris"), get("/giris")];
        const csp = a.headers.get("content-security-policy") ?? "";
        const nonce = /'nonce-([^']+)'/.exec(csp)?.[1];
        expect(nonce).toBeTruthy();
        expect(a.headers.get("x-middleware-request-x-nonce")).toBe(nonce);
        expect(b.headers.get("content-security-policy")).not.toBe(csp);
    });
});
