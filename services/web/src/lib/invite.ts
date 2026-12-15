/** The shortest password the API accepts (`MIN_PASSWORD_LENGTH` of `app.auth`). */
export const MIN_PASSWORD_LENGTH = 12;

export type PasswordProblem = "tooShort" | "mismatch" | null;

/** What is wrong with the two password fields, checked before anything is sent. */
export function passwordProblem(password: string, repeat: string): PasswordProblem {
    if (password.length < MIN_PASSWORD_LENGTH) return "tooShort";
    return password === repeat ? null : "mismatch";
}
