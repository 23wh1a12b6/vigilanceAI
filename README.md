# React + TypeScript + Vite

## Supabase authentication setup

Copy `.env.example` to `.env.local`, fill in the Supabase project URL and publishable key, and restart Vite. Public registration is handled by Supabase Auth; it does not use a FastAPI registration endpoint. Registering creates a `viewer` profile by default. The separate `/admin/login` and `/admin/register` pages use the same Supabase accounts; administrator registration does not grant administrator privileges. The administrator sign-in page verifies the protected profile role and redirects authorized accounts to the strict `/admin` dashboard. That route requires both an authenticated Supabase session and the `administrator` profile role.

The Supabase Auth URL configuration must allow the app's local redirect URLs, including `http://localhost:5173/auth/callback` and `http://localhost:5174/auth/callback` if both development ports are used. With email confirmation enabled, registration asks the user to confirm by email before signing in.

The browser signs in directly through Supabase Auth using the public `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` (or legacy `VITE_SUPABASE_ANON_KEY`) values from the root `.env.local`; the backend loads its separate server-side settings from `backend/.env` or process environment. The backend accepts `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` (or legacy `SUPABASE_ANON_KEY` / `SUPABASE_KEY`), and `SUPABASE_SERVICE_ROLE_KEY` for authenticated API requests. Keep the service-role key only in the backend environment. Evidence storage is optional and is not required for signup or login.

Administrator authentication uses the account's Supabase email and password; there is no shared predefined password or separate username credential. To bootstrap the first administrator, register and confirm the intended account, verify its email in Supabase Authentication → Users, then have a trusted operator run this targeted update in the SQL Editor using that exact email:

```sql
update public.profiles as p
set role = 'administrator'
from auth.users as u
where p.id = u.id
  and lower(u.email) = lower('verified-admin@your-domain.example');
```

Confirm exactly one profile row was updated. Sign in at `/admin/login`; successful administrator authentication opens `/admin`. The `/admin/register` flow only creates a viewer account and cannot assign a role. Never place passwords or service-role keys in frontend code or environment variables.

This template provides a minimal setup to get React working in Vite with HMR and some Oxlint rules.

Currently, two official plugins are available:

- [@vitejs/plugin-react](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react) uses [Oxc](https://oxc.rs)
- [@vitejs/plugin-react-swc](https://github.com/vitejs/vite-plugin-react/blob/main/packages/plugin-react-swc) uses [SWC](https://swc.rs/)

## React Compiler

The React Compiler is not enabled on this template because of its impact on dev & build performances. To add it, see [this documentation](https://react.dev/learn/react-compiler/installation).

## Expanding the Oxlint configuration

If you are developing a production application, we recommend enabling type-aware lint rules by installing `oxlint-tsgolint` and editing `.oxlintrc.json`:

```json
{
  "$schema": "./node_modules/oxlint/configuration_schema.json",
  "plugins": ["react", "typescript", "oxc"],
  "options": {
    "typeAware": true
  },
  "rules": {
    "react/rules-of-hooks": "error",
    "react/only-export-components": ["warn", { "allowConstantExport": true }]
  }
}
```

See the [Oxlint rules documentation](https://oxc.rs/docs/guide/usage/linter/rules) for the full list of rules and categories.
