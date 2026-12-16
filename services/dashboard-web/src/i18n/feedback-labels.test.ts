import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import dashboard from "../../messages/tr.json";

/** The user's own `tr.json`, read from the file: the admin must see the word the user picked. */
const web: unknown = JSON.parse(
    readFileSync(join(__dirname, "../../../web/messages/tr.json"), "utf8"),
);

function webKinds(node: unknown): Record<string, string> | undefined {
    if (!node || typeof node !== "object") return undefined;
    const record = node as Record<string, unknown>;
    if (record.kinds && typeof record.kinds === "object" && "wrong_source" in record.kinds) {
        return record.kinds as Record<string, string>;
    }
    for (const value of Object.values(record)) {
        const found = webKinds(value);
        if (found) return found;
    }
    return undefined;
}

describe("feedback kind labels", () => {
    it("are the ones the user sees in the web app, for every kind", () => {
        const user = webKinds(web);
        expect(user).toBeDefined();
        expect(Object.keys(dashboard.feedback.kinds).sort()).toEqual(
            Object.keys(user ?? {}).sort(),
        );
        for (const [kind, label] of Object.entries(user ?? {})) {
            expect(dashboard.feedback.kinds[kind as keyof typeof dashboard.feedback.kinds]).toBe(
                label,
            );
        }
    });
});
