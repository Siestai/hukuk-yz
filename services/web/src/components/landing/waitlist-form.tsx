"use client";

import { Button, Input, Label, Select } from "@hukuk/ui";
import { createApiClient } from "@hukuk/web-core/api/client";
import { apiError } from "@hukuk/web-core/api/errors";
import { useErrorMessage } from "@hukuk/web-core/hooks/use-error-message";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useId, useState } from "react";

import {
    invalidFields,
    PROFESSIONS,
    waitlistBody,
    type WaitlistField,
    type WaitlistValues,
} from "@/lib/waitlist";

const EMPTY: WaitlistValues = { fullName: "", email: "", profession: "", city: "", consent: false };

function Field({
    label,
    error,
    children,
}: {
    label: string;
    error: string | null;
    /** Gets the ids the label and the error need: `(id, errorId)`. */
    children: (id: string, errorId: string | undefined) => ReactNode;
}) {
    const id = useId();
    const errorId = `${id}-error`;
    return (
        <div className="grid gap-1.5">
            <Label htmlFor={id}>{label}</Label>
            {children(id, error ? errorId : undefined)}
            <p id={errorId} className="text-sm text-low">
                {error}
            </p>
        </div>
    );
}

/**
 * The waitlist form of the landing page. The success message lives in a `role="status"` region that
 * is always in the page, so a screen reader announces the text when it appears. `website` is the
 * honeypot: invisible and hidden from assistive technology, so only a bot fills it.
 */
export function WaitlistForm({ consentVersion }: { consentVersion: string }) {
    const t = useTranslations("landing.waitlist.form");
    const errorMessage = useErrorMessage();
    const router = useRouter();
    const [values, setValues] = useState<WaitlistValues>(EMPTY);
    const [honeypot, setHoneypot] = useState("");
    const [bad, setBad] = useState<WaitlistField[]>([]);
    const [pending, setPending] = useState(false);
    const [sent, setSent] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const consentId = useId();
    const honeypotId = useId();

    const set = <K extends keyof WaitlistValues>(key: K, value: WaitlistValues[K]) =>
        setValues((current) => ({ ...current, [key]: value }));
    const problem = (field: WaitlistField) => (bad.includes(field) ? t(`errors.${field}`) : null);

    async function onSubmit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (pending) return;
        const invalid = invalidFields(values);
        setBad(invalid);
        setError(null);
        if (invalid.length > 0) return;
        setPending(true);
        try {
            const { response, error: body } = await createApiClient().POST("/waitlist", {
                body: waitlistBody(values, honeypot, consentVersion),
            });
            if (response.ok) {
                setSent(true);
                setValues(EMPTY);
                setPending(false);
                return;
            }
            const { code, params } = apiError(body);
            // The text version changed while the page was open: fetch the current one, or every
            // retry would send the same stale version and get the same 409.
            if (response.status === 409 && code === "waitlist_version_mismatch") router.refresh();
            setError(errorMessage(code, params));
        } catch {
            setError(errorMessage("upstream_unavailable"));
        }
        setPending(false);
    }

    return (
        <div className="grid gap-4">
            <p
                role="status"
                className={
                    sent
                        ? "rounded-card border border-line bg-high-soft p-4 text-base text-high"
                        : undefined
                }
            >
                {sent ? t("success") : null}
            </p>
            {sent ? null : (
                <form
                    onSubmit={onSubmit}
                    noValidate
                    aria-label={t("label")}
                    aria-busy={pending}
                    className="grid grid-cols-1 gap-4"
                >
                    <div role="alert">
                        {error ? (
                            <p className="rounded-md bg-low-soft px-3 py-2 text-sm text-low">
                                {error}
                            </p>
                        ) : null}
                    </div>
                    <Field label={t("fullName")} error={problem("fullName")}>
                        {(id, errorId) => (
                            <Input
                                id={id}
                                className="md:text-base lg:text-sm"
                                name="full_name"
                                autoComplete="name"
                                maxLength={120}
                                value={values.fullName}
                                onChange={(event) => set("fullName", event.target.value)}
                                aria-invalid={bad.includes("fullName")}
                                aria-describedby={errorId}
                            />
                        )}
                    </Field>
                    <Field label={t("email")} error={problem("email")}>
                        {(id, errorId) => (
                            <Input
                                id={id}
                                className="md:text-base lg:text-sm"
                                name="email"
                                type="email"
                                inputMode="email"
                                autoComplete="email"
                                maxLength={254}
                                value={values.email}
                                onChange={(event) => set("email", event.target.value)}
                                aria-invalid={bad.includes("email")}
                                aria-describedby={errorId}
                            />
                        )}
                    </Field>
                    <Field label={t("profession")} error={problem("profession")}>
                        {(id, errorId) => (
                            <Select
                                id={id}
                                className="md:text-base lg:text-sm"
                                name="profession"
                                value={values.profession}
                                onChange={(event) => set("profession", event.target.value)}
                                aria-invalid={bad.includes("profession")}
                                aria-describedby={errorId}
                            >
                                <option value="">{t("professionPlaceholder")}</option>
                                {PROFESSIONS.map((profession) => (
                                    <option key={profession} value={profession}>
                                        {t(`professions.${profession}`)}
                                    </option>
                                ))}
                            </Select>
                        )}
                    </Field>
                    <Field label={t("city")} error={problem("city")}>
                        {(id, errorId) => (
                            <Input
                                id={id}
                                className="md:text-base lg:text-sm"
                                name="city"
                                autoComplete="address-level2"
                                maxLength={80}
                                value={values.city}
                                onChange={(event) => set("city", event.target.value)}
                                aria-invalid={bad.includes("city")}
                                aria-describedby={errorId}
                            />
                        )}
                    </Field>
                    <div className="grid gap-1">
                        <div className="flex items-start gap-3">
                            <input
                                id={consentId}
                                type="checkbox"
                                name="consent"
                                checked={values.consent}
                                onChange={(event) => set("consent", event.target.checked)}
                                aria-invalid={bad.includes("consent")}
                                aria-describedby={
                                    bad.includes("consent") ? `${consentId}-error` : undefined
                                }
                                className="mt-3 size-5 shrink-0 accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                            />
                            <Label
                                htmlFor={consentId}
                                className="flex min-h-11 flex-1 items-center text-base leading-snug"
                            >
                                <span>
                                    {t.rich("consent", {
                                        link: (chunks) => (
                                            <Link
                                                href="/kvkk"
                                                target="_blank"
                                                rel="noopener"
                                                className="rounded-sm underline underline-offset-4 focus-visible:outline-2 focus-visible:outline-primary"
                                            >
                                                {chunks}
                                            </Link>
                                        ),
                                    })}
                                </span>
                            </Label>
                        </div>
                        <p id={`${consentId}-error`} className="text-sm text-low">
                            {problem("consent")}
                        </p>
                    </div>
                    <div aria-hidden="true" inert className="sr-only">
                        <label htmlFor={honeypotId}>{t("honeypot")}</label>
                        <input
                            id={honeypotId}
                            name="website"
                            type="text"
                            tabIndex={-1}
                            autoComplete="off"
                            maxLength={500}
                            value={honeypot}
                            onChange={(event) => setHoneypot(event.target.value)}
                        />
                    </div>
                    <Button type="submit" size="lg" disabled={pending}>
                        {pending ? t("submitting") : t("submit")}
                    </Button>
                </form>
            )}
        </div>
    );
}
