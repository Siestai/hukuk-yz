import { describe, expect, it } from "vitest";

import { MIN_PASSWORD_LENGTH, passwordProblem } from "./invite";

describe("passwordProblem", () => {
    const long = "x".repeat(MIN_PASSWORD_LENGTH);

    it("accepts a long enough password that was repeated", () => {
        expect(passwordProblem(long, long)).toBeNull();
    });

    it("refuses a short password first, even when the repeat matches", () => {
        const short = "x".repeat(MIN_PASSWORD_LENGTH - 1);
        expect(passwordProblem(short, short)).toBe("tooShort");
    });

    it("refuses a repeat that differs", () => {
        expect(passwordProblem(long, `${long}y`)).toBe("mismatch");
    });
});
