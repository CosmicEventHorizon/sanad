-- Optional access for the current sign-in-free demo client.
-- The publishable key maps to anon. This grants that role access to this bucket.
-- Execute in the Supabase SQL editor if this temporary access model is intended.
-- TODO(auth): replace with authenticated, owner-scoped policies before multi-user use.
BEGIN;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='storage' AND tablename='objects' AND policyname='sanad_demo_scans_insert') THEN
    CREATE POLICY sanad_demo_scans_insert ON storage.objects FOR INSERT TO anon WITH CHECK (bucket_id='sanad-scans');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='storage' AND tablename='objects' AND policyname='sanad_demo_scans_select') THEN
    CREATE POLICY sanad_demo_scans_select ON storage.objects FOR SELECT TO anon USING (bucket_id='sanad-scans');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='storage' AND tablename='objects' AND policyname='sanad_demo_scans_update') THEN
    CREATE POLICY sanad_demo_scans_update ON storage.objects FOR UPDATE TO anon USING (bucket_id='sanad-scans') WITH CHECK (bucket_id='sanad-scans');
  END IF;
END $$;
COMMIT;
