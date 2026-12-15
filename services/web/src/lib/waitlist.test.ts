import { describe, expect, it } from "vitest";

import { invalidFields, waitlistBody, type WaitlistValues } from "./waitlist";

const valid: WaitlistValues = {
    fullName: "Ayşe Yılmaz",
    email: "ayse@example.test",
    profession: "mali_musavir",
    city: "Ankara",
    consent: true,
};

describe("invalidFields", () => {
    it("accepts a complete form", () => {
        expect(invalidFields(valid)).toEqual([]);
    });

    it.each([
        [{ fullName: "  a " }, "fullName"],
        [{ fullName: "x".repeat(121) }, "fullName"],
        [{ email: "yok" }, "email"],
        [{ email: "a b@example.test" }, "email"],
        [{ email: "a@b" }, "email"],
        [{ email: `${"a".repeat(250)}@x.test` }, "email"],
        [{ profession: "" }, "profession"],
        [{ profession: "doktor" }, "profession"],
        [{ city: " " }, "city"],
        [{ city: "x".repeat(81) }, "city"],
        [{ consent: false }, "consent"],
    ] as const)("rejects %j as %s", (change, field) => {
        expect(invalidFields({ ...valid, ...change })).toEqual([field]);
    });

    it("lists every bad field in form order", () => {
        expect(
            invalidFields({ fullName: "", email: "", profession: "", city: "", consent: false }),
        ).toEqual(["fullName", "email", "profession", "city", "consent"]);
    });

    it("trims before it checks", () => {
        expect(invalidFields({ ...valid, fullName: "  Ay  ", email: "  a@b.cd " })).toEqual([]);
    });
});

describe("waitlistBody", () => {
    it("trims, sends the consent and the text version, and carries the honeypot", () => {
        expect(
            waitlistBody(
                { ...valid, fullName: " Ayşe Yılmaz ", email: " ayse@example.test " },
                "",
                "v1",
            ),
        ).toEqual({
            full_name: "Ayşe Yılmaz",
            email: "ayse@example.test",
            profession: "mali_musavir",
            city: "Ankara",
            consent: true,
            consent_version: "v1",
            website: "",
        });
    });
});
