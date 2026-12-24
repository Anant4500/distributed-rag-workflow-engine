# Design

The pictures in this folder were approved on 24 December 2026, before the new website was built. They
show every page on a computer and on a phone. They still say "RAG Engine": the name **Evidoc** (evidence
and documents) was chosen after that. People, organization IDs and most numbers in them are made up.

## Rules

- **Every organization has a color.** The frame, the buttons and the source numbers use it, so people
  always see where they are. Pages that belong to no organization are slate grey.
- **What is selected joins the white page**, such as the menu item of the current page.
- **Sources are plain numbers** in the color of the organization, without circles.
- **Only true statements** on the start page: no invented customers, reviews or numbers.
- Red is for errors and for deleting, yellow for warnings and for questions without an answer.

| What | Where |
|---|---|
| Name of the app | `frontend/src/brand.ts` |
| Colors | `frontend/src/index.css`, names in `frontend/src/colors.ts` |
| Color of an organization | `organizations.color` in the database. A new one gets the color that its owner sees least (`backend/app/services/organizations.py`). Owners can change it on the Members page |
| Frame with the colored menu | `frontend/src/features/frame`. Every page in it is a `<Page>` with a title (`frontend/src/router.tsx`) |
| Frame of the pages before the app | `frontend/src/features/auth/Entrance.tsx`: sign in, create account, invitation |
| Fields and buttons | `frontend/src/components/fields.tsx`, `buttonLook.ts`; at the top right of a page `features/frame/actions.tsx` |
| Panel next to a page | `frontend/src/components/Columns.tsx` |
| Questions before something is done | `frontend/src/components/Confirm.tsx` |
| Colors of the chart | `frontend/src/features/analytics/OutcomesChart.tsx`. The red is brighter than in the pictures: next to green, ochre, rust and olive, color-blind people could not see the old one |
| Fonts | Bricolage Grotesque for headings, Onest for everything else. Both are free (SIL Open Font License) and come from our own address |

Tests check that text is easy to read in every color (`frontend/e2e/colors.spec.ts`), and that the parts of
the chart can be told apart, also by color-blind people (`frontend/e2e/analytics.spec.ts`).
