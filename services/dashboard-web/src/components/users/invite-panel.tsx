"use client";

import { Button, Card, CardContent, Label, Select, Textarea } from "@hukuk/ui";
import { createApiClient } from "@hukuk/web-core/api/client";
import { ApiFailure } from "@hukuk/web-core/api/unwrap";
import { useErrorMessage } from "@hukuk/web-core/hooks/use-error-message";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";

import {
    INVITE_ROLES,
    type InviteResponse,
    type InviteRole,
    inviteUsers,
    MAX_INVITE_ROWS,
    parseInviteLines,
} from "@/lib/users";
import { InviteResult } from "./invite-result";

const isRole = (value: string): value is InviteRole =>
    (INVITE_ROLES as readonly string[]).includes(value);

/** The bulk invitation form: a line per person, a preview of the count, then the links (shown once). */
export function InvitePanel() {
    const t = useTranslations("users.invite");
    const errorMessage = useErrorMessage();
    const router = useRouter();
    const [text, setText] = useState("");
    const [role, setRole] = useState<InviteRole>("user");
    const [pending, setPending] = useState(false);
    const [failure, setFailure] = useState<string>();
    const [result, setResult] = useState<InviteResponse>();
    const draft = useMemo(() => parseInviteLines(text), [text]);
    const tooMany = draft.rows.length + draft.invalid.length > MAX_INVITE_ROWS;
    const canSend = draft.rows.length > 0 && !tooMany && !pending;

    async function send() {
        if (!canSend) return;
        setPending(true);
        setFailure(undefined);
        try {
            setResult(await inviteUsers(createApiClient(), draft.rows, role));
            setText("");
            router.refresh();
        } catch (cause) {
            const failed = cause instanceof ApiFailure ? cause : null;
            setFailure(errorMessage(failed?.code ?? "upstream_unavailable", failed?.params));
        }
        setPending(false);
    }

    return (
        <Card>
            <CardContent className="grid grid-cols-1 gap-4 p-4 md:p-6">
                <div>
                    <h2 className="text-base font-semibold text-ink">{t("title")}</h2>
                    <p className="mt-1 text-sm text-ink-2">{t("help", { max: MAX_INVITE_ROWS })}</p>
                </div>
                <form
                    onSubmit={(event) => {
                        event.preventDefault();
                        void send();
                    }}
                    className="grid grid-cols-1 gap-4"
                    aria-busy={pending}
                >
                    <div className="grid gap-2">
                        <Label htmlFor="invite-lines">{t("lines")}</Label>
                        <Textarea
                            id="invite-lines"
                            value={text}
                            rows={5}
                            placeholder={t("placeholder")}
                            onChange={(event) => setText(event.target.value)}
                            className="min-h-32 font-mono"
                            spellCheck={false}
                        />
                    </div>
                    <div className="grid gap-2 md:max-w-xs">
                        <Label htmlFor="invite-role">{t("role")}</Label>
                        <Select
                            id="invite-role"
                            value={role}
                            onChange={(event) =>
                                isRole(event.target.value) && setRole(event.target.value)
                            }
                        >
                            {INVITE_ROLES.map((value) => (
                                <option key={value} value={value}>
                                    {t(`roles.${value}`)}
                                </option>
                            ))}
                        </Select>
                    </div>
                    <div className="grid gap-1 text-sm" aria-live="polite">
                        <p className="text-ink">
                            {t("preview", {
                                valid: draft.rows.length,
                                invalid: draft.invalid.length,
                            })}
                        </p>
                        {tooMany ? (
                            <p className="text-low">{t("tooMany", { max: MAX_INVITE_ROWS })}</p>
                        ) : null}
                        {draft.invalid.length > 0 ? (
                            <ul className="grid gap-1 text-xs text-low">
                                {draft.invalid.map((line) => (
                                    <li key={line.line} className="wrap-anywhere">
                                        {t("invalidLine", { line: line.line, text: line.text })}
                                    </li>
                                ))}
                            </ul>
                        ) : null}
                    </div>
                    <div role="alert">
                        {failure ? (
                            <p className="rounded-md bg-low-soft px-3 py-2 text-sm text-low">
                                {failure}
                            </p>
                        ) : null}
                    </div>
                    <div>
                        <Button type="submit" disabled={!canSend}>
                            {pending ? t("submitting") : t("submit", { count: draft.rows.length })}
                        </Button>
                    </div>
                </form>
                {result ? <InviteResult result={result} /> : null}
            </CardContent>
        </Card>
    );
}
