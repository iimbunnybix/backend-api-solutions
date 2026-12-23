# 129 · Customers' delivery notes vanished whenever they edited their profile in an older app version

## Problem
A grocery delivery app added a "delivery notes" field ("Leave at the back door",
"Ring twice") in API version 2. About a third of active customers were still on
app version 1, which keeps working against the same `PUT /profile` endpoint.

Within a week support had a steady stream of complaints: drivers rang doorbells at
night and left bags at the wrong door. Customers insisted they had saved notes, and
they had. Each time the same customer changed their name or email on an old phone
or tablet, the notes were gone.

## Root cause
`PUT /profile` replaces the whole profile, and the handler filled every field the
body did not include with its default (`""`). App version 1 loads the profile into
a model that has no `delivery_notes` field, so it never sends one back. The server
could not tell "this client wants the notes cleared" from "this client has never
heard of notes", and treated both as "clear". Adding a field to a full-replace
resource is only backward compatible if old clients' silence is not read as a value.

## Solution
- Each field records the **API version that introduced it** (`PROFILE_FIELDS`).
- The client's version comes from the `Api-Version` header; an app that sends none
  is the oldest version.
- On PUT, fields the client's version knows are **replaced** from the body; fields
  **newer than the client** keep their stored value.
- PUT is still a full replace for everything the client can see: a missing known
  field, a field from a newer version, or an unknown field is a 400. Clearing a field
  means sending it as `""`.
- GET returns only the fields the client's version knows, so an old app sees the
  shape it was built for.

The tests show the original handler erasing the notes and the fixed one keeping them,
while a version 2 app can still change or clear them.

## Trade-offs
- Every field needs its version recorded, and the header must be sent by every new
  app build. A forgotten header is treated as the oldest version, which is the safe
  direction (fields are kept, not cleared).
- `PATCH` with only the changed fields avoids the problem for new clients, but the
  installed old apps still send PUT, so the server has to handle them anyway.
- An alternative is optimistic concurrency with an `ETag`: it stops lost updates
  between two clients but not this one, because the old app's PUT is based on the
  latest version.

## Run
```bash
python -m unittest -v test_solution.py
```
