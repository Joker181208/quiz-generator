CREATE TABLE app.quiz_state ( owner_id text PRIMARY KEY, state jsonb NOT NULL, version integer NOT NULL DEFAULT 1, updated_at timestamptz NOT NULL DEFAULT now() );
