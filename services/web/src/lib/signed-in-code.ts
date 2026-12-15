/**
 * Inside the chat the user is signed in, so a 401 means the session ran out, not that a password is
 * wrong (which is what `unauthorized` says on the login page). Every error shown in the chat goes
 * through this: a failed send, a stream `error` event, a saved error turn, feedback, pinning.
 */
export function signedInCode(code: string | undefined): string | undefined {
    return code === "unauthorized" ? "session_expired" : code;
}
