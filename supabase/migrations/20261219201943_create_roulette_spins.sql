/*
# Create public roulette spin history

1. New Tables
- `roulette_spins`
- `id` (uuid, primary key) — unique spin event identifier.
- `session_id` (text) — anonymous browser session identifier used to restore one player's demo history.
- `bet_key` (text) — selected roulette bet type.
- `amount` (integer) — demo credits wagered.
- `number` (integer) — European roulette result from 0 to 36.
- `won` (boolean) — whether the bet matched the result.
- `delta` (integer) — balance change for the spin.
- `created_at` (timestamptz) — event creation time.

2. Security
- Enable row level security on `roulette_spins`.
- Allow anonymous and authenticated clients to read their requested demo history and create demo spin events.
- Do not expose update or delete access so spin events remain append-only.

3. Important notes
- This is a free-play demo with no real-money value and no sign-in flow.
- The browser-generated session identifier keeps the visible history consistent across reloads without requiring accounts.
*/

CREATE TABLE IF NOT EXISTS public.roulette_spins (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id text NOT NULL,
  bet_key text NOT NULL,
  amount integer NOT NULL CHECK (amount > 0),
  number integer NOT NULL CHECK (number >= 0 AND number <= 36),
  won boolean NOT NULL,
  delta integer NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS roulette_spins_session_created_idx
  ON public.roulette_spins (session_id, created_at DESC);

ALTER TABLE public.roulette_spins ENABLE ROW LEVEL SECURITY;

GRANT SELECT, INSERT ON public.roulette_spins TO anon, authenticated;

DROP POLICY IF EXISTS "Public demo history can be read" ON public.roulette_spins;
CREATE POLICY "Public demo history can be read"
  ON public.roulette_spins
  FOR SELECT
  TO anon, authenticated
  USING (true);

DROP POLICY IF EXISTS "Public demo spins can be created" ON public.roulette_spins;
CREATE POLICY "Public demo spins can be created"
  ON public.roulette_spins
  FOR INSERT
  TO anon, authenticated
  WITH CHECK (true);

DROP POLICY IF EXISTS "Demo history cannot be changed" ON public.roulette_spins;
CREATE POLICY "Demo history cannot be changed"
  ON public.roulette_spins
  FOR UPDATE
  TO anon, authenticated
  USING (false)
  WITH CHECK (false);

DROP POLICY IF EXISTS "Demo history cannot be removed" ON public.roulette_spins;
CREATE POLICY "Demo history cannot be removed"
  ON public.roulette_spins
  FOR DELETE
  TO anon, authenticated
  USING (false);
