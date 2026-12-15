import { brandIconResponse } from "@hukuk/web-core/components/brand-image";

export const size = { width: 180, height: 180 };
export const contentType = "image/png";

export default function AppleIcon() {
    return brandIconResponse(size.width);
}
