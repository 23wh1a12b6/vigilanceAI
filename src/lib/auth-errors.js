export function getAuthMessage(error, operation) {
  const failure = typeof error === "object" && error !== null ? error : {}
  const value = `${String(failure.code ?? "")} ${String(failure.message ?? error ?? "")}`.toLowerCase()

  if (value.includes("email_not_confirmed") || value.includes("email not confirmed")) {
    return "This account still requires email confirmation. To allow immediate sign-in, disable Confirm email under Authentication > Sign In / Providers > Email in your Supabase project."
  }
  if (value.includes("weak_password") || value.includes("password should be")) {
    return "Choose a stronger password that meets the requirements."
  }
  if (failure.status === 429 || value.includes("rate limit") || value.includes("too many requests")) {
    return "Too many attempts. Wait a moment and try again."
  }
  if (value.includes("invalid login credentials") || value.includes("invalid_credentials") || value.includes("user not found")) {
    return "Invalid email or password."
  }
  if (value.includes("already registered") || value.includes("user_already_exists") || value.includes("email_exists")) {
    return operation === "sign-in" ? "Invalid email or password." : "We could not create the account with those details. If you already have an account, sign in instead."
  }
  if (value.includes("email_address_invalid")) {
    return "Enter a valid email address."
  }
  if (
    value.includes("session_expired")
    || value.includes("session_not_found")
    || value.includes("refresh_token_not_found")
    || value.includes("invalid_refresh_token")
    || value.includes("refresh token")
    || value.includes("token_expired")
    || value.includes("jwt expired")
    || value.includes("invalid_jwt")
    || value.includes("bad_jwt")
    || value.includes("token has expired")
  ) {
    return "Your session has expired. Sign in again."
  }
  if (
    failure.name === "AuthRetryableFetchError"
    || value.includes("failed to fetch")
    || value.includes("networkerror")
    || value.includes("network error")
    || value.includes("network request failed")
    || value.includes("load failed")
    || value.includes("connection refused")
    || value.includes("failed to connect")
    || value.includes("timed out")
    || value.includes("timeout")
  ) {
    return "Could not reach Supabase Auth. Check your connection and Supabase project URL, then try again."
  }
  return "We could not complete that request. Check your connection and try again."
}
