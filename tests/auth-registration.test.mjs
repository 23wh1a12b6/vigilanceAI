import assert from "node:assert/strict"
import { readFile } from "node:fs/promises"
import test from "node:test"

import { getAuthMessage } from "../src/lib/auth-errors.js"
import { buildSignUpOptions, classifySignUpResult, isAdministratorRole } from "../src/lib/auth-registration.js"

test("classifies a successful signup session", () => {
  assert.equal(classifySignUpResult({
    user: { id: "user-1", identities: [{ identity_id: "identity-1" }] },
    session: { user: { id: "user-1" } },
  }), "authenticated")
})

test("classifies duplicate accounts without exposing account existence", () => {
  assert.equal(classifySignUpResult({
    user: { id: "user-1", identities: [] },
    session: null,
  }), "duplicate")
  assert.match(
    getAuthMessage({ code: "user_already_exists" }, "sign-up"),
    /If you already have an account, sign in instead/,
  )
})

test("requires email confirmation when signup returns no session", () => {
  assert.equal(classifySignUpResult({
    user: { id: "user-1", identities: [{ identity_id: "identity-1" }] },
    session: null,
  }), "confirmation-required")
})

test("maps invalid credentials to a safe sign-in message", () => {
  assert.equal(
    getAuthMessage({ message: "Invalid login credentials" }, "sign-in"),
    "Invalid email or password.",
  )
})

test("maps network and expired-session errors separately", () => {
  assert.match(
    getAuthMessage({ name: "AuthRetryableFetchError", message: "Failed to fetch" }, "sign-in"),
    /Could not reach Supabase Auth/,
  )
  assert.match(
    getAuthMessage({ code: "refresh_token_not_found" }, "sign-in"),
    /session has expired/i,
  )
})

test("administrator login role check rejects viewer and unknown roles", () => {
  assert.equal(isAdministratorRole("administrator"), true)
  assert.equal(isAdministratorRole("viewer"), false)
  assert.equal(isAdministratorRole("security_officer"), false)
  assert.equal(isAdministratorRole(undefined), false)
})

test("dedicated administrator routes are registered without adding an admin signup role", async () => {
  const app = await readFile(new URL("../src/App.tsx", import.meta.url), "utf8")
  const authPage = await readFile(new URL("../src/pages/AuthPages.tsx", import.meta.url), "utf8")
  assert.match(app, /path="\/admin\/login"/)
  assert.match(app, /path="\/admin\/register"/)
  assert.match(app, /requireAuthentication \/>/)
  assert.match(app, /path="admin" element={<AdminDashboard \/>}/)
  assert.match(app, /Navigate to="\/admin\/login"/)
  assert.match(authPage, /signInWithPassword/)
  assert.match(authPage, /role = await getProfileRole\(data\.user\.id\)/)
  assert.match(authPage, /isAdministratorRole\(role\)/)
  assert.match(authPage, /navigate\(isAdminMode \? "\/admin" : "\/"/)
  assert.match(authPage, /signUp\(\{/)
  assert.match(authPage, /role could not be verified|default viewer role could not be verified/i)
  assert.doesNotMatch(authPage, /data:\s*\{[^}]*role\s*:/)
})

test("browser authentication persists Supabase sessions and supports logout without server secrets", async () => {
  const client = await readFile(new URL("../src/lib/supabase/client.ts", import.meta.url), "utf8")
  const provider = await readFile(new URL("../src/auth/AuthProvider.tsx", import.meta.url), "utf8")
  const app = await readFile(new URL("../src/App.tsx", import.meta.url), "utf8")

  assert.match(client, /persistSession:\s*true/)
  assert.match(client, /autoRefreshToken:\s*true/)
  assert.doesNotMatch(client, /SUPABASE_SERVICE_ROLE_KEY|SUPABASE_SERVICE_ROLE/i)
  assert.match(provider, /onAuthStateChange/)
  assert.match(provider, /supabase\.auth\.signOut/)
  assert.match(app, /requireAuthentication/)
  assert.match(app, /allowed=\{\["administrator"\]\}/)
})

test("signup metadata cannot request an elevated role and database policy blocks client escalation", async () => {
  const options = buildSignUpOptions("Example User", "http://localhost:5173/auth/callback")
  assert.deepEqual(options, {
    data: { full_name: "Example User" },
    emailRedirectTo: "http://localhost:5173/auth/callback",
  })

  const foundation = await readFile(
    new URL("../supabase/migrations/20261027103511_vigilanceai_foundation.sql", import.meta.url),
    "utf8",
  )
  const hardening = await readFile(
    new URL("../supabase/migrations/20261027103531_vigilanceai_harden_privilege_boundary.sql", import.meta.url),
    "utf8",
  )
  const signupTrigger = foundation.match(
    /create or replace function private\.handle_new_user\(\)[\s\S]*?\n\$\$;/i,
  )?.[0]
  assert.ok(signupTrigger)
  assert.match(signupTrigger, /insert into public\.profiles \(id, full_name\)/i)
  assert.doesNotMatch(signupTrigger, /\brole\b/i)
  assert.match(foundation, /role text not null default 'viewer'/i)
  assert.match(hardening, /before update of role on public\.profiles/i)
  assert.match(hardening, /raise exception 'Profile roles are managed by trusted database operators only'/i)
})
