# Frontend

React 19 + TypeScript 5.9 + Vite 8 + Tailwind CSS 4, with React Router and TanStack Query.

```powershell
npm install
npm run dev        # http://127.0.0.1:5173 (proxies /api, /health, /ready to the API on :8000)
npm run lint       # oxlint
npm run typecheck  # tsc -b
npm run build      # production build into dist/
npm test           # tests of dist/ in a real browser (Playwright, uses Edge or Chrome)
npm run gen:api    # regenerate src/api/schema.d.ts from src/api/openapi.json
```

Or run it in Docker with the rest of the stack: `docker compose up` (from the repo root).

## Layout

```
src/
  api/          client.ts (typed fetch client), openapi.json + schema.d.ts (generated, committed)
  brand.ts      the name of the app
  colors.ts     the colors that an organization can have (values in index.css)
  components/   shared UI (Logo, Icon, fields)
  features/     one folder per feature: data hooks + components (frame/ = menu and page titles)
  pages/        route-level screens
  router.tsx    route table
  main.tsx      app bootstrap (QueryClient + Router)
e2e/            browser tests, which answer the requests to the API themselves
```

The look of all pages is in [docs/design](../docs/design/README.md).

## Keeping API types in sync

After changing the backend API:

```powershell
cd ..\backend; uv run python scripts/export_openapi.py
cd ..\frontend; npm run gen:api
```

CI fails if these generated files are out of date.

## Why the npm scripts call `node node_modules/...`

The scripts run each tool's JavaScript entry point directly instead of the usual `.bin` shims.
On Windows, the shims break when the project path contains `&` (as this repository's folder does),
because `cmd.exe` treats `&` as a command separator. Calling `node` with a relative path works on
every OS and in any folder.
