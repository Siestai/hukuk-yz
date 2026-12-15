"use client";

import { createApiClient } from "@hukuk/web-core/api/client";
import { ApiFailure } from "@hukuk/web-core/api/unwrap";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
    createConversation,
    listConversations,
    pinConversation,
    unpinConversation,
} from "./chat-client";
import { applyEvent, emptyLive, toTurn, type LiveTurn } from "./chat-state";
import { sendMessage } from "./chat-stream";
import type {
    ChatMode,
    Conversation,
    ConversationDetail,
    MessageRequest,
    Reply,
    Turn,
} from "./chat-types";

export type Failure = {
    code: string | undefined;
    params: Record<string, unknown>;
    restart?: boolean;
    retryable?: boolean;
};

/** At most this many conversations can be pinned (the server's `PIN_LIMIT`). */
const PIN_LIMIT = 3;

/** Pinned conversations first, in the order they were pinned (the server's order); the rest keep theirs. */
function withPin(list: Conversation[], id: string, pinned: boolean): Conversation[] {
    const changed = list.map((c) => (c.id === id ? { ...c, pinned } : c));
    return [...changed.filter((c) => c.pinned), ...changed.filter((c) => !c.pinned)];
}

/** The user turn as it is shown before the server has answered. */
function sentTurn(body: MessageRequest): Turn {
    return {
        id: crypto.randomUUID(),
        role: "user",
        created_at: new Date().toISOString(),
        text: body.text ?? null,
        clarification_answers: body.clarification_answers ?? null,
        skipped: body.skip ?? false,
        // The server's default; a user turn carries no type of its own.
        question_type: "olay",
    };
}

/**
 * Inside the chat the user is signed in, so a 401 means the session ran out, not that a password is
 * wrong (which is what `unauthorized` says on the login page).
 */
function signedInCode(code: string | undefined): string | undefined {
    return code === "unauthorized" ? "session_expired" : code;
}

/**
 * The state of one conversation on screen: its turns, the assistant turn that is streaming, and
 * what went wrong. The first question creates the conversation and puts its address in the URL.
 */
export function useChatSession(initial: ConversationDetail | null, initialList: Conversation[]) {
    const api = useMemo(() => createApiClient(), []);
    const [conversationId, setConversationId] = useState<string | null>(initial?.id ?? null);
    const [turns, setTurns] = useState<Turn[]>(initial?.turns ?? []);
    const [conversations, setList] = useState(initialList);
    // What the list is right now, for the snapshot and the pin count of a toggle.
    const conversationsRef = useRef(initialList);
    const setConversations = useCallback((next: Conversation[]) => {
        conversationsRef.current = next;
        setList(next);
    }, []);
    const pinRequests = useRef(new Map<string, number>());
    const [live, setLive] = useState<LiveTurn | null>(null);
    const [failure, setFailure] = useState<Failure | null>(
        initial?.terminal_error
            ? { ...initial.terminal_error, retryable: false }
            : initial?.turns.at(-1)?.role === "user"
              ? { code: "upstream_unavailable", params: {} }
              : null,
    );
    // What a stream that broke off had already delivered; shown above the error, gone on the next run.
    const [partial, setPartial] = useState<LiveTurn | null>(null);
    const [durable, setDurable] = useState(initial?.durable_delivery ?? false);
    const lastBody = useRef<MessageRequest | null>(
        initial?.pending_request ??
            (!initial?.terminal_error && initial?.turns.at(-1)?.role === "user"
                ? {
                      text: initial.turns.at(-1)?.text,
                      clarification_answers: initial.turns.at(-1)?.clarification_answers,
                      skip: initial.turns.at(-1)?.skipped ?? false,
                      mode: "short",
                  }
                : null),
    );
    // Replaying a consumed clarification can return 409. The existing text-message contract
    // lets the user explicitly restart clarification from the latest question, even after reload.
    const restartText = turns.findLast((turn) => turn.role === "user" && turn.text)?.text;
    const [clarificationRequest, setClarificationRequest] = useState(
        initial?.turns.at(-1)?.role === "user" && !initial.turns.at(-1)?.text,
    );
    const restart = Boolean(!durable && failure && clarificationRequest && restartText);
    const [pinFailure, setPinFailure] = useState<string | null>(null);
    const stream = useRef<AbortController | null>(null);
    const busy = live !== null;

    const run = useCallback(
        async (body: MessageRequest, showSent: boolean) => {
            stream.current?.abort();
            const controller = new AbortController();
            stream.current = controller;
            lastBody.current = body;
            setClarificationRequest(!body.text);
            setFailure(null);
            setPartial(null);
            if (showSent) setTurns((previous) => [...previous, sentTurn(body)]);
            let current = emptyLive;
            setLive(current);
            try {
                let id = conversationId;
                let durableDelivery = durable;
                if (!id) {
                    const created = await createConversation(api);
                    id = created.id;
                    durableDelivery = created.durable_delivery ?? false;
                    setDurable(durableDelivery);
                    if (controller.signal.aborted) return;
                    setConversationId(id);
                    window.history.replaceState(null, "", `/konusmalar/${id}`);
                }
                if (durableDelivery) {
                    body = { ...body, request_id: body.request_id ?? crypto.randomUUID() };
                    lastBody.current = body;
                }
                for await (const event of sendMessage(id, body, controller.signal)) {
                    if (controller.signal.aborted) return;
                    current = applyEvent(current, event);
                    setLive(current);
                }
                if (controller.signal.aborted) return;
                const turn = toTurn(current, new Date().toISOString());
                if (turn) setTurns((previous) => [...previous, turn]);
                // An error the server saved as a turn is shown in the thread, where it takes
                // feedback; it is final, so there is nothing to retry.
                if (turn?.error) lastBody.current = null;
                else if (current.error) {
                    // A durable delivery says itself whether it is still pending on the server.
                    const terminalError =
                        current.finished &&
                        (durableDelivery
                            ? !current.error.retryable
                            : current.error.code === "answer_not_verified");
                    setFailure({ ...current.error, retryable: !terminalError });
                    if (terminalError) lastBody.current = null;
                } else if (!current.finished)
                    setFailure({ code: "upstream_unavailable", params: {} });
                if (!turn && (current.facts || current.clarification)) setPartial(current);
            } catch (error) {
                // A stream we aborted belongs to a screen that is gone; it must not write to the new one.
                if (controller.signal.aborted) return;
                if (current.facts || current.clarification) setPartial(current);
                setFailure(
                    error instanceof ApiFailure
                        ? { code: signedInCode(error.code), params: error.params }
                        : { code: "upstream_unavailable", params: {} },
                );
            }
            setLive(null);
            void listConversations(api).then(
                (items) => {
                    if (!controller.signal.aborted) setConversations(items);
                },
                () => undefined,
            );
        },
        [api, conversationId, durable, setConversations],
    );

    const reset = useCallback(() => {
        stream.current?.abort();
        setConversationId(null);
        setDurable(false);
        setTurns([]);
        setLive(null);
        setFailure(null);
        setPartial(null);
        lastBody.current = null;
        setClarificationRequest(false);
    }, []);

    useEffect(() => () => stream.current?.abort(), []);

    // Optimistic: the list changes at once and goes back to what it was if the server refuses.
    // Only the newest request of a conversation may touch the list again.
    const setPinned = useCallback(
        async (id: string, pinned: boolean) => {
            if (pinned && conversationsRef.current.filter((c) => c.pinned).length >= PIN_LIMIT) {
                setPinFailure("pin_limit");
                return;
            }
            const snapshot = conversationsRef.current;
            const request = (pinRequests.current.get(id) ?? 0) + 1;
            pinRequests.current.set(id, request);
            const latest = () => pinRequests.current.get(id) === request;
            const optimistic = withPin(snapshot, id, pinned);
            setConversations(optimistic);
            try {
                await (pinned ? pinConversation(api, id) : unpinConversation(api, id));
            } catch (error) {
                if (!latest()) return;
                setConversations(snapshot);
                setPinFailure(
                    error instanceof ApiFailure
                        ? (signedInCode(error.code) ?? "generic")
                        : "generic",
                );
                return;
            }
            if (!latest()) return;
            setPinFailure(null);
            try {
                const items = await listConversations(api);
                if (latest()) setConversations(items);
            } catch {
                // The optimistic list stays; the next refresh corrects it.
            }
        },
        [api, setConversations],
    );

    return {
        reset,
        conversations,
        setPinned,
        pinFailure,
        conversationId,
        turns,
        live,
        failure: failure ? { ...failure, restart } : null,
        partial,
        busy,
        /** Sends a question, the answers to the open questions, or the skip. */
        send: (reply: Reply, mode: ChatMode) => run({ skip: false, ...reply, mode }, true),
        /** A failed clarification starts again; plain questions can be sent again directly. */
        retry: () => {
            const body = lastBody.current;
            return body
                ? run(
                      restart && restartText
                          ? { text: restartText, mode: body.mode, skip: false }
                          : body,
                      false,
                  )
                : undefined;
        },
    };
}
