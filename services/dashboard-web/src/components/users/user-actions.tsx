"use client";

import { Button, Dialog, DialogActions } from "@hukuk/ui";
import { createApiClient } from "@hukuk/web-core/api/client";
import { ApiFailure } from "@hukuk/web-core/api/unwrap";
import { useErrorMessage } from "@hukuk/web-core/hooks/use-error-message";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";

import { type AdminUser, canReinvite, deactivateUser, reinviteUser } from "@/lib/users";
import { InviteLink } from "./invite-link";

/** The row actions of one user: a new link (shown once, here) and switching the account off. */
export function UserActions({ user, isSelf }: { user: AdminUser; isSelf: boolean }) {
    const t = useTranslations("users.actions");
    const errorMessage = useErrorMessage();
    const router = useRouter();
    const [busy, setBusy] = useState(false);
    const [confirming, setConfirming] = useState(false);
    const [link, setLink] = useState<{ url: string; bare: boolean }>();
    const [failure, setFailure] = useState<string>();
    const deactivateRef = useRef<HTMLButtonElement>(null);

    async function run(action: () => Promise<void>) {
        setBusy(true);
        setFailure(undefined);
        try {
            await action();
        } catch (cause) {
            const failed = cause instanceof ApiFailure ? cause : null;
            setFailure(errorMessage(failed?.code ?? "upstream_unavailable", failed?.params));
        }
        setBusy(false);
    }

    const reinvite = () =>
        run(async () => {
            const result = await reinviteUser(createApiClient(), user.id);
            setLink({ url: result.invite_url, bare: !result.web_base_url_configured });
            router.refresh();
        });

    const deactivate = () =>
        run(async () => {
            await deactivateUser(createApiClient(), user.id);
            setConfirming(false);
            setLink(undefined);
            router.refresh();
        });

    const showDeactivate = user.is_active && !isSelf;
    if (!canReinvite(user) && !showDeactivate) return null;

    return (
        <div className="grid grid-cols-1 gap-2">
            <div className="flex flex-wrap gap-2">
                {canReinvite(user) ? (
                    <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={busy}
                        aria-label={t("reinviteLabel", { name: user.display_name })}
                        onClick={reinvite}
                    >
                        {t("reinvite")}
                    </Button>
                ) : null}
                {showDeactivate ? (
                    <Button
                        ref={deactivateRef}
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={busy}
                        aria-label={t("deactivateLabel", { name: user.display_name })}
                        onClick={() => setConfirming(true)}
                    >
                        {t("deactivate")}
                    </Button>
                ) : null}
            </div>
            {link ? (
                <div className="grid grid-cols-1 gap-2 rounded-md border border-border p-2">
                    <p className="text-xs text-ink-2">{t("shownOnce")}</p>
                    {link.bare ? <p className="text-xs text-low">{t("noBase")}</p> : null}
                    <InviteLink url={link.url} name={user.display_name} />
                </div>
            ) : null}
            <div role="alert">
                {failure && !confirming ? <p className="text-xs text-low">{failure}</p> : null}
            </div>
            <Dialog
                open={confirming}
                onClose={() => setConfirming(false)}
                dismissible={!busy}
                returnFocusTo={deactivateRef}
                title={t("confirmTitle")}
            >
                <p className="text-sm text-ink-2 wrap-anywhere">
                    {t("confirmText", { name: user.display_name, email: user.email })}
                </p>
                <div role="alert">
                    {failure ? <p className="text-sm text-low">{failure}</p> : null}
                </div>
                <DialogActions>
                    <Button
                        type="button"
                        variant="outline"
                        disabled={busy}
                        onClick={() => setConfirming(false)}
                    >
                        {t("cancel")}
                    </Button>
                    <Button
                        type="button"
                        variant="destructive"
                        disabled={busy}
                        onClick={deactivate}
                    >
                        {busy ? t("working") : t("confirm")}
                    </Button>
                </DialogActions>
            </Dialog>
        </div>
    );
}
