export type SignUpOutcome =
  | "authenticated"
  | "confirmation-required"
  | "duplicate"
  | "invalid-session"
  | "missing-user"

export declare function classifySignUpResult(data: {
  user: { id: string; identities?: unknown[] | null } | null
  session: { user: { id: string } } | null
}): SignUpOutcome

export declare function buildSignUpOptions(
  fullName: string,
  emailRedirectTo: string,
): {
  data: { full_name: string }
  emailRedirectTo: string
}

export declare function isAdministratorRole(role: unknown): role is "administrator"
