import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Calculation } from "@/lib/chat-types";
import { renderWithIntl } from "@/test/intl";
import { CalculationBox } from "./calculation-box";

const CONDITION = "60 yaş koşulu (5510 m.Geçici 9) hesaplanmamıştır; ayrıca sağlanmalıdır.";
const SUMMARY = "Koşulların en erken sağlandığı tarih 28.02.2030 (7.000 gün prim koşuluyla).";

const computed: Calculation = {
    title: "Eksik prim günü ve en erken tarih",
    needs: [],
    inputs: ["İlk sigortalılık (işe giriş) tarihi: 01.02.2006", "Bugüne kadarki prim günü: 5.800"],
    alternatives: [
        {
            label: "7.000 gün prim",
            ref: "5510 m.Geçici 9",
            missing_days: 1200,
            years_met_on: null,
            earliest: "2030-02-28",
            open_conditions: [],
        },
        {
            label: "25 yıl sigortalılık ve 4.500 gün prim",
            ref: "5510 m.Geçici 9",
            missing_days: 0,
            years_met_on: "2031-02-01",
            earliest: "2031-02-01",
            open_conditions: ["60 yaş"],
        },
    ],
    earliest: "2030-02-28",
    summary: SUMMARY,
    assumptions: ["Bugünden sonra kesintisiz çalışıldığı varsayılmıştır."],
    conditions: [CONDITION],
};

describe("CalculationBox", () => {
    it("shows what code computed: each alternative, the earliest date, the assumptions", () => {
        renderWithIntl(<CalculationBox calculation={computed} />);

        expect(screen.getByText("En erken: 28.02.2030")).toBeInTheDocument();
        expect(screen.getByText("Eksik prim günü: 1.200")).toBeInTheDocument();
        expect(screen.getByText("Eksik prim günü: 0")).toBeInTheDocument();
        expect(
            screen.getByText("Sigortalılık süresinin dolduğu tarih: 01.02.2031"),
        ).toBeInTheDocument();
        expect(screen.getByText("Hesaplanmayan koşul: 60 yaş")).toBeInTheDocument();
        expect(screen.getByText(SUMMARY)).toBeInTheDocument();
        expect(screen.getByText("Varsayımlar")).toBeInTheDocument();
        expect(screen.getByText(CONDITION)).toBeInTheDocument();
    });

    it("says what is missing when nothing could be computed", () => {
        renderWithIntl(
            <CalculationBox
                calculation={{
                    ...computed,
                    alternatives: [],
                    earliest: null,
                    summary: null,
                    assumptions: [],
                    conditions: [],
                    needs: ["Okunan kaynaklarda doğrulanmış sayısal eşik bulunamamıştır"],
                }}
            />,
        );

        expect(screen.getByText("Hesap için eksik")).toBeInTheDocument();
        expect(screen.queryByText(/En erken/)).not.toBeInTheDocument();
    });

    it("lists the needs of a calculation the engine does not make", () => {
        renderWithIntl(
            <CalculationBox
                calculation={{
                    title: "Kıdem tazminatı",
                    needs: ["Son brüt ücret"],
                    inputs: [],
                    alternatives: [],
                    assumptions: [],
                    conditions: [],
                }}
            />,
        );

        expect(screen.getByText("Son brüt ücret gerekli")).toBeInTheDocument();
    });
});

describe("CalculationBox with an answer stored before task 154c", () => {
    it("reads a calculation that has only a title and needs", () => {
        const stored = { title: "Kıdem tazminatı", needs: ["Son brüt ücret"] } as Calculation;

        renderWithIntl(<CalculationBox calculation={stored} />);

        expect(screen.getByText("Son brüt ücret gerekli")).toBeInTheDocument();
    });
});
