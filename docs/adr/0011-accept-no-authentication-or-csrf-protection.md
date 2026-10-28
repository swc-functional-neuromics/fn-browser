# Accept no authentication or CSRF protection, documented as a limitation

## Status

Accepted — 2026-10-26

## Context

`save_qc` is the only route in the app that writes to disk, and it's
reachable by anyone or anything that can send it an HTTP POST — there's no
login, no session, no CSRF token, and no check of a request's origin.
Confirmed this is also the *only* write path in the whole package: nothing
else in `brain_browser` ever writes, deletes, or renames a file, so the
worst case of this gap is a wrong or vandalized QC verdict/notes, never
damage to the underlying TIFFs, rawdata, or pipeline logs.

The app defaults to binding `127.0.0.1` only. Binding beyond that (the
`--host` flag) is strictly worse — it lets any other machine on the network
send a write directly, no browser or victim required — but staying on
`127.0.0.1` doesn't fully close the gap either: a malicious page loaded in
the same browser used to run the app can still get that browser to submit
a forged POST to `127.0.0.1`, since that's just a destination address from
the browser's point of view, unrelated to which page initiated the
request.

Three ways to actually close this were considered, roughly in order of how
proportionate each is to a small local tool:

1. A CSRF token on the write form — closes the forgery vector regardless of
   binding, adds no user-management surface, since the app still wouldn't
   have any concept of "a user."
2. A shared secret for write requests, if this is ever run somewhere
   reachable beyond localhost on shared infrastructure — a token printed
   at startup that `save_qc` must see on the request. Answers "does this
   requester know the secret," not "who is this requester."
3. Real per-reviewer accounts, only if per-reviewer accountability (who
   actually marked this bad) becomes a real requirement — a bigger step,
   since `QCRecord` has no `reviewer` field today and this means modeling
   identity for the first time, not just hardening what's there.

None of these were implemented.

## Decision

No authentication or CSRF protection is implemented. The app is built for
one person running it against `127.0.0.1`; this is an accepted, documented
limitation (see the README), not an oversight.

## Consequences

- The worst case of this gap being exploited is a forged or vandalized QC
  verdict/notes entry — not loss of or access to the underlying imaging
  data, which this app has no write path to at all.
- Operators should not assume staying on the `127.0.0.1` default fully
  closes the CSRF route described above — only a CSRF token (option 1)
  actually would.
- If this app is ever run somewhere reachable beyond localhost, or
  per-reviewer accountability becomes a real requirement, this decision
  should be revisited *before* that happens, using the three options
  above as the starting point, not after something goes wrong.
- This ADR should be marked superseded, not silently reinterpreted, if any
  of the above is ever implemented.
