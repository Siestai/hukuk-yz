import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { HarbourMark } from "./harbour-mark";

describe("HarbourMark", () => {
    it("draws with token classes only, no color attribute or style", () => {
        const { container } = render(<HarbourMark />);
        const shapes = [...container.querySelectorAll("circle, line")];
        expect(shapes).toHaveLength(3);
        for (const shape of shapes) {
            expect(shape.hasAttribute("fill")).toBe(false);
            expect(shape.hasAttribute("stroke")).toBe(false);
            expect(shape.hasAttribute("style")).toBe(false);
        }
        expect(container.innerHTML).not.toMatch(/#[0-9a-f]{3,8}\b|rgb|hsl|oklch/i);
        expect(container.innerHTML).not.toContain("stroke-navy");
        expect(container.querySelector("circle")).toHaveClass("stroke-ink-3");
        expect(container.querySelector("line")).toHaveClass("stroke-accent");
    });

    it("turns the ring while busy and breathes the dot while idle", () => {
        const idle = render(<HarbourMark />).container;
        expect(idle.querySelector("circle")).not.toHaveClass("animate-spin-slow");
        expect(idle.querySelectorAll("circle")[1]).toHaveClass("animate-breathe");
        const busy = render(<HarbourMark busy />).container;
        expect(busy.querySelector("circle")).toHaveClass("animate-spin-slow");
        expect(busy.querySelectorAll("circle")[1]).not.toHaveClass("animate-breathe");
    });
});
