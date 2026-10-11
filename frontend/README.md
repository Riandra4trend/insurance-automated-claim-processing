# Claim Triage — web frontend

Single-page app for the motor-claim triage system: the policyholder portal (mobile-first), the claims-officer
workbench, supervisor / committee approvals and dashboard, SIU (fraud queue, cases, link graph), surveyor
reports and claims-ops administration (rule tables, checklists, settings, users, pricing, webhooks, data, audit).

Stack: Vite + React 19 + TypeScript (strict), Tailwind CSS v4 (`@tailwindcss/vite`, tokens in `src/index.css`
`@theme`), TanStack Query v5, React Router v7, lucide-react icons and d3-force for the link graph. Charts are plain SVG.

## Run in development

The backend (FastAPI, in `../backend`) must be running on port 8000. Then:

```bash
npm install && npm run dev
```

Open http://localhost:5173. The Vite dev server proxies `/api` to `http://localhost:8000`; point it elsewhere with
`API_PROXY_TARGET`, e.g. `API_PROXY_TARGET=http://localhost:8011 npm run dev`.

Outside production the login page shows quick-login buttons for the seeded demo accounts (password `demo1234`):
`siti`, `budi`, `dewi.k` (policyholders), `officer`, `officer2` (personal limit Rp15 jt), `supervisor`,
`supervisor2`, `committee`, `siu`, `surveyor`, `admin`.

## Build

```bash
npm run build      # tsc -b (type check, zero errors) + vite build -> dist/
npm run preview    # serve dist/ locally (also proxies /api)
```

## Docker

`Dockerfile` builds the app with Node and serves `dist/` with nginx (`nginx.conf`): SPA fallback to `index.html`,
`/api/` proxied to `http://backend:8000`, uploads up to 300 MB.

```bash
docker build -t claim-triage-web .
docker run --network <compose-network> -p 8080:80 claim-triage-web   # needs a service named "backend"
```

## Authentication

`GET /api/v1/auth/config` decides the login mode:

- `local` — username / password against `POST /auth/login`; the JWT is sent as `Authorization: Bearer`.
- `keycloak` — OpenID Connect Authorization Code flow with PKCE (no library, `src/auth/oidc.ts`). Configure the
  Keycloak client as a public client with redirect URI `<origin>/auth/callback` and post-logout redirect
  `<origin>/login`; tokens are refreshed a minute before they expire.

Any 401 from the API ends the session and returns to `/login`. Navigation and landing page follow the user's roles
(the union of all menus for users with several roles).

## Project layout

```
src/
  api/        client.ts (fetch wrapper, ApiError), types.ts (response shapes), hooks.ts (TanStack Query hooks)
  auth/       session, OIDC, AuthContext, guards, login / register / callback pages, role navigation
  components/ Badge, StatusBadge, Button, Dialog, Tabs, Table, Toast, ConfidenceBar, SlaChip, MoneyRange,
              FileUpload, ChecklistView, EvidenceViewer, BBoxOverlay, Graph, Field, Layout, ...
  lib/        format.ts (IDR, ranges, dates, durations), storage.ts (guarded localStorage), hooks, download
  pages/      portal/, officer/ (queue, intake, workbench/), supervisor/, siu/, surveyor/, admin/
  i18n.ts     bilingual dictionary (Bahasa Indonesia default, English) + enum labels + React provider
  App.tsx     routes, main.tsx bootstrap
```

## Notes on behaviour

- **Language**: the ID/EN toggle is stored in `localStorage` (`ct.lang`); API labels arrive as `{id, en}` objects.
- **Evidence views are audited.** Page images are signed, short-lived URLs and every image request is logged as a
  view (it also unlocks the recommendation when it is hidden until evidence is opened). The workbench therefore
  shows text tiles instead of image thumbnails and loads one page image at a time; expired URLs are refreshed
  automatically.
- **Polling**: the wizard / status page poll `GET /claims/{id}/status` every 3 s while files are processed; the
  workbench polls the same endpoint every 4 s while the pipeline runs and then refetches the (audited) claim once.
- Bounding boxes (`bbox`, `polygon`, `vehicle_bbox`, OCR lines) are normalised 0..1 and drawn with an SVG overlay
  (`viewBox="0 0 1 1"`, `preserveAspectRatio="none"`) over the page image.
