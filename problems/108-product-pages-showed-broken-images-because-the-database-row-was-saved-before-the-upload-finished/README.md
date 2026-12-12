# 108 · Product pages showed broken images because the database row was saved before the upload finished

## Problem
A marketplace lets sellers add product photos from its mobile app. The app
calls `POST /products/{id}/images`; the API inserts an `images` row with the
object key and returns a presigned URL, and the app then uploads the photo
straight to object storage. The product page renders an `<img>` for every
row.

Sellers often add photos from a warehouse floor with poor signal. After a
campaign that asked sellers to add more photos, buyers started seeing broken
image icons and half-grey photos on product pages, and conversion on those
listings dropped. The storage bucket and the CDN were healthy: the files
behind the broken images had simply never been uploaded, or only part of them
had.

In the simulation (1,000 uploads, a seeded flaky network where 8% of uploads
are abandoned and 2% are cut off half-way), the original flow publishes
**108 broken images**: 92 rows with no file at all and 16 pointing at a
truncated file.

## Root cause
**The database row, which is what makes an image visible, was committed
before the upload it describes had happened.** Two systems (the database and
object storage) are written in two steps, and the step that publishes came
first. Nothing ever checked that the second step finished, or that what
arrived was the whole file, and nothing cleaned up rows whose upload never
came. The app cannot fix this itself: once it loses signal or is closed, it
never gets the chance to report the failure.

## Solution
`ImageCatalog` makes the row describe intent until the file is proven:

1. **`start_upload` inserts the row as `PENDING`** with the size and SHA-256
   the app says it will upload. Pending rows are never rendered.
2. **`confirm_upload` publishes only after checking the stored object**:
   it must exist (`UploadNotFound` otherwise, so the app retries) and match the
   promised size and hash (`UploadMismatch` otherwise). The size check catches
   truncated uploads; the hash also catches a corrupted or different file of
   the same size. Confirming twice is harmless, because apps retry.
3. **`sweep` cleans up both sides.** Pending rows older than 24 hours are
   deleted together with any partial file, and files that no row points at
   are deleted once they are older than a 24-hour grace period (younger ones
   may belong to an upload that is still running).

With the same 1,000 uploads, **0 broken images** are shown, 892 images are
published, and the sweeper removes the 108 abandoned rows a day later.

## Trade-offs
- An extra API call per image, and the app must compute a SHA-256 before
  uploading. Object stores can enforce this themselves: send the checksum as
  a header on the presigned upload (S3 `x-amz-checksum-sha256`, GCS
  `x-goog-hash` with MD5 or CRC32C) so a mismatched upload is rejected, and confirm then only
  needs to check existence.
- Instead of the app calling confirm, the storage bucket's "object created"
  event can trigger it. That removes the dependency on the app being alive
  after the upload, but events can arrive late or twice, so the confirm logic
  must stay idempotent, which it is.
- Reading the whole object to hash it is expensive for large files; compare
  the store's own checksum metadata instead of downloading the bytes.
- The sweeper's orphan scan lists the bucket. For large buckets use a
  dedicated `uploads/` prefix and a storage lifecycle rule that expires
  unconfirmed objects, rather than listing millions of keys.
- A 24-hour TTL means abandoned rows linger for a day. They are invisible, so
  the only cost is storage; a shorter TTL risks deleting slow uploads that
  are still in progress.

## Run
```bash
python -m unittest -v test_solution.py
```
