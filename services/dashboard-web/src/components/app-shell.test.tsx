import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { messages } from "@/i18n/messages";
import { renderWithIntl } from "@/test/intl";
import { AppShell } from "./app-shell";

vi.mock("next/navigation", () => ({
    useRouter: () => ({ replace: vi.fn() }),
    usePathname: () => "/",
}));
vi.mock("@hukuk/web-core/api/client", () => ({ createApiClient: () => ({ POST: vi.fn() }) }));

const user = { display_name: "Baran Yılmaz", role: "reviewer" } as const;

describe("AppShell", () => {
    it("has the side navigation, the mobile bar and the page", () => {
        renderWithIntl(
            <AppShell user={user} pending={3} pendingFiles={null}>
                <p>içerik</p>
            </AppShell>,
        );
        // Both are in the DOM; CSS shows the side navigation from `lg` up and the bar below.
        const side = screen.getByRole("complementary");
        expect(side).toHaveClass("hidden", "lg:flex");
        expect(
            within(side).getByRole("navigation", { name: messages.nav.label }),
        ).toBeInTheDocument();
        expect(within(side).getByText("Baran Yılmaz")).toBeInTheDocument();
        const bar = screen.getByRole("banner");
        expect(bar).toHaveClass("lg:hidden", "sticky");
        expect(within(bar).getByRole("button", { name: messages.nav.menu })).toBeInTheDocument();
        expect(screen.getByText("içerik")).toBeInTheDocument();
    });
});

describe("AppShell pending files", () => {
    it("shows the count next to Dosyalar in the side navigation", () => {
        renderWithIntl(
            <AppShell user={user} pending={3} pendingFiles={7}>
                <p>içerik</p>
            </AppShell>,
        );
        const side = within(screen.getByRole("complementary"));
        expect(side.getByRole("link", { name: /Dosyalar/ })).toHaveTextContent(
            `${messages.nav.pendingFiles}7`,
        );
    });
});

describe("AppShell help", () => {
    it("has tips on the pending count and on the sections that are not ready", () => {
        renderWithIntl(
            <AppShell user={user} pending={3} pendingFiles={null}>
                <p>içerik</p>
            </AppShell>,
        );
        const side = within(screen.getByRole("complementary"));
        for (const topic of [
            messages.nav.pending,
            messages.nav.sources,
            messages.nav.knowledgeBase,
        ]) {
            expect(
                side.getByRole("button", {
                    name: messages.review.queue.help.label.replace("{topic}", topic),
                }),
            ).toBeInTheDocument();
        }
    });

    it("keeps the tips out of the navigation link", () => {
        renderWithIntl(
            <AppShell user={user} pending={3} pendingFiles={null}>
                <p>içerik</p>
            </AppShell>,
        );
        const side = within(screen.getByRole("complementary"));
        expect(
            within(side.getByRole("link", { name: new RegExp(messages.nav.queue) })).queryByRole(
                "button",
            ),
        ).toBeNull();
    });

    it("links the statute review beside the decisions in the side navigation", () => {
        renderWithIntl(
            <AppShell user={user} pending={3} pendingFiles={null}>
                <p>içerik</p>
            </AppShell>,
        );
        const side = within(screen.getByRole("complementary"));
        expect(side.getByRole("link", { name: messages.nav.statutes })).toHaveAttribute(
            "href",
            "/mevzuat",
        );
    });

    it("links the files screen in the side navigation", () => {
        renderWithIntl(
            <AppShell user={user} pending={3} pendingFiles={null}>
                <p>içerik</p>
            </AppShell>,
        );
        const side = within(screen.getByRole("complementary"));
        expect(side.getByRole("link", { name: messages.nav.files })).toHaveAttribute(
            "href",
            "/dosyalar",
        );
    });

    it("explains the statute review in a tip beside its link, not inside it", () => {
        renderWithIntl(
            <AppShell user={user} pending={3} pendingFiles={null}>
                <p>içerik</p>
            </AppShell>,
        );
        const side = within(screen.getByRole("complementary"));
        const tip = side.getByRole("button", { name: `Bilgi: ${messages.nav.statutes}` });
        expect(tip.closest("a")).toBeNull();
    });
});

describe("AppShell users link", () => {
    const side = (role: "admin" | "reviewer") => {
        renderWithIntl(
            <AppShell
                user={{ display_name: "Baran Yılmaz", role }}
                pending={null}
                pendingFiles={null}
            >
                <p>içerik</p>
            </AppShell>,
        );
        return within(screen.getByRole("complementary"));
    };

    it("is in the side navigation for an admin only", () => {
        expect(side("admin").getByRole("link", { name: "Kullanıcılar" })).toHaveAttribute(
            "href",
            "/kullanicilar",
        );
    });

    it("is not there for a reviewer", () => {
        expect(side("reviewer").queryByRole("link", { name: "Kullanıcılar" })).toBeNull();
    });
});

describe("AppShell waitlist link", () => {
    const side = (role: "admin" | "reviewer") => {
        renderWithIntl(
            <AppShell
                user={{ display_name: "Baran Yılmaz", role }}
                pending={null}
                pendingFiles={null}
            >
                <p>içerik</p>
            </AppShell>,
        );
        return within(screen.getByRole("complementary"));
    };

    it("is in the side navigation for an admin", () => {
        expect(side("admin").getByRole("link", { name: "Bekleme listesi" })).toHaveAttribute(
            "href",
            "/bekleme-listesi",
        );
    });

    it("is not there for a reviewer", () => {
        expect(side("reviewer").queryByRole("link", { name: "Bekleme listesi" })).toBeNull();
    });
});

describe("AppShell feedback link", () => {
    const side = (role: "admin" | "reviewer") => {
        renderWithIntl(
            <AppShell
                user={{ display_name: "Baran Yılmaz", role }}
                pending={null}
                pendingFiles={null}
            >
                <p>içerik</p>
            </AppShell>,
        );
        return within(screen.getByRole("complementary"));
    };

    it("is in the side navigation for an admin", () => {
        expect(side("admin").getByRole("link", { name: "Geri bildirimler" })).toHaveAttribute(
            "href",
            "/geri-bildirim",
        );
    });

    it("is not there for a reviewer", () => {
        expect(side("reviewer").queryByRole("link", { name: "Geri bildirimler" })).toBeNull();
    });
});
