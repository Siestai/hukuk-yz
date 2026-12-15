import { ApiFailure } from "@hukuk/web-core/api/unwrap";
import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { listConversations, pinConversation, unpinConversation } from "./chat-client";
import { sendMessage } from "./chat-stream";
import type { ChatEvent, Conversation, ConversationDetail, Reply } from "./chat-types";
import { useChatSession } from "./use-chat-session";

vi.mock("./chat-client", () => ({
    createConversation: vi.fn().mockResolvedValue({ id: "c1" }),
    listConversations: vi.fn().mockResolvedValue([]),
    pinConversation: vi.fn(),
    unpinConversation: vi.fn(),
}));
vi.mock("./chat-stream", () => ({ sendMessage: vi.fn() }));

const FACTS = { type: "facts", facts: { title: "Olay", facts: [] } } as unknown as ChatEvent;

/** A stream that yields `events`, then waits until it is aborted (like a fetch body that stalls). */
function stalling(events: ChatEvent[], signals: AbortSignal[]) {
    return async function* (_id: string, _body: unknown, signal?: AbortSignal) {
        if (signal) signals.push(signal);
        for (const event of events) yield event;
        await new Promise<void>((_resolve, reject) =>
            signal?.addEventListener("abort", () =>
                reject(new DOMException("aborted", "AbortError")),
            ),
        );
    };
}

function finishing(events: ChatEvent[]) {
    return async function* () {
        for (const event of events) yield event;
    };
}

beforeEach(() => {
    vi.mocked(sendMessage).mockReset();
    window.history.replaceState(null, "", "/");
});

describe("useChatSession", () => {
    it("aborts the stream on reset and shows nothing of it afterwards", async () => {
        const signals: AbortSignal[] = [];
        vi.mocked(sendMessage).mockImplementation(stalling([FACTS], signals));
        const { result } = renderHook(() => useChatSession(null, []));
        act(() => void result.current.send({ text: "soru" }, "short"));
        await waitFor(() => expect(result.current.live?.facts).not.toBeNull());

        act(() => result.current.reset());
        await act(async () => undefined);

        expect(signals[0]?.aborted).toBe(true);
        expect(result.current.turns).toEqual([]);
        expect(result.current.live).toBeNull();
        expect(result.current.failure).toBeNull();
        expect(result.current.partial).toBeNull();
    });

    it("ignores a late event from a cancelled stream", async () => {
        let release: () => void = () => undefined;
        vi.mocked(sendMessage).mockImplementation(async function* () {
            await new Promise<void>((resolve) => {
                release = resolve;
            });
            yield FACTS;
            yield { type: "done", turn_id: "old" } as ChatEvent;
        });
        const { result } = renderHook(() => useChatSession(null, []));
        act(() => void result.current.send({ text: "soru" }, "short"));
        await waitFor(() => expect(sendMessage).toHaveBeenCalledOnce());
        act(() => result.current.reset());
        await act(async () => release());
        expect(result.current.turns).toEqual([]);
        expect(result.current.live).toBeNull();
        expect(result.current.conversationId).toBeNull();
    });

    it("turns an unauthorized error event into the session-expired code", async () => {
        vi.mocked(sendMessage).mockImplementationOnce(
            finishing([
                { type: "error", code: "unauthorized", params: {} } as ChatEvent,
                { type: "done" } as ChatEvent,
            ]),
        );
        const { result } = renderHook(() => useChatSession(null, []));
        await act(async () => result.current.send({ text: "Soru" }, "short"));
        expect(result.current.failure?.code).toBe("session_expired");
    });

    it("resends a failed clarification reply without adding another user turn", async () => {
        const reply = {
            clarification_answers: [{ question_id: "q1", value: "30+", unknown: false }],
        };
        vi.mocked(sendMessage)
            .mockImplementationOnce(
                finishing([
                    { type: "error", code: "internal_error", params: {} } as ChatEvent,
                    { type: "done" } as ChatEvent,
                ]),
            )
            .mockImplementationOnce(
                finishing([
                    { type: "answer", answer: { headline: "x" } } as unknown as ChatEvent,
                    { type: "done", turn_id: "t1" } as ChatEvent,
                ]),
            );
        const initial = {
            id: "c1",
            turns: [{ id: "clarify", role: "assistant", clarification: { questions: [] } }],
        } as unknown as ConversationDetail;
        const { result } = renderHook(() => useChatSession(initial, []));
        await act(async () => result.current.send(reply, "short"));
        expect(result.current.failure?.code).toBe("internal_error");
        await act(async () => result.current.retry());
        expect(result.current.failure).toBeNull();
        expect(result.current.turns.filter((turn) => turn.role === "user")).toHaveLength(1);
        expect(vi.mocked(sendMessage).mock.calls[1]?.[1]).toEqual({
            ...reply,
            skip: false,
            mode: "short",
        });
    });

    it.each([
        { reload: false, reply: { skip: true } },
        { reload: true, reply: { skip: true } },
        {
            reload: false,
            reply: { clarification_answers: [{ question_id: "q1", value: "30+", unknown: false }] },
        },
        {
            reload: true,
            reply: { clarification_answers: [{ question_id: "q1", value: "30+", unknown: false }] },
        },
    ] satisfies { reload: boolean; reply: Reply }[])(
        "restarts accepted interrupted clarification: %j",
        async ({ reload, reply }) => {
            const initial = {
                id: "c1",
                turns: [
                    { id: "question", role: "user", text: "ilk soru" },
                    { id: "clarify", role: "assistant", clarification: { questions: [] } },
                    ...(reload
                        ? [
                              {
                                  id: "reply",
                                  role: "user",
                                  skipped: reply.skip ?? false,
                                  clarification_answers: reply.clarification_answers,
                              },
                          ]
                        : []),
                ],
            } as unknown as ConversationDetail;
            vi.mocked(sendMessage).mockImplementation(async function* (_id, body) {
                // Real fixture contract: accepted replies leave no pending clarification.
                if (!body.text) {
                    if (reload) throw new ApiFailure("clarification_not_pending");
                    yield { type: "step", node: "understand", label: "Soru okunuyor" };
                    throw new TypeError("connection lost after acceptance");
                }
                yield {
                    type: "clarification",
                    clarification: { questions: [], index: 0, total: 0 },
                };
                yield { type: "done", turn_id: "restarted" } as ChatEvent;
            });
            const { result } = renderHook(() => useChatSession(initial, []));
            if (!reload) await act(async () => result.current.send(reply, "short"));
            expect(result.current.failure).not.toBeNull();
            expect(result.current.failure).toMatchObject({ restart: true });
            await act(async () => result.current.retry());
            expect(result.current.failure).toBeNull();
            expect(result.current.turns.at(-1)?.id).toBe("restarted");
            expect(result.current.turns.filter((turn) => turn.role === "user")).toHaveLength(2);
            expect(vi.mocked(sendMessage).mock.calls.at(-1)?.[1]).toMatchObject({
                text: "ilk soru",
                skip: false,
            });
        },
    );

    it("aborts the stream on unmount", async () => {
        const signals: AbortSignal[] = [];
        vi.mocked(sendMessage).mockImplementation(stalling([], signals));
        const { result, unmount } = renderHook(() => useChatSession(null, []));
        act(() => void result.current.send({ text: "soru" }, "short"));
        await waitFor(() => expect(signals).toHaveLength(1));
        unmount();
        expect(signals[0]?.aborted).toBe(true);
    });

    it("aborts the stream of a run that a new run replaces", async () => {
        const signals: AbortSignal[] = [];
        vi.mocked(sendMessage)
            .mockImplementationOnce(stalling([], signals))
            .mockImplementationOnce(finishing([{ type: "done", turn_id: "t2" } as ChatEvent]));
        const { result } = renderHook(() => useChatSession(null, []));
        act(() => void result.current.send({ text: "bir" }, "short"));
        await waitFor(() => expect(signals).toHaveLength(1));
        await act(async () => result.current.retry());

        expect(signals[0]?.aborted).toBe(true);
        expect(result.current.failure).toBeNull();
    });

    it("reports a 401 inside the chat as an ended session, not as a wrong password", async () => {
        vi.mocked(sendMessage).mockImplementationOnce(() => {
            throw new ApiFailure("unauthorized");
        });
        const { result } = renderHook(() => useChatSession(null, []));
        await act(async () => result.current.send({ text: "soru" }, "short"));
        expect(result.current.failure?.code).toBe("session_expired");
    });

    it("keeps the facts of a stream that broke off and retries without a second bubble", async () => {
        vi.mocked(sendMessage)
            .mockImplementationOnce(async function* () {
                yield FACTS;
                throw new ApiFailure("chat_unavailable");
            })
            .mockImplementationOnce(
                finishing([
                    FACTS,
                    { type: "answer", answer: { headline: "x" } } as unknown as ChatEvent,
                    { type: "done", turn_id: "t1" } as ChatEvent,
                ]),
            );
        const { result } = renderHook(() => useChatSession(null, []));
        await act(async () => result.current.send({ text: "soru" }, "short"));

        expect(result.current.failure?.code).toBe("chat_unavailable");
        expect(result.current.partial?.facts).not.toBeNull();
        expect(result.current.turns).toHaveLength(1);

        await act(async () => result.current.retry());

        expect(result.current.failure).toBeNull();
        expect(result.current.partial).toBeNull();
        expect(result.current.turns.map((turn) => turn.role)).toEqual(["user", "assistant"]);
    });

    it("treats a stream that ends without done as a lost connection", async () => {
        vi.mocked(sendMessage).mockImplementation(finishing([FACTS]));
        const { result } = renderHook(() => useChatSession(null, []));
        await act(async () => result.current.send({ text: "soru" }, "short"));
        expect(result.current.failure?.code).toBe("upstream_unavailable");
        expect(result.current.partial?.facts).not.toBeNull();
    });

    it("shows the error of an error event followed by done, and stores no turn", async () => {
        vi.mocked(sendMessage).mockImplementation(
            finishing([
                { type: "error", code: "chat_unavailable", params: {} } as ChatEvent,
                { type: "done" } as ChatEvent,
            ]),
        );
        const { result } = renderHook(() => useChatSession(null, []));
        await act(async () => result.current.send({ text: "soru" }, "short"));
        expect(result.current.failure?.code).toBe("chat_unavailable");
        expect(result.current.turns.map((turn) => turn.role)).toEqual(["user"]);
    });
});

it.each([
    { skip: true },
    { clarification_answers: [{ question_id: "q1", value: "30+", unknown: false }] },
])(
    "retries durable delivery after reload with selected facts and its original identity: %j",
    async (reply) => {
        const pending = {
            ...reply,
            mode: "detailed",
            request_id: "a5044bdb-ed04-4ccc-9957-a10673fe0648",
        };
        const initial = {
            id: "c1",
            durable_delivery: true,
            pending_request: pending,
            turns: [
                { id: "question", role: "user", text: "original" },
                { id: "clarify", role: "assistant", clarification: { questions: [] } },
                {
                    id: "reply",
                    role: "user",
                    skipped: "skip" in reply,
                    clarification_answers:
                        "clarification_answers" in reply ? reply.clarification_answers : null,
                },
            ],
        } as unknown as ConversationDetail;
        vi.mocked(sendMessage).mockImplementation(
            finishing([
                { type: "answer", answer: { headline: "x" } } as unknown as ChatEvent,
                { type: "done", turn_id: "saved" } as ChatEvent,
            ]),
        );
        const { result } = renderHook(() => useChatSession(initial, []));
        expect(result.current.failure?.restart).toBe(false);
        await act(async () => result.current.retry());
        expect(vi.mocked(sendMessage).mock.calls[0]?.[1]).toEqual(pending);
        expect(result.current.turns.filter((t) => t.role === "user")).toHaveLength(2);
        expect(result.current.turns.at(-1)?.id).toBe("saved");
    },
);

it.each(
    ["answer_not_verified", "internal_error", "chat_unavailable", "upstream_unavailable"].flatMap(
        (code) => [false, true].map((reload) => ({ code, reload })),
    ),
)(
    "preserves completed durable error without retry: $code, reload=$reload",
    async ({ code, reload }) => {
        const error = {
            type: "error",
            code,
            params: { reason: "no_verified_rows", count: 0 },
        } as const;
        const initial = {
            id: "c1",
            durable_delivery: true,
            pending_request: null,
            terminal_error: reload ? error : null,
            turns: reload ? [{ id: "u1", role: "user", text: "soru" }] : [],
        } as unknown as ConversationDetail;
        vi.mocked(sendMessage).mockImplementation(
            finishing([error as unknown as ChatEvent, { type: "done", turn_id: null }]),
        );
        const { result } = renderHook(() => useChatSession(initial, []));
        if (!reload) await act(async () => result.current.send({ text: "soru" }, "short"));
        expect(result.current.failure).toMatchObject({
            code: error.code,
            params: error.params,
            retryable: false,
        });
        expect(result.current.turns.map((t) => t.role)).toEqual(["user"]);
        expect(result.current.failure?.restart).toBe(false);
        const calls = vi.mocked(sendMessage).mock.calls.length;
        expect(calls).toBe(reload ? 0 : 1);
        await act(async () => result.current.retry());
        expect(sendMessage).toHaveBeenCalledTimes(calls);
        await act(async () => result.current.send({ text: "yeni soru" }, "short"));
        expect(sendMessage).toHaveBeenCalledTimes(calls + 1);
        const newBody = vi.mocked(sendMessage).mock.calls.at(-1)?.[1];
        expect(newBody).toMatchObject({ text: "yeni soru", mode: "short" });
        expect(newBody?.request_id).toEqual(expect.any(String));
        if (!reload)
            expect(newBody?.request_id).not.toBe(
                vi.mocked(sendMessage).mock.calls[0]?.[1].request_id,
            );
    },
);

it.each([false, true])(
    "resumes interrupted durable error with the same request id, done=%s",
    async (done) => {
        const initial = {
            id: "c1",
            durable_delivery: true,
            turns: [],
        } as unknown as ConversationDetail;
        vi.mocked(sendMessage)
            .mockImplementationOnce(
                finishing([
                    { type: "error", code: "internal_error", params: {}, retryable: false },
                    // A missing done is an interrupted delivery, even after an error event.
                    ...(done ? [{ type: "done", turn_id: null } as ChatEvent] : []),
                ]),
            )
            .mockImplementationOnce(finishing([{ type: "done", turn_id: null }]));
        const { result } = renderHook(() => useChatSession(initial, []));
        await act(async () => result.current.send({ text: "soru" }, "short"));
        const original = vi.mocked(sendMessage).mock.calls[0]?.[1];
        expect(original?.request_id).toEqual(expect.any(String));
        expect(result.current.failure?.retryable).toBe(!done);
        await act(async () => result.current.retry());
        expect(sendMessage).toHaveBeenCalledTimes(done ? 1 : 2);
        if (!done) expect(vi.mocked(sendMessage).mock.calls[1]?.[1]).toEqual(original);
        expect(result.current.turns.map((turn) => turn.role)).toEqual(["user"]);
    },
);

it("offers retry with the same request id after a transient bridge error the server marked retryable", async () => {
    const initial = {
        id: "c1",
        durable_delivery: true,
        turns: [],
    } as unknown as ConversationDetail;
    vi.mocked(sendMessage)
        .mockImplementationOnce(
            finishing([
                { type: "error", code: "chat_unavailable", params: {}, retryable: true },
                { type: "done", turn_id: null } as ChatEvent,
            ]),
        )
        .mockImplementationOnce(finishing([{ type: "done", turn_id: null }]));
    const { result } = renderHook(() => useChatSession(initial, []));
    await act(async () => result.current.send({ text: "soru" }, "short"));
    const original = vi.mocked(sendMessage).mock.calls[0]?.[1];
    expect(result.current.failure).toMatchObject({ code: "chat_unavailable", retryable: true });
    await act(async () => result.current.retry());
    expect(sendMessage).toHaveBeenCalledTimes(2);
    expect(vi.mocked(sendMessage).mock.calls[1]?.[1]).toEqual(original);
});

it("shows a durable error the server kept as a turn in the thread, not as a failure", async () => {
    const initial = {
        id: "c1",
        durable_delivery: true,
        pending_request: null,
        terminal_error: null,
        turns: [],
    } as unknown as ConversationDetail;
    vi.mocked(sendMessage).mockImplementation(
        finishing([
            { type: "error", code: "answer_not_verified", params: {} } as ChatEvent,
            { type: "done", turn_id: "failed" } as ChatEvent,
        ]),
    );
    const { result } = renderHook(() => useChatSession(initial, []));
    await act(async () => result.current.send({ text: "soru" }, "short"));
    expect(result.current.turns.map((t) => [t.role, t.error?.code])).toEqual([
        ["user", undefined],
        ["assistant", "answer_not_verified"],
    ]);
    expect(result.current.turns.at(-1)?.id).toBe("failed");
    expect(result.current.failure).toBeNull();
    await act(async () => result.current.retry());
    expect(sendMessage).toHaveBeenCalledOnce();
});

function listed(id: string, pinned: boolean): Conversation {
    return {
        id,
        title: id,
        pinned,
        own: true,
        durable_delivery: true,
        created_at: "2026-10-01T12:00:00Z",
        updated_at: "2026-10-01T12:00:00Z",
    };
}

describe("useChatSession pins", () => {
    it("moves a pinned conversation up at once and takes the server's list after", async () => {
        const list = [listed("a", false), listed("b", false)];
        vi.mocked(pinConversation).mockResolvedValue(listed("b", true));
        vi.mocked(listConversations).mockResolvedValue([listed("b", true), listed("a", false)]);
        const { result } = renderHook(() => useChatSession(null, list));
        await act(() => result.current.setPinned("b", true));
        expect(result.current.conversations.map((c) => [c.id, c.pinned])).toEqual([
            ["b", true],
            ["a", false],
        ]);
        expect(result.current.pinFailure).toBeNull();
    });

    it("puts the list back and keeps the code when the server refuses the pin", async () => {
        const list = [listed("a", true), listed("b", true), listed("c", true), listed("d", false)];
        vi.mocked(pinConversation).mockRejectedValue(new ApiFailure("pin_limit"));
        const { result } = renderHook(() => useChatSession(null, list));
        await act(() => result.current.setPinned("d", true));
        expect(result.current.conversations).toEqual(list);
        expect(result.current.pinFailure).toBe("pin_limit");
    });

    it("reports a 401 on a pin as an ended session", async () => {
        const list = [listed("a", false)];
        vi.mocked(pinConversation).mockRejectedValue(new ApiFailure("unauthorized"));
        const { result } = renderHook(() => useChatSession(null, list));
        await act(() => result.current.setPinned("a", true));
        expect(result.current.pinFailure).toBe("session_expired");
    });

    it("unpins with the delete call", async () => {
        const list = [listed("a", true), listed("b", false)];
        vi.mocked(unpinConversation).mockResolvedValue(listed("a", false));
        vi.mocked(listConversations).mockResolvedValue([listed("a", false), listed("b", false)]);
        const { result } = renderHook(() => useChatSession(null, list));
        await act(() => result.current.setPinned("a", false));
        expect(unpinConversation).toHaveBeenCalledWith(expect.anything(), "a");
        expect(result.current.conversations.every((c) => !c.pinned)).toBe(true);
    });

    it("keeps the optimistic list when only the follow-up list call fails", async () => {
        const list = [listed("a", false), listed("b", false)];
        vi.mocked(pinConversation).mockResolvedValue(listed("b", true));
        vi.mocked(listConversations).mockRejectedValue(new Error("down"));
        const { result } = renderHook(() => useChatSession(null, list));
        await act(() => result.current.setPinned("b", true));
        expect(result.current.conversations.map((c) => [c.id, c.pinned])).toEqual([
            ["b", true],
            ["a", false],
        ]);
        expect(result.current.pinFailure).toBeNull();
    });

    it("shows the limit at once, without a call, when three are already pinned", async () => {
        const list = [listed("a", true), listed("b", true), listed("c", true), listed("d", false)];
        vi.mocked(pinConversation).mockClear();
        const { result } = renderHook(() => useChatSession(null, list));
        await act(() => result.current.setPinned("d", true));
        expect(pinConversation).not.toHaveBeenCalled();
        expect(result.current.pinFailure).toBe("pin_limit");
        expect(result.current.conversations).toEqual(list);
    });

    it("ignores the answer of a superseded toggle", async () => {
        const list = [listed("a", false)];
        let failFirst: (error: unknown) => void = () => undefined;
        vi.mocked(pinConversation).mockReturnValue(
            new Promise((_, reject) => {
                failFirst = reject;
            }),
        );
        vi.mocked(unpinConversation).mockResolvedValue(listed("a", false));
        vi.mocked(listConversations).mockResolvedValue([listed("a", false)]);
        const { result } = renderHook(() => useChatSession(null, list));
        let first: Promise<void> = Promise.resolve();
        act(() => {
            first = result.current.setPinned("a", true);
        });
        await act(() => result.current.setPinned("a", false));
        await act(async () => {
            failFirst(new ApiFailure("generic"));
            await first;
        });
        expect(result.current.conversations.every((c) => !c.pinned)).toBe(true);
        expect(result.current.pinFailure).toBeNull();
    });
});
