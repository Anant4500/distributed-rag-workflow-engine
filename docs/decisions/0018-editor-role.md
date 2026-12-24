# ADR 0018 — Who may add documents: the role "editor"

- Status: implemented and tested
- Date: 2026-12-24

## Problem

Every member could upload documents. But all answers are based on them, for everybody in the organization. One old or wrong file leads to wrong answers with a source that looks right, and no limit
of size or number can notice that.

Giving this right only to owners and admins is not enough either. The person who knows a document best, for example in the HR department, is often no admin, and an admin can do much more: let people in, allow external AI, see the analytics.

## Decision

A fourth role between member and admin. Each role may do what the one before may, and a little more.

| | Member | Editor | Admin | Owner |
|---|---|---|---|---|
| Ask questions, read and download documents, start workflows | Yes | Yes | Yes | Yes |
| Add, process again and delete documents | No | **Yes** | Yes | Yes |
| Allow external AI for a document, see the analytics | No | No | Yes | Yes |
| Invite and accept members, remove members and editors | No | No | Yes | Yes |
| Decide who is an editor, admin or owner, replace the organization ID, choose the color | No | No | No | Yes |

- **Only owners decide who is an editor.** They change the role on the Members page, or invite somebody as an editor. Admins let people in as members. They can remove an editor from the organization, but not change the role.
- **A new role counts at once,** because the role is read from the database with every request ([ADR 0004](0004-authentication-tokens.md)).
- **Documents belong to the organization** and not to the person who added them. Editors manage all of them. Somebody who is a member again cannot delete what they added before.
- **What leaves the server stays with owners and admins.** An editor cannot allow external AI, not even for their own upload.

**Never ask for "not a member".** Several rules did: "if the role is not member, show the page for admins". With a role in between, that would have let editors remove people. Now every rule names the lowest role
that may do something. `test_access.py` tries every route with every role.

Migration `0013_editor_role` only allows the new value. Nobody gets the role by it, and documents that members have added stay.

## Consequences

- Members of an existing organization can no longer add documents until an owner makes them editors. In our own database, only owners and admins had added some.
- Somebody has to be asked if a document is missing. The Documents page tells members who that can be.
- An editor can delete all documents. The audit log says who did it, but there is no way to get them back.

## Alternatives

- **Roles that each owner puts together:** the most flexible, and the first idea. But so far there is only one right that differs, the rules would have to be data and not code, and the tests could not try all
  combinations. One wrong setting could give somebody more power than intended. The rules have one place each, so this can still be added.
- **A switch "members may add documents" for the whole organization:** simple, but it would be everybody or nobody.
- **Members suggest a document, and an admin accepts it:** nobody needs a new role, but somebody has to read every suggestion.
