"use client";

import { Select } from "@hukuk/ui";
import { createApiClient } from "@hukuk/web-core/api/client";
import { ApiFailure } from "@hukuk/web-core/api/unwrap";
import { useErrorMessage } from "@hukuk/web-core/hooks/use-error-message";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useState } from "react";

import {
    isWaitlistStatus,
    updateWaitlistStatus,
    WAITLIST_STATUSES,
    type WaitlistEntry,
} from "@/lib/waitlist";

/** Changes the status of one entry on the spot; the list is read again afterwards. */
export function WaitlistStatusControl({ entry }: { entry: WaitlistEntry }) {
    const t = useTranslations("waitlist");
    const errorMessage = useErrorMessage();
    const router = useRouter();
    const [busy, setBusy] = useState(false);
    const [failure, setFailure] = useState<string>();

    async function change(value: string) {
        if (!isWaitlistStatus(value) || value === entry.status) return;
        setBusy(true);
        setFailure(undefined);
        try {
            await updateWaitlistStatus(createApiClient(), entry.id, value);
            router.refresh();
        } catch (cause) {
            const failed = cause instanceof ApiFailure ? cause : null;
            setFailure(errorMessage(failed?.code ?? "upstream_unavailable", failed?.params));
        }
        setBusy(false);
    }

    return (
        <div className="grid gap-1">
            <Select
                aria-label={t("statusControl.label", { name: entry.full_name })}
                value={entry.status}
                disabled={busy}
                onChange={(event) => void change(event.target.value)}
            >
                {WAITLIST_STATUSES.map((status) => (
                    <option key={status} value={status}>
                        {t(`statuses.${status}`)}
                    </option>
                ))}
            </Select>
            <div role="alert">{failure ? <p className="text-xs text-low">{failure}</p> : null}</div>
        </div>
    );
}
