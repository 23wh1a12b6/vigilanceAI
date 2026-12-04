export function classifySignUpResult(data) {
  if (data.user && Array.isArray(data.user.identities) && data.user.identities.length === 0) {
    return "duplicate"
  }
  if (!data.user) return "missing-user"
  if (!data.session) return "confirmation-required"
  if (data.session.user.id !== data.user.id) return "invalid-session"
  return "authenticated"
}

export function buildSignUpOptions(fullName, emailRedirectTo) {
  return {
    data: { full_name: fullName },
    emailRedirectTo,
  }
}

export function isAdministratorRole(role) {
  return role === "administrator"
}
