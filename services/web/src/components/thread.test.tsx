import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { postFeedback } from "@/lib/chat-client";
import { emptyLive } from "@/lib/chat-state";

import type { Turn } from "@/lib/chat-types";
import { conditionalAnswer, sourceGap } from "@/test/answer-fixture";
import { renderWithIntl } from "@/test/intl";
import { Thread } from "./thread";

vi.mock("@/lib/chat-client", () => ({ postFeedback: vi.fn() }));

describe("Thread", () => {
    it("opens each answer's citation with that answer's law date", async () => {
        const onOpenCitation = vi.fn();
        const turns = ["2020-01-01", "2026-10-01"].map((date, index) => ({
            id: String(index),
            role: "assistant",
            created_at: date,
            answer: { ...conditionalAnswer, applied_law_date: date },
        })) as Turn[];
        renderWithIntl(
            <Thread
                turns={turns}
                live={null}
                partial={null}
                failure={null}
                mode="short"
                onSend={vi.fn()}
                onRetry={vi.fn()}
                onOpenCitation={onOpenCitation}
            />,
        );
        const links = screen.getAllByRole("button", { name: /Dayanağı aç/ });
        await userEvent.click(links[0]!);
        expect(onOpenCitation).toHaveBeenLastCalledWith(expect.anything(), "2020-01-01");
        await userEvent.click(links.at(-1)!);
        expect(onOpenCitation).toHaveBeenLastCalledWith(expect.anything(), "2026-10-01");
    });

    it("uses the clarification turn's event date for its sources", async () => {
        const onOpenCitation = vi.fn();
        const citation = conditionalAnswer.points[0]!.citations[0]!;
        const turns = [
            {
                id: "clarify",
                role: "assistant",
                created_at: "2026-10-01",
                facts: { title: "Olay", facts: [], event_date: "2020-01-01" },
                clarification: {
                    questions: [
                        {
                            id: "q1",
                            text: "Soru",
                            why: "Neden",
                            fact_key: "a",
                            source_refs: [citation],
                            input: { kind: "choice", options: [] },
                        },
                    ],
                },
            },
        ] as unknown as Turn[];
        renderWithIntl(
            <Thread
                turns={turns}
                live={null}
                partial={null}
                failure={null}
                mode="short"
                onSend={vi.fn()}
                onRetry={vi.fn()}
                onOpenCitation={onOpenCitation}
            />,
        );
        await userEvent.click(screen.getByRole("button", { name: /Dayanağı aç/ }));
        expect(onOpenCitation).toHaveBeenCalledWith(citation, "2020-01-01");
    });

    it.each([false, true])("offers recovery for a failed reply, restart=%s", async (restart) => {
        const onRetry = vi.fn();
        renderWithIntl(
            <Thread
                turns={[]}
                live={null}
                partial={null}
                failure={{ code: "clarification_not_pending", params: {}, restart }}
                mode="short"
                onSend={vi.fn()}
                onRetry={onRetry}
                onOpenCitation={vi.fn()}
            />,
        );
        await userEvent.click(
            screen.getByRole("button", {
                name: restart ? "Netleştirmeyi yeniden başlat" : "Tekrar dene",
            }),
        );
        expect(onRetry).toHaveBeenCalledOnce();
        if (restart)
            expect(screen.getByText(/bilgileri tekrar girebilirsiniz/)).toBeInTheDocument();
    });
});

it("shows honest source insufficiency without connection recovery", () => {
    renderWithIntl(
        <Thread
            turns={[]}
            live={null}
            partial={null}
            failure={{ code: "answer_not_verified", params: {}, retryable: false }}
            mode="short"
            onSend={vi.fn()}
            onRetry={vi.fn()}
            onOpenCitation={vi.fn()}
        />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
        "Kaynaklarla doğrulanmış bir yanıt oluşturulamadı. Soruyu daha ayrıntılı yazıp tekrar deneyin.",
    );
    expect(screen.queryByText(/Bağlantı koptu/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tekrar dene" })).not.toBeInTheDocument();
});

it.each(["internal_error", "chat_unavailable", "upstream_unavailable"])(
    "hides recovery for completed error %s",
    (code) => {
        renderWithIntl(
            <Thread
                turns={[]}
                live={null}
                partial={null}
                failure={{ code, params: {}, retryable: false }}
                mode="short"
                onSend={vi.fn()}
                onRetry={vi.fn()}
                onOpenCitation={vi.fn()}
            />,
        );
        expect(screen.getByRole("alert")).toBeInTheDocument();
        expect(screen.queryByRole("button", { name: "Tekrar dene" })).not.toBeInTheDocument();
        expect(
            screen.queryByRole("button", { name: "Netleştirmeyi yeniden başlat" }),
        ).not.toBeInTheDocument();
    },
);

it("says the session ran out when a stream error or a saved error turn is unauthorized", () => {
    const turns = [
        {
            id: "failed",
            role: "assistant",
            created_at: "2026-10-01",
            error: { code: "unauthorized", params: {}, retryable: false },
        },
    ] as Turn[];
    const { rerender } = renderWithIntl(
        <Thread
            turns={[]}
            live={null}
            partial={null}
            failure={{ code: "unauthorized", params: {}, retryable: false }}
            mode="short"
            onSend={vi.fn()}
            onRetry={vi.fn()}
            onOpenCitation={vi.fn()}
        />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("Oturumunuzun süresi doldu");
    expect(screen.queryByText(/E-posta veya parola hatalı/)).not.toBeInTheDocument();
    rerender(
        <Thread
            turns={turns}
            live={null}
            partial={null}
            failure={null}
            mode="short"
            onSend={vi.fn()}
            onRetry={vi.fn()}
            onOpenCitation={vi.fn()}
        />,
    );
    expect(screen.getByText(/Oturumunuzun süresi doldu/)).toBeInTheDocument();
    expect(screen.queryByText(/E-posta veya parola hatalı/)).not.toBeInTheDocument();
});

it("shows a failed turn with what was missing and takes feedback on it", async () => {
    const turns = [
        {
            id: "failed",
            role: "assistant",
            created_at: "2026-11-22",
            error: {
                type: "error",
                code: "answer_not_verified",
                params: {},
                retryable: false,
                source_gap: sourceGap,
            },
        },
    ] as Turn[];
    renderWithIntl(
        <Thread
            turns={turns}
            live={null}
            partial={null}
            failure={null}
            mode="short"
            onSend={vi.fn()}
            onRetry={vi.fn()}
            onOpenCitation={vi.fn()}
        />,
    );
    expect(
        screen.getByText(
            "Kaynaklarla doğrulanmış bir yanıt oluşturulamadı. Soruyu daha ayrıntılı yazıp tekrar deneyin.",
        ),
    ).toBeInTheDocument();
    expect(screen.getByText(sourceGap.next_step)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Kopyala" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Faydalı" }));
    expect(postFeedback).toHaveBeenCalledWith(expect.anything(), "failed", {
        rating: "up",
        comment: "",
        correction: "",
    });
});

describe("the facts card of a turn (task 26b)", () => {
    const facts = {
        title: "Kıdem koşulları",
        facts: [{ key: "kidem", label: "Kıdem", value: "5 ay", status: "known" }],
    } as NonNullable<Turn["facts"]>;
    const clarification = {
        questions: [
            {
                id: "q1",
                text: "Kaç ay çalıştınız?",
                why: "Neden",
                fact_key: "kidem",
                source_refs: [],
                input: { kind: "text", options: [] },
            },
        ],
        index: 1,
        total: 1,
    } as unknown as Turn["clarification"];

    function show(props: Partial<Parameters<typeof Thread>[0]>) {
        renderWithIntl(
            <Thread
                turns={[]}
                live={null}
                partial={null}
                failure={null}
                mode="short"
                onSend={vi.fn()}
                onRetry={vi.fn()}
                onOpenCitation={vi.fn()}
                {...props}
            />,
        );
    }

    it.each([
        ["olay", true],
        ["bilgi", false],
    ] as const)("shows the understood case of a stored %s turn: %s", (questionType, shown) => {
        const turns = [
            {
                id: "t",
                role: "assistant",
                created_at: "2026-11-30",
                facts,
                clarification,
                question_type: questionType,
            },
        ] as Turn[];
        show({ turns });
        expect(screen.queryByText("Sorudan aldıklarım") !== null).toBe(shown);
    });

    it("shows the understood case of a turn stored before the type existed", () => {
        const turns = [
            { id: "t", role: "assistant", created_at: "2026-11-30", facts, clarification },
        ] as Turn[];
        show({ turns });
        expect(screen.getByText("Sorudan aldıklarım")).toBeInTheDocument();
    });

    it.each([
        ["olay", true],
        ["bilgi", false],
    ] as const)("shows the live case of a %s question: %s", (questionType, shown) => {
        const live = {
            ...emptyLive,
            label: "Soru inceleniyor",
            facts,
            questionType,
            domain: null,
        };
        show({ live });
        expect(screen.getByRole("status")).toHaveTextContent("Soru inceleniyor");
        expect(screen.queryByText("Sorudan aldıklarım") !== null).toBe(shown);
    });

    it("shows no case for the part of a broken bilgi stream", () => {
        show({ partial: { ...emptyLive, facts, questionType: "bilgi", domain: null } });
        expect(screen.queryByText("Sorudan aldıklarım")).not.toBeInTheDocument();
    });
});
