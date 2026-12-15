"use client";

import { Button, Input } from "@hukuk/ui";
import { useTranslations } from "next-intl";
import type { Ref } from "react";

/**
 * A password field with a show/hide button (44 px target, 16 px text on a phone). The parent owns
 * `reveal` so that it can hide the password again when the form is sent.
 */
export function PasswordInput({
    id,
    name,
    autoComplete,
    inputRef,
    reveal,
    onRevealChange,
    invalid,
    describedBy,
}: {
    id: string;
    name: string;
    autoComplete: "current-password" | "new-password";
    inputRef?: Ref<HTMLInputElement>;
    reveal: boolean;
    onRevealChange: (reveal: boolean) => void;
    invalid?: boolean;
    describedBy?: string;
}) {
    const t = useTranslations("loginForm");
    return (
        <div className="relative">
            <Input
                id={id}
                name={name}
                type={reveal ? "text" : "password"}
                autoComplete={autoComplete}
                ref={inputRef}
                aria-invalid={invalid}
                aria-describedby={describedBy}
                className="h-11 pr-20 md:text-base"
            />
            <Button
                type="button"
                variant="ghost"
                aria-label={reveal ? t("hidePassword") : t("showPassword")}
                onClick={() => onRevealChange(!reveal)}
                className="absolute inset-y-0 right-0 h-11 min-w-11 px-3"
            >
                {reveal ? t("hide") : t("show")}
            </Button>
        </div>
    );
}
