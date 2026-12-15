"use client";

import { Button, Input, Label } from "@hukuk/ui";
import { createApiClient } from "@hukuk/web-core/api/client";
import { apiError } from "@hukuk/web-core/api/errors";
import { PasswordInput } from "@hukuk/web-core/components/password-input";
import { useErrorMessage } from "@hukuk/web-core/hooks/use-error-message";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { type FormEvent, useRef, useState } from "react";

import { MIN_PASSWORD_LENGTH, passwordProblem } from "@/lib/invite";

const ERROR_ID = "invite-error";

/** The password form behind an invitation link; on success the user is signed in and goes to `/`. */
export function InviteForm({
    token,
    email,
    displayName,
}: {
    token: string;
    email: string;
    displayName: string;
}) {
    const t = useTranslations("invite");
    const errorMessage = useErrorMessage();
    const router = useRouter();
    const passwordRef = useRef<HTMLInputElement>(null);
    const repeatRef = useRef<HTMLInputElement>(null);
    const [pending, setPending] = useState(false);
    const [reveal, setReveal] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [invalid, setInvalid] = useState(false);

    function fail(message: string, field: "password" | "repeat" | null) {
        setError(message);
        setInvalid(field !== null);
        if (field === "password") passwordRef.current?.focus();
        if (field === "repeat") repeatRef.current?.focus();
    }

    async function onSubmit(event: FormEvent<HTMLFormElement>) {
        event.preventDefault();
        if (pending) return;
        const password = passwordRef.current?.value ?? "";
        const problem = passwordProblem(password, repeatRef.current?.value ?? "");
        if (problem) {
            fail(
                t(problem, { min: MIN_PASSWORD_LENGTH }),
                problem === "tooShort" ? "password" : "repeat",
            );
            return;
        }
        setReveal(false);
        setPending(true);
        setError(null);
        setInvalid(false);
        try {
            const { response, error: body } = await createApiClient().POST("/auth/invite/{token}", {
                params: { path: { token } },
                body: { password },
            });
            if (response.ok) {
                router.replace("/");
                return;
            }
            const { code } = apiError(body);
            // A link that stopped working (used in another tab, revoked): the page shows that.
            if (code === "invite_invalid") router.refresh();
            fail(
                code === "validation_error"
                    ? t("tooShort", { min: MIN_PASSWORD_LENGTH })
                    : errorMessage(code),
                code === "validation_error" ? "password" : null,
            );
        } catch {
            fail(errorMessage("upstream_unavailable"), null);
        }
        setPending(false);
    }

    return (
        <form onSubmit={onSubmit} noValidate className="grid grid-cols-1 gap-5" aria-busy={pending}>
            <div role="alert">
                {error ? (
                    <p id={ERROR_ID} className="rounded-md bg-low-soft px-3 py-2 text-sm text-low">
                        {error}
                    </p>
                ) : null}
            </div>
            <div className="grid gap-2">
                <Label htmlFor="invite-name">{t("name")}</Label>
                <Input
                    id="invite-name"
                    value={displayName}
                    readOnly
                    className="h-11 wrap-anywhere md:text-base"
                />
            </div>
            <div className="grid gap-2">
                <Label htmlFor="invite-email">{t("email")}</Label>
                <Input
                    id="invite-email"
                    type="email"
                    autoComplete="username"
                    value={email}
                    readOnly
                    className="h-11 md:text-base"
                />
            </div>
            <div className="grid gap-2">
                <Label htmlFor="invite-password">{t("password")}</Label>
                <PasswordInput
                    id="invite-password"
                    name="password"
                    autoComplete="new-password"
                    inputRef={passwordRef}
                    reveal={reveal}
                    onRevealChange={setReveal}
                    invalid={invalid}
                    describedBy={error ? `${ERROR_ID} invite-hint` : "invite-hint"}
                />
                <p id="invite-hint" className="text-sm text-ink-2">
                    {t("hint", { min: MIN_PASSWORD_LENGTH })}
                </p>
            </div>
            <div className="grid gap-2">
                <Label htmlFor="invite-repeat">{t("repeat")}</Label>
                <PasswordInput
                    id="invite-repeat"
                    name="repeat"
                    autoComplete="new-password"
                    inputRef={repeatRef}
                    reveal={reveal}
                    onRevealChange={setReveal}
                    invalid={invalid}
                    describedBy={error ? ERROR_ID : undefined}
                />
            </div>
            <Button type="submit" size="lg" className="h-11" disabled={pending}>
                {pending ? t("submitting") : t("submit")}
            </Button>
        </form>
    );
}
