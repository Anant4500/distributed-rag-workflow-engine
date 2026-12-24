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
| Name of the app | `frontend/src/brand.ts`, and `backend/app/services/email_texts.py` for emails |
| Colors | `frontend/src/index.css`, names in `frontend/src/colors.ts` |
| Color of an organization | `organizations.color` in the database. A new one gets the color that its owner sees least (`backend/app/services/organizations.py`). Owners can change it on the Members page |
| Frame with the colored menu | `frontend/src/features/frame`. Every page in it is a `<Page>` with a title (`frontend/src/router.tsx`) |
| Frame of the pages before the app | `frontend/src/features/auth/Entrance.tsx`: sign in, create account, invitation, forgot password, new password, confirm the address |
| Fields and buttons | `frontend/src/components/fields.tsx`, `buttonLook.ts`; at the top right of a page `features/frame/actions.tsx` |
| Panel next to a page | `frontend/src/components/Columns.tsx` |
| Questions before something is done | `frontend/src/components/Confirm.tsx` |
| Colors of the chart | `frontend/src/features/analytics/OutcomesChart.tsx` |
| Fonts | Bricolage Grotesque for headings, Onest for everything else. Both are free (SIL Open Font License) and come from our own address |

## What differs from the pictures

- **The red of the chart** is brighter. Next to green, ochre, rust and olive, people with the common kinds of
  color blindness could not tell the old one from "Answered".
- **Small areas on a color**, such as "2 waiting", are darker than the color and not lighter. In ochre, white
  text was hard to read on the lighter ones.
- **On a phone, "Remove" and "Leave"** are below the email address. In the picture they were missing.
- **The choice of the color** is on the Members page. It was in no picture.
- **Forgot password, new password and confirming the address** came later, so there are no pictures of them. They use the frame of "Sign in".
- **Emails** have the name and the colors of the website (`backend/app/services/email_texts.py`). A test compares them.
- **Enter sends a question** on a computer, and Shift+Enter begins a new line.

## Tests

`frontend/e2e/every-page.spec.ts` opens every page on a computer and on a phone. It checks that text has enough
contrast, that a screen reader finds a name for every link, button and field, that nothing is wider than the
screen, and that the browser reports no errors. On a computer, it also goes through seven pages with the Tab key,
and checks that people always see where they are. Each page has tests of its own as well. The parts of the chart are checked for color blindness in `analytics.spec.ts`.
