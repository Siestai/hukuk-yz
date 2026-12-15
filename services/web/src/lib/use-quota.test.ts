import { renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getQuota } from "./chat-client";
import { useQuota } from "./use-quota";

vi.mock("./chat-client", () => ({ getQuota: vi.fn() }));

const body = (remaining: number) => ({
    limit: 20,
    used: 20 - remaining,
    remaining,
    resets_at: "2026-12-15T21:00:00Z",
});

beforeEach(() => vi.mocked(getQuota).mockReset());

describe("useQuota", () => {
    it("reads the quota on load and again when an answer has finished", async () => {
        vi.mocked(getQuota).mockResolvedValueOnce(body(7)).mockResolvedValueOnce(body(6));
        const { result, rerender } = renderHook(({ busy }) => useQuota(busy), {
            initialProps: { busy: false },
        });
        await waitFor(() => expect(result.current?.remaining).toBe(7));
        rerender({ busy: true });
        expect(getQuota).toHaveBeenCalledTimes(1);
        rerender({ busy: false });
        await waitFor(() => expect(result.current?.remaining).toBe(6));
        expect(getQuota).toHaveBeenCalledTimes(2);
    });

    it("stays empty when the read fails", async () => {
        vi.mocked(getQuota).mockRejectedValueOnce(new Error("offline"));
        const { result } = renderHook(() => useQuota(false));
        await waitFor(() => expect(getQuota).toHaveBeenCalled());
        expect(result.current).toBeNull();
    });
});
