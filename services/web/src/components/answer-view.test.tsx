import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { Answer, CaseFacts } from "@/lib/chat-types";
import { bilgiGapAnswer, conditionalAnswer, generalAnswer, sourceGap } from "@/test/answer-fixture";
import { renderWithIntl } from "@/test/intl";
import { AnswerView, SourceGapNote } from "./answer-view";

const facts = {
    title: "İşe iade",
    facts: [
        { key: "kidem", label: "Kıdem", value: "5 ay", status: "known" },
        { key: "isci_sayisi", label: "İşçi sayısı", value: null, status: "unknown" },
        { key: "yer_alti", label: "Yer altı işi", value: null, status: "unknown" },
    ],
} as unknown as CaseFacts;

function show(
    answer: Answer,
    mode: "short" | "detailed" = "short",
    extra: { facts?: CaseFacts | null; domain?: "is_hukuku" | null } = {},
) {
    const onOpenCitation = vi.fn();
    renderWithIntl(
        <AnswerView
            answer={answer}
            mode={mode}
            facts={extra.facts ?? null}
            domain={extra.domain ?? null}
            onCorrect={vi.fn()}
            onOpenCitation={onOpenCitation}
        />,
    );
    return onOpenCitation;
}

describe("AnswerView, a case (olay)", () => {
    it("shows the headline, only the known facts, and one quiet word for a conditional answer", () => {
        show(conditionalAnswer, "short", { facts });
        expect(screen.getByRole("heading", { name: conditionalAnswer.headline })).toBeVisible();
        expect(screen.getByText("Sorudan aldıklarım")).toBeInTheDocument();
        expect(screen.getByText("5 ay")).toBeInTheDocument();
        expect(screen.queryByText("İşçi sayısı")).not.toBeInTheDocument();
        expect(screen.queryByText("Bilinmiyor")).not.toBeInTheDocument();
        expect(screen.getByText("Koşullu")).toBeInTheDocument();
        expect(screen.queryByText("Koşullu cevap")).not.toBeInTheDocument();
        expect(screen.queryByText(conditionalAnswer.status_note)).not.toBeInTheDocument();
    });

    it("shows no status word for a definite answer", () => {
        show({ ...conditionalAnswer, status: "definite" }, "short", { facts });
        expect(screen.queryByText("Koşullu")).not.toBeInTheDocument();
        expect(screen.queryByText("Şu durumda değişir")).not.toBeInTheDocument();
    });

    it("lists the two branches the API gives under 'Şu durumda değişir', each with its sources", () => {
        expect(conditionalAnswer.missing_info).toHaveLength(2);
        show(conditionalAnswer, "short", { facts });
        const section = screen
            .getByRole("heading", { name: "Şu durumda değişir" })
            .closest("section")!;
        expect(within(section).getAllByRole("listitem").length).toBeGreaterThanOrEqual(3);
        expect(within(section).getAllByText(/: /)).toHaveLength(2);
        expect(within(section).getByText(/İşçi yer altı işlerinde çalışmaktaysa/)).toBeVisible();
        expect(
            within(section).getAllByRole("button", { name: /Dayanağı aç/ }).length,
        ).toBeGreaterThan(0);
    });

    it("falls back to the known chips of the answer when the case is not at hand", () => {
        show(conditionalAnswer);
        expect(screen.getByText("Kıdem 5 ay")).toBeInTheDocument();
        expect(screen.queryByText("İşçi sayısı")).not.toBeInTheDocument();
    });

    it("lets the user correct a known fact", async () => {
        show(conditionalAnswer, "short", { facts });
        await userEvent.click(screen.getByText("5 ay"));
        expect(screen.getByLabelText("Kıdem değerini düzelt")).toBeInTheDocument();
    });

    it("keeps the missing sources note of a fallback answer", () => {
        show({ ...conditionalAnswer, missing_info: [], source_gap: sourceGap });
        expect(screen.getByText(sourceGap.next_step)).toBeInTheDocument();
        expect(screen.queryByText("Şu durumda değişir")).not.toBeInTheDocument();
    });
});

const withDifferences = {
    ...generalAnswer,
    differences: [
        { text: "Defter türüne göre ceza kademelenir.", citations: [], unreviewed: false },
    ],
    holding_map: { ...generalAnswer.holding_map, rows: [] },
} as Answer;

describe("AnswerView, the rule (bilgi)", () => {
    it("shows 'Önemli farklar' in the detailed mode only, and no holding map in either", () => {
        show(withDifferences, "short");
        expect(screen.queryByText("Önemli farklar")).not.toBeInTheDocument();
        expect(screen.queryByText("Defter türüne göre ceza kademelenir.")).not.toBeInTheDocument();
        cleanup();
        show(withDifferences, "detailed");
        expect(screen.getByRole("heading", { name: "Önemli farklar" })).toBeVisible();
        expect(screen.getByText("Defter türüne göre ceza kademelenir.")).toBeVisible();
        expect(screen.queryByText(/Hüküm haritası/)).not.toBeInTheDocument();
    });

    it("never shows 'Önemli farklar' for a case answer, and an old answer has none", () => {
        show(
            { ...conditionalAnswer, differences: withDifferences.differences } as Answer,
            "detailed",
        );
        expect(screen.queryByText("Önemli farklar")).not.toBeInTheDocument();
        cleanup();
        show(generalAnswer, "detailed");
        expect(screen.queryByText("Önemli farklar")).not.toBeInTheDocument();
    });

    it("lists the branches as the API gives them (it bounds them to two), and names the rest in one line", () => {
        const branches = conditionalAnswer.missing_info.slice(0, 2);
        expect(branches).toHaveLength(2);
        show(
            {
                ...generalAnswer,
                missing_info: branches,
                further_unknowns: ["Yer altı işi", "Kısaltma"],
            } as Answer,
            "detailed",
        );
        const section = screen
            .getByRole("heading", { name: "Duruma göre değişenler" })
            .closest("section")!;
        expect(within(section).getAllByText(/: /)).toHaveLength(3);
        expect(
            within(section).getByText(
                "Netleşmesi gereken diğer bilgiler: Yer altı işi ve Kısaltma",
            ),
        ).toBeVisible();
    });

    it("writes no 'other information' line when none is left over", () => {
        show({ ...generalAnswer, further_unknowns: [] } as Answer, "detailed");
        expect(screen.queryByText(/Netleşmesi gereken diğer bilgiler/)).not.toBeInTheDocument();
    });

    it("shows the headline, the numbered points and their sources, and nothing of a case", () => {
        show(generalAnswer, "short", { facts: { title: "Ceza", facts } as unknown as CaseFacts });
        expect(screen.getByRole("heading", { name: generalAnswer.headline })).toBeVisible();
        expect(screen.queryByText("Genel bilgi")).not.toBeInTheDocument();
        expect(screen.queryByText("Koşullu")).not.toBeInTheDocument();
        expect(screen.queryByText(generalAnswer.status_note)).not.toBeInTheDocument();
        expect(screen.queryByText("Sorudan aldıklarım")).not.toBeInTheDocument();
        expect(screen.queryByText("Bilinmiyor")).not.toBeInTheDocument();
        expect(screen.queryByText("Bildirge cezası")).not.toBeInTheDocument();
        expect(screen.queryByText(/^Hesap:/)).not.toBeInTheDocument();
        const items = screen.getAllByRole("listitem");
        expect(items.length).toBeGreaterThan(0);
        expect(screen.getAllByRole("button", { name: /Dayanağı aç/ }).length).toBeGreaterThan(0);
    });

    it("hides the status of its md. 25 gap answer too, though that is conditional", () => {
        expect(bilgiGapAnswer.status).toBe("conditional");
        show(bilgiGapAnswer, "short", { facts });
        expect(screen.queryByText("Koşullu")).not.toBeInTheDocument();
        expect(screen.queryByText("Sorudan aldıklarım")).not.toBeInTheDocument();
    });

    it("lists what varies with the case in the detailed mode only", () => {
        const { unmount } = renderWithIntl(
            <AnswerView
                answer={generalAnswer}
                mode="short"
                facts={null}
                onOpenCitation={vi.fn()}
            />,
        );
        expect(screen.queryByText("Duruma göre değişenler")).not.toBeInTheDocument();
        unmount();
        show(generalAnswer, "detailed");
        expect(screen.getByText("Duruma göre değişenler")).toBeInTheDocument();
        expect(screen.queryByText("Şu durumda değişir")).not.toBeInTheDocument();
    });
});

const assumed = [
    { key: "yer_alti", label: "Yer altı işi", text: "Yer altı işi değildir." },
    { key: "sozlesme_turu", label: "Sözleşme türü", text: "Sözleşme belirsiz süreli sözleşmedir." },
];

describe("AnswerView assumptions (task 29b-2)", () => {
    const certain = { ...conditionalAnswer, status: "definite", missing_info: [] } as Answer;

    it("writes one 'Varsayım:' line per assumption, in both modes", () => {
        for (const mode of ["short", "detailed"] as const) {
            const { unmount } = renderWithIntl(
                <AnswerView
                    answer={{ ...certain, assumptions: assumed }}
                    mode={mode}
                    facts={null}
                    onOpenCitation={vi.fn()}
                />,
            );
            const section = screen.getByRole("region", { name: "Varsayımlar" });
            expect(within(section).getByRole("heading", { name: "Varsayımlar" })).toBeVisible();
            const list = within(section).getByRole("list");
            expect(
                within(list)
                    .getAllByRole("listitem")
                    .map((li) => li.textContent),
            ).toEqual([
                "Varsayım: Yer altı işi değildir.",
                "Varsayım: Sözleşme belirsiz süreli sözleşmedir.",
            ]);
            unmount();
        }
    });

    it("shows no assumption line when there is none, and reads an answer stored before it", () => {
        expect("assumptions" in conditionalAnswer).toBe(false);
        show(certain);
        expect(screen.queryByRole("region", { name: "Varsayımlar" })).not.toBeInTheDocument();
        expect(screen.queryByText(/^Varsayım:/)).not.toBeInTheDocument();
    });
});

describe("AnswerView modes", () => {
    it("shows the first points in short mode and all of them in detailed mode", () => {
        const { points, short_point_count: shortCount } = conditionalAnswer;
        expect(points.length).toBeGreaterThan(shortCount);
        const { unmount } = renderWithIntl(
            <AnswerView
                answer={conditionalAnswer}
                mode="short"
                facts={null}
                onOpenCitation={vi.fn()}
            />,
        );
        expect(screen.queryByText(points[shortCount]!.text)).not.toBeInTheDocument();
        expect(screen.getByText(points[0]!.text)).toBeInTheDocument();
        unmount();
        show(conditionalAnswer, "detailed");
        expect(screen.getByText(points[shortCount]!.text)).toBeInTheDocument();
    });

    it("adds the reasoning and the status note in detailed mode, and never a holding table", () => {
        const { unmount } = renderWithIntl(
            <AnswerView
                answer={conditionalAnswer}
                mode="short"
                facts={null}
                onOpenCitation={vi.fn()}
            />,
        );
        expect(screen.queryByText("Gerekçe")).not.toBeInTheDocument();
        expect(
            screen.queryByText(conditionalAnswer.holding_map.reasoning_summary),
        ).not.toBeInTheDocument();
        unmount();
        show(conditionalAnswer, "detailed");
        expect(screen.getByText("Gerekçe")).toBeInTheDocument();
        expect(screen.getByText(conditionalAnswer.holding_map.reasoning_summary)).toBeVisible();
        expect(screen.getByText(conditionalAnswer.status_note)).toBeVisible();
        expect(screen.queryByText("Koşullar olaya uyuyor mu?")).not.toBeInTheDocument();
        expect(screen.queryByRole("table")).not.toBeInTheDocument();
    });

    it("hands the tapped source to the viewer", async () => {
        const onOpen = show(conditionalAnswer, "detailed");
        const first = conditionalAnswer.points[0]!.citations[0]!;
        const [link] = screen.getAllByRole("button", { name: `Dayanağı aç: ${first.label}` });
        await userEvent.click(link!);
        expect(onOpen).toHaveBeenCalledWith(
            expect.objectContaining({ source_id: first.source_id }),
        );
    });
});

describe("AnswerView trace line and footer", () => {
    it("is one line with the field and the count, opening to the count per source type", async () => {
        const answer = {
            ...conditionalAnswer,
            read_sources: {
                ...conditionalAnswer.read_sources,
                statute_articles: 3,
                regulations: 2,
                general_letters: 1,
                decisions: 4,
                admin_acts: 0,
            },
        };
        show(answer, "short", { domain: "is_hukuku" });
        const line = screen.getByText("İş hukuku · 10 kaynak incelendi");
        expect(line.closest("details")).not.toHaveAttribute("open");
        expect(screen.queryByText("Okunanlar")).not.toBeInTheDocument();
        await userEvent.click(line);
        expect(line.closest("details")).toHaveAttribute("open");
        expect(
            screen.getByText(/3 madde, 2 yönetmelik\/tebliğ hükmü, 1 genel yazı, 4 karar/),
        ).toBeVisible();
    });

    it("lists the sources that were read once the trace line is opened", async () => {
        const read = {
            ...conditionalAnswer,
            read_sources: {
                ...conditionalAnswer.read_sources,
                items: [conditionalAnswer.read_sources.items[0]!],
            },
        };
        const onOpen = show(read, "short", { domain: "is_hukuku" });
        const label = read.read_sources.items[0]!.label;
        const line = screen.getByText(/kaynak incelendi/);
        await userEvent.click(line);
        const details = line.closest("details")!;
        const link = within(details).getByRole("button", { name: new RegExp(label) });
        expect(link).toBeVisible();
        await userEvent.click(link);
        expect(onOpen).toHaveBeenCalledWith(
            expect.objectContaining({ source_id: read.read_sources.items[0]!.source_id }),
        );
    });

    it("leaves the field out when the turn has none, and the line out when nothing was read", () => {
        const { unmount } = renderWithIntl(
            <AnswerView
                answer={conditionalAnswer}
                mode="short"
                facts={null}
                onOpenCitation={vi.fn()}
            />,
        );
        expect(screen.getByText(/^\d+ kaynak incelendi$/)).toBeInTheDocument();
        unmount();
        const none = {
            ...conditionalAnswer.read_sources,
            statute_articles: 0,
            decisions: 0,
            admin_acts: 0,
            regulations: 0,
            general_letters: 0,
        };
        show({ ...conditionalAnswer, read_sources: none });
        expect(screen.queryByText(/kaynak incelendi/)).not.toBeInTheDocument();
    });

    it("ends with one quiet line: the applied law and the disclaimer", () => {
        show(conditionalAnswer);
        const footer = screen.getByText(/Hukuki görüş değildir\./).closest("footer")!;
        expect(footer.querySelectorAll("p")).toHaveLength(1);
        expect(footer).toHaveTextContent(
            `${conditionalAnswer.applied_law_text} · ${conditionalAnswer.disclaimer}`,
        );
    });
});

describe("SourceGapNote", () => {
    it("lists the topic, the unread sources with their reason, the given facts and the next step", () => {
        renderWithIntl(<SourceGapNote gap={sourceGap} />);
        const lines = screen.getAllByRole("listitem").map((item) => item.textContent);
        expect(lines).toEqual([
            "Konu: İşe iade",
            "Okunamayan kaynaklar: 4857 m.18 (bilgi tabanında yok) ve 7036 m.3 (olay tarihinde yürürlükte değil)",
            "Verdiğiniz bilgiler: Kıdem: 5 ay",
            sourceGap.next_step,
        ]);
    });
});
