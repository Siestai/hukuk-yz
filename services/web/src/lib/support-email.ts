/**
 * The support address shown on the login page, read from `SUPPORT_EMAIL` at request time (not a
 * `NEXT_PUBLIC_` variable, so changing it needs a restart, not a rebuild). Empty or not an address
 * (no `@`, spaces) means "none": the page then shows the line without an address.
 */
export function supportEmail(): string | null {
    const value = process.env.SUPPORT_EMAIL?.trim() ?? "";
    return /^[^\s@?&,;<>"'()]+@[^\s@?&,;<>"'()]+\.[^\s@?&,;<>"'()]+$/.test(value) ? value : null;
}
