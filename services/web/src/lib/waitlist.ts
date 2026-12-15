import type { components } from "@hukuk/web-core/api/schema";

export type Profession = components["schemas"]["WaitlistRequest"]["profession"];

export const PROFESSIONS = [
    "mali_musavir",
    "ik_uzmani",
    "avukat",
    "diger",
] as const satisfies readonly Profession[];

export type WaitlistValues = {
    fullName: string;
    email: string;
    profession: string;
    city: string;
    consent: boolean;
};

export type WaitlistField = "fullName" | "email" | "profession" | "city" | "consent";

// The same sanity check as the API's (one "@", no spaces, a dot in the domain): the API decides.
const EMAIL = /^[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+$/;
const MIN_NAME = 2;
const MAX_NAME = 120;
const MAX_CITY = 80;
const MAX_EMAIL = 254;

const isProfession = (value: string): value is Profession =>
    (PROFESSIONS as readonly string[]).includes(value);

/** The fields that cannot be sent as they are, so the form can say which before it asks the API. */
export function invalidFields(values: WaitlistValues): WaitlistField[] {
    const name = values.fullName.trim();
    const city = values.city.trim();
    const email = values.email.trim();
    const bad: WaitlistField[] = [];
    if (name.length < MIN_NAME || name.length > MAX_NAME) bad.push("fullName");
    if (email.length > MAX_EMAIL || !EMAIL.test(email)) bad.push("email");
    if (!isProfession(values.profession)) bad.push("profession");
    if (city.length < MIN_NAME || city.length > MAX_CITY) bad.push("city");
    if (!values.consent) bad.push("consent");
    return bad;
}

/** The request body; only for values that passed `invalidFields`. */
export function waitlistBody(
    values: WaitlistValues,
    honeypot: string,
    consentVersion: string,
): components["schemas"]["WaitlistRequest"] {
    return {
        full_name: values.fullName.trim(),
        email: values.email.trim(),
        profession: values.profession as Profession,
        city: values.city.trim(),
        consent: true,
        consent_version: consentVersion,
        website: honeypot,
    };
}
