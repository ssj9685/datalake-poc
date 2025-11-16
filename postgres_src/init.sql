CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TABLE IF NOT EXISTS users (
  id SERIAL PRIMARY KEY,
  email TEXT NOT NULL,
  created_at TIMESTAMP DEFAULT now()
);

CREATE TABLE IF NOT EXISTS user_events (
  event_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_id INTEGER REFERENCES users(id),
  action TEXT NOT NULL,
  payload JSONB,
  event_ts TIMESTAMP DEFAULT now()
);

INSERT INTO users (email) VALUES
  ('a@example.com'),
  ('b@example.com'),
  ('c@example.com')
ON CONFLICT DO NOTHING;

INSERT INTO user_events (user_id, action, payload)
VALUES
  (1, 'LOGIN', '{"channel":"web"}'),
  (2, 'CLICK', '{"page":"/home"}')
ON CONFLICT DO NOTHING;
