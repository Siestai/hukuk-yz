import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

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
afterEach(() => vi.useRealTimers());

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

    it("reads again once resets_at has passed", async () => {
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
        vi.setSystemTime(new Date("2026-12-15T20:59:00Z"));
        vi.mocked(getQuota)
            .mockResolvedValueOnce(body(0))
            .mockResolvedValueOnce({ ...body(20), resets_at: "2026-12-16T21:00:00Z" });
        const { result } = renderHook(() => useQuota(false));
        await act(async () => {});
        expect(result.current?.remaining).toBe(0);
        await act(async () => {
            await vi.advanceTimersByTimeAsync(30_000);
        });
        expect(getQuota).toHaveBeenCalledTimes(1);
        await act(async () => {
            await vi.advanceTimersByTimeAsync(40_000);
        });
        expect(getQuota).toHaveBeenCalledTimes(2);
        expect(result.current?.remaining).toBe(20);
    });

    it("does not schedule a reset that is already past or too far away", async () => {
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
        vi.setSystemTime(new Date("2026-12-16T00:00:00Z"));
        vi.mocked(getQuota).mockResolvedValue(body(0));
        renderHook(() => useQuota(false));
        await act(async () => {});
        await act(async () => {
            await vi.advanceTimersByTimeAsync(60_000);
        });
        expect(getQuota).toHaveBeenCalledTimes(1);
        vi.mocked(getQuota).mockResolvedValue({ ...body(0), resets_at: "2099-01-01T00:00:00Z" });
        vi.setSystemTime(new Date("2026-12-16T00:00:00Z"));
        renderHook(() => useQuota(false));
        await act(async () => {});
        expect(vi.getTimerCount()).toBe(0);
    });

    it("reads again when the tab becomes visible or focused", async () => {
        vi.mocked(getQuota).mockResolvedValue(body(7));
        renderHook(() => useQuota(false));
        await waitFor(() => expect(getQuota).toHaveBeenCalledTimes(1));
        act(() => {
            document.dispatchEvent(new Event("visibilitychange"));
        });
        await waitFor(() => expect(getQuota).toHaveBeenCalledTimes(2));
        act(() => {
            window.dispatchEvent(new Event("focus"));
        });
        await waitFor(() => expect(getQuota).toHaveBeenCalledTimes(3));
    });
});
