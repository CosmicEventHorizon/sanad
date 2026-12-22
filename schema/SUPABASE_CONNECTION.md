# Supabase connection

Project: `https://bslcagbbapbcfvnzsvcd.supabase.co`.

The application's `SupabaseClient` and `SupabaseRecordSyncService` use the publishable key. The optional OTA file `models/supabase.json` contains `url` and `publishable_key`; it is ordinary versioned release configuration. The secret key is not stored in app source or public Drive. JWKS is not required for this API-key-only client because there is no user sign-in/JWT verification flow yet.

Local Room saves remain available without networking. The feature observes local records, uploads Patient → Record → concrete subtype → child rows, and retries pending records every minute while open and at next launch. Typed field values map to native JSON Booleans/numbers, ISO dates and UTC timestamps. Repeat uploads use the schema's unique keys, and removed child slots are reconciled. Per-record fingerprints prevent unchanged successful records from being sent repeatedly. The client is upload-only; server-to-device fetching, conflict resolution, multi-request server transactions and closed-app scheduling remain TODOs.

Live validation used the same Kotlin client as the app, with the publishable key:

| Check | Result |
| --- | --- |
| Remote schema matches 13 table / 342 column names | Passed |
| Read, insert, read back and delete synthetic Patient | Passed |
| All eight form types, shared Patient/Record and three child tables | Passed |
| Repeat upserts without duplicate form/child rows | Passed |
| Delete a removed PregnancyVisit slot | Passed |
| Boolean false, decimal, enum and timestamp serialization | Passed |
| Cleanup of only the unique synthetic test IDs | Passed |
| Private `sanad-scans` bucket exists | Passed |
| Publishable-key scan upload, byte-exact download, overwrite and delete | Passed after bucket policy update |
| Kotlin sync uploads photo and links Record.record_images; repeat sync | Passed |

The live test is opt-in: `SANAD_SUPABASE_LIVE=1` with Gradle `:app:testDebugUnitTest --tests com.sanad.app.infrastructure.sync.SupabaseSyncTest`. Normal unit runs skip its network test.

Database rows sync before image uploads. `record_images` is not populated with non-existent object keys. If Storage rejects an upload, the original stays local and that record remains pending for retry. Other records continue syncing. The user applied the bucket-scoped “Allow all scan operations” policy for anon/authenticated. Upload, private download with byte-for-byte comparison, overwrite, deletion and absence after deletion were verified using the app publishable key. The private bucket flag remains false. `supabase_scan_access.sql` is an optional narrower example, not an automatic application migration.

These connection changes ship in version 1.5.0 (Drive sequence 4). Existing API-1 hosts receive the code/configuration through OTA; the stable GitHub ARM64 APK is model-free.
