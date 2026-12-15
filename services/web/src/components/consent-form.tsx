"use client";

import { Button, Label } from "@hukuk/ui";
import { createApiClient } from "@hukuk/web-core/api/client";
import { apiError } from "@hukuk/web-core/api/errors";
import { useErrorMessage } from "@hukuk/web-core/hooks/use-error-message";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { type FormEvent, useId, useState } from "react";

import { LegalLinks } from "./legal-links";

function Check({
    checked,
    onChange,
    label,
}: {
    checked: boolean;
    onChange: (checked: boolean) => void;
    label: string;
}) {
    const id = useId();
    return (
        <div className="flex items-center gap-3">
            <input
                id={id}
                type="checkbox"
                checked={checked}
                onChange={(event) => onChange(event.target.checked)}
                className="size-5 shrink-0 accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
            />
            <Label
                htmlFor={id}
                className="flex min-h-11 flex-1 items-center text-base leading-snug"
            >
                {label}
            </Label>
        </div>
    );
}

/** The once-only consent: both boxes must be ticked; `version` is the text version the page shows. */
export function ConsentForm({ version }: { version: string }) {
    const t = useTranslations("consent");
    const errorMessage = useErrorMessage();
    const router = useRouter();
    const [terms, setTerms] = useState(false);
    const [privacy, setPrivacy] = useState(false);
    const [pending, setPending] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const hintId = useId();
    const locked = !terms || !privacy || pending;

    async function onSubmit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (!terms || !privacy || pending) return;
        setPending(true);
        setError(null);
        try {
            const { response, error: body } = await createApiClient().POST("/auth/accept-terms", {
                body: { version },
            });
            if (response.ok) {
                router.replace("/");
                return;
            }
            const { code } = apiError(body);
            // The text version changed while the page was open: fetch the current one from the
            // server, or every retry would send the same stale version and get the same 409.
            if (response.status === 409 && code === "terms_version_mismatch") router.refresh();
            setError(errorMessage(code));
        } catch {
            setError(errorMessage("upstream_unavailable"));
        }
        setPending(false);
    }

    return (
        <form onSubmit={onSubmit} className="grid grid-cols-1 gap-5" aria-busy={pending}>
            <div role="alert">
                {error ? (
                    <p className="rounded-md bg-low-soft px-3 py-2 text-sm text-low">{error}</p>
                ) : null}
            </div>
            <div className="grid gap-1">
                <p className="text-sm font-medium text-ink">{t("readTexts")}</p>
                <LegalLinks />
            </div>
            <fieldset className="grid gap-1">
                <legend className="sr-only">{t("checks")}</legend>
                <Check checked={terms} onChange={setTerms} label={t("termsCheck")} />
                <Check checked={privacy} onChange={setPrivacy} label={t("privacyCheck")} />
            </fieldset>
            <Button
                type="submit"
                size="lg"
                disabled={locked}
                aria-describedby={!terms || !privacy ? hintId : undefined}
            >
                {pending ? t("submitting") : t("submit")}
            </Button>
            <p id={hintId} className="sr-only">
                {t("submitHint")}
            </p>
        </form>
    );
}
