import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderWithIntl } from "@/test/intl";
import {
    Different,
    Faq,
    Hero,
    LandingFooter,
    LandingHeader,
    SampleAnswer,
    Steps,
    Trust,
    WAITLIST_ID,
    WaitlistClosed,
    WaitlistFrame,
} from "./landing-sections";

describe("LandingHeader", () => {
    it("offers the login to a visitor and the way back to the chat to a signed-in user", () => {
        const { unmount } = renderWithIntl(<LandingHeader signedIn={false} />);
        expect(screen.getByRole("link", { name: "Giriş yap" })).toHaveAttribute("href", "/giris");
        expect(screen.queryByRole("link", { name: "Sohbete dön" })).toBeNull();
        unmount();
        renderWithIntl(<LandingHeader signedIn />);
        expect(screen.getByRole("link", { name: "Sohbete dön" })).toHaveAttribute("href", "/");
        expect(screen.queryByRole("link", { name: "Giriş yap" })).toBeNull();
    });
});

describe("Hero", () => {
    it("has the page's only h1 and a button that goes to the waitlist section", () => {
        renderWithIntl(<Hero />);
        expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
        expect(screen.getByRole("link", { name: "Bekleme listesine katıl" })).toHaveAttribute(
            "href",
            `#${WAITLIST_ID}`,
        );
    });
});

describe("the content sections", () => {
    it("lists three differences and three steps, each with a heading and a text", () => {
        renderWithIntl(
            <>
                <Different />
                <Steps />
            </>,
        );
        const [different, steps] = screen.getAllByRole("list");
        expect(within(different as HTMLElement).getAllByRole("heading", { level: 3 })).toHaveLength(
            3,
        );
        expect(within(steps as HTMLElement).getAllByRole("listitem")).toHaveLength(3);
        expect(screen.getByRole("heading", { name: "Her cevapta kaynak ve madde" })).toBeVisible();
        expect(screen.getByRole("heading", { name: "Soruyu yazın" })).toBeVisible();
    });

    it("keeps to the product's facts: no unproved big numbers, customers or partner names", () => {
        const { container } = renderWithIntl(
            <>
                <Hero />
                <Different />
                <Steps />
                <SampleAnswer />
                <Trust />
                <Faq />
                <WaitlistFrame>
                    <WaitlistClosed />
                </WaitlistFrame>
                <LandingFooter signedIn={false} />
            </>,
        );
        const text = container.textContent ?? "";
        expect(text).not.toMatch(/binlerce|yüzlerce|müşteri|%\s?\d|\d{3,}\s*(karar|kullanıcı)/i);
        expect(text).not.toMatch(/Orhan|Baran|İbrahim/);
    });
});

describe("SampleAnswer", () => {
    it("says it is a sample, not a chat output, and cites the real article", () => {
        renderWithIntl(<SampleAnswer />);
        const card = screen.getByRole("figure");
        expect(within(card).getByText("Örnek görünüm")).toBeVisible();
        expect(card).toHaveTextContent("Gerçek bir sohbet çıktısı değildir");
        expect(card).toHaveTextContent("4857 sayılı İş Kanunu, m.17 (Süreli fesih)");
        expect(card).toHaveTextContent(/2 hafta.*4 hafta.*6 hafta.*8 hafta/);
        expect(card).toHaveTextContent(
            "Üç yıldan fazla çalışmış işçi için ihbar süresi 8 haftadır.",
        );
    });
});

describe("Trust", () => {
    it("states the limits and links the privacy notice", () => {
        renderWithIntl(<Trust />);
        expect(screen.getByRole("heading", { name: "Hukuki görüş değildir" })).toBeVisible();
        expect(screen.getByRole("heading", { name: "Kişisel veri yazmayın" })).toBeVisible();
        expect(screen.getByText(/Sunucularımız Avrupa Birliği'ndedir/)).toBeVisible();
        expect(screen.getByRole("link", { name: "Aydınlatma Metni'ni okuyun" })).toHaveAttribute(
            "href",
            "/kvkk",
        );
    });
});

describe("Faq", () => {
    it("answers the questions of the brief, one native disclosure each", () => {
        const { container } = renderWithIntl(<Faq />);
        expect(container.querySelectorAll("details")).toHaveLength(5);
        expect(screen.getByText("Ücretli mi?")).toBeVisible();
        expect(container).toHaveTextContent("Beta süresince ücretsizdir");
        expect(container).toHaveTextContent("davetle ilerliyor; açık kayıt yok");
        expect(container).toHaveTextContent("Hayır. Glarus bir araştırma yardımcısıdır");
    });
});

describe("the waitlist frame", () => {
    it("is the target of the hero button and shows the 'soon' note when the form is off", () => {
        const view = renderWithIntl(
            <WaitlistFrame>
                <WaitlistClosed />
            </WaitlistFrame>,
        );
        expect(view.container.querySelector(`#${WAITLIST_ID}`)).not.toBeNull();
        expect(screen.getByText("Bekleme listesi yakında açılıyor")).toBeVisible();
        expect(screen.queryByRole("form")).toBeNull();
    });
});

describe("LandingFooter", () => {
    it("links the terms, the privacy notice and, for a visitor, the login", () => {
        const { unmount } = renderWithIntl(<LandingFooter signedIn={false} />);
        expect(screen.getByRole("link", { name: "Kullanım Şartları" })).toHaveAttribute(
            "href",
            "/kullanim-sartlari",
        );
        expect(screen.getByRole("link", { name: "Aydınlatma Metni" })).toHaveAttribute(
            "href",
            "/kvkk",
        );
        expect(screen.getByRole("link", { name: "Giriş yap" })).toHaveAttribute("href", "/giris");
        unmount();
        renderWithIntl(<LandingFooter signedIn />);
        expect(screen.queryByRole("link", { name: "Giriş yap" })).toBeNull();
        expect(screen.getByRole("link", { name: "Aydınlatma Metni" })).toBeVisible();
    });
});
