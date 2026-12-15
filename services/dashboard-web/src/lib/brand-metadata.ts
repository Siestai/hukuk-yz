import type { Metadata } from "next";

/** The dashboard is internal: a title and a short description, and no indexing. */
export function brandMetadata(brand: { name: string; description: string }): Metadata {
    return {
        title: brand.name,
        description: brand.description,
        applicationName: brand.name,
        robots: { index: false, follow: false },
    };
}
