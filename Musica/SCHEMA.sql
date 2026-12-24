-- ============================================================================
-- SCHEMA.sql — YouTube Music client, local SQLite + PocketBase design
-- Status: planning artifact. Implementers treat the DDL as authoritative for
-- the local database and the field tables (§2) as authoritative for the
-- PocketBase collections. §3 defines the sync protocol.
--
-- Conventions
--   * All timestamps are epoch milliseconds (UTC), INTEGER.
--   * All row ids are client-generated TEXT, lowercase 32-char hex UUIDv7
--     (UUIDv7 with hyphens stripped: ^[0-9a-f]{32}$). Time-ordered, sorts by
--     creation time, and satisfies PocketBase's lowercase [a-z0-9] charset
--     so the same value can be mirrored into a PocketBase text field.
--     PocketBase record `id` itself is left as the server auto id — every
--     synced collection carries this value in a `client_id` field instead
--     (the PB primary id length/pattern is not guaranteed configurable
--     across versions; client_id sidesteps that entirely).
--   * Every syncable table carries: id (or business key), updated_at_ms,
--     device_id, and (where deletion is possible) a deleted tombstone flag.
--   * JSON columns hold UTF-8 JSON text; SQLite JSON1 functions may be used
--     in queries, never relied on for schema correctness.
--   * Local DB migrations: PRAGMA user_version. Backup file before upgrade.
-- ============================================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ----------------------------------------------------------------------------
-- 1. LOCAL SQLITE SCHEMA
-- ----------------------------------------------------------------------------

-- Key/value meta: device id, install id, schema notes, feature flags cache.
CREATE TABLE IF NOT EXISTS meta (
  key    TEXT PRIMARY KEY,
  value  TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- Track metadata cache. Populated from InnerTube responses; used for offline
-- display and analytics joins. loudness_db is the
-- playerConfig.audioConfig.loudnessDb captured at stream resolution time.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tracks (
  video_id            TEXT PRIMARY KEY,
  title               TEXT NOT NULL,
  artists_json        TEXT NOT NULL,           -- [{"id":..,"name":..}]
  album_json          TEXT,                    -- {"id":..,"name":..,"year":..}
  duration_ms         INTEGER NOT NULL,
  thumbnails_json     TEXT,                    -- [{"url":..,"w":..,"h":..}]
  explicit            INTEGER NOT NULL DEFAULT 0,
  video_type          TEXT,                    -- as reported by API, e.g. ATV
  loudness_db         REAL,                    -- NULL = unknown, distinct from 0
  loudness_per_format INTEGER NOT NULL DEFAULT 0,
  first_seen_ms       INTEGER NOT NULL,
  updated_at_ms       INTEGER NOT NULL,
  deleted             INTEGER NOT NULL DEFAULT 0,
  device_id           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tracks_updated ON tracks(updated_at_ms);

-- ---------------------------------------------------------------------------
-- Analytics: one play_events row per playback episode (press play on a track
-- until it ends, is skipped away from, or is interrupted). Single-writer by
-- construction: only the device that started the event ever updates its row.
-- title_snapshot/artist_snapshot are denormalized at episode start so
-- cross-device summaries never depend on the tracks table (which is NOT
-- synced — it is a device-local metadata cache).
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS play_events (
  id              TEXT PRIMARY KEY,
  video_id        TEXT NOT NULL,                -- soft ref to tracks(video_id); tracks is device-local/unsynced
  title_snapshot  TEXT NOT NULL,                -- denormalized at insert time
  artist_snapshot TEXT,                         -- human-readable artist label
  started_at_ms   INTEGER NOT NULL,
  ended_at_ms     INTEGER,                      -- NULL while the event is open
  active_ms       INTEGER NOT NULL DEFAULT 0,   -- millisecond-accurate
  track_duration_ms INTEGER NOT NULL DEFAULT 0, -- snapshot track duration for offline/cross-device UI
  source          TEXT NOT NULL CHECK (source IN
                    ('home','radio','link','search','resume','download','unknown')),
  offline         INTEGER NOT NULL DEFAULT 0,
  outcome         TEXT CHECK (outcome IN
                    ('open','completed','skipped','error','replaced','interrupted')),
  device_id       TEXT NOT NULL,
  app_version     TEXT NOT NULL,
  created_at_ms   INTEGER NOT NULL,             -- == started_at_ms
  updated_at_ms   INTEGER NOT NULL,             -- bumped on open→closed transition; sync cursor
  synced_at_ms    INTEGER                       -- NULL while dirty/unsynced; set after server ack
);
CREATE INDEX IF NOT EXISTS idx_play_events_started ON play_events(started_at_ms);
CREATE INDEX IF NOT EXISTS idx_play_events_updated ON play_events(updated_at_ms);
CREATE INDEX IF NOT EXISTS idx_play_events_synced  ON play_events(synced_at_ms);
CREATE INDEX IF NOT EXISTS idx_play_events_device  ON play_events(device_id, started_at_ms);
CREATE INDEX IF NOT EXISTS idx_play_events_video   ON play_events(video_id, started_at_ms);

-- Contiguous listening stretches inside an event; one row per active segment.
-- Segment rows are written once on close and never updated afterwards.
CREATE TABLE IF NOT EXISTS play_segments (
  id                TEXT PRIMARY KEY,
  event_id          TEXT NOT NULL REFERENCES play_events(id),
  wall_start_ms     INTEGER NOT NULL,
  wall_end_ms       INTEGER NOT NULL,
  position_start_ms INTEGER NOT NULL,          -- media position at segment start
  position_end_ms   INTEGER NOT NULL,          -- media position at segment end
  active_ms         INTEGER NOT NULL,          -- sum of advancing deltas
  end_reason        TEXT NOT NULL CHECK (end_reason IN
                      ('pause','seek','track_end','track_switch',
                       'app_background_stop','error','shutdown'))
);
CREATE INDEX IF NOT EXISTS idx_segments_event ON play_segments(event_id);
CREATE INDEX IF NOT EXISTS idx_segments_wall  ON play_segments(wall_start_ms);

-- ---------------------------------------------------------------------------
-- Downloads. file_path is device-local and NEVER synced. PK is composite:
-- the same track can be downloaded on both devices independently.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS downloads (
  video_id         TEXT NOT NULL,              -- soft ref to tracks(video_id); tracks is device-local/unsynced
  device_id        TEXT NOT NULL,
  state            TEXT NOT NULL CHECK (state IN
                     ('queued','downloading','paused','completed','ready','failed','canceled','deleted')),
  file_path        TEXT,                       -- device-local absolute path
  itag             INTEGER,                    -- chosen adaptive audio format
  mime             TEXT,
  codec            TEXT,
  bitrate          INTEGER,
  sample_rate      INTEGER,
  channels         INTEGER,
  size_bytes       INTEGER,
  downloaded_bytes INTEGER NOT NULL DEFAULT 0, -- resumable .part progress
  sha256           TEXT,                       -- verified before state=completed
  loudness_db      REAL,                       -- cached player loudnessDb for offline DSP trim
  title_snapshot   TEXT,
  artist_snapshot  TEXT,
  duration_ms      INTEGER NOT NULL DEFAULT 0,
  requested_at_ms  INTEGER,
  completed_at_ms  INTEGER,
  last_error       TEXT,
  updated_at_ms    INTEGER NOT NULL,
  deleted          INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (video_id, device_id)
);
CREATE INDEX IF NOT EXISTS idx_downloads_state ON downloads(device_id, state);

-- Bounded auto-cache (LRU). Local only, never synced.
CREATE TABLE IF NOT EXISTS cache_entries (
  video_id       TEXT PRIMARY KEY,
  file_path      TEXT NOT NULL,
  itag           INTEGER NOT NULL,
  size_bytes     INTEGER NOT NULL,
  last_access_ms INTEGER NOT NULL,
  pinned         INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_cache_lru ON cache_entries(pinned, last_access_ms);

-- Lyrics cache (tier 3 of the lyrics waterfall). Local only: derivable data,
-- no sync value, avoids re-hitting LRCLIB/YouTube for the same track.
CREATE TABLE IF NOT EXISTS lyrics_cache (
  video_id      TEXT PRIMARY KEY,
  provider      TEXT NOT NULL,                 -- 'lrclib' | 'innertube' | 'yt'
  synced        INTEGER NOT NULL,              -- 1 = timed LRC available
  instrumental  INTEGER NOT NULL DEFAULT 0,    -- 1 = instrumental track
  lrc           TEXT,                          -- raw LRC when synced=1
  plain         TEXT,                          -- plain text fallback
  fetched_at_ms INTEGER NOT NULL
);

-- Pure-Dart cover-art color palette cache. Local only, never synced.
CREATE TABLE IF NOT EXISTS palette_cache (
  cache_key            TEXT PRIMARY KEY,       -- video_id or thumbnail_url
  thumbnail_url        TEXT,
  dominant_argb        INTEGER NOT NULL,
  vibrant_argb         INTEGER NOT NULL,
  muted_argb           INTEGER NOT NULL,
  dark_surface_argb    INTEGER NOT NULL,
  light_accent_argb    INTEGER NOT NULL,
  on_dark_surface_argb INTEGER NOT NULL,
  contrast_ratio       REAL NOT NULL,
  extracted_at_ms      INTEGER NOT NULL
);

-- Synced user settings (EQ preset + custom bands, loudness on/off, cache size,
-- background policy, PB base URL is NOT stored here — see §1 note below).
CREATE TABLE IF NOT EXISTS settings (
  key           TEXT PRIMARY KEY,
  value_json    TEXT NOT NULL,
  updated_at_ms INTEGER NOT NULL,
  deleted       INTEGER NOT NULL DEFAULT 0,
  device_id     TEXT NOT NULL
);

-- Per-collection sync cursors. Local only.
CREATE TABLE IF NOT EXISTS sync_state (
  collection         TEXT PRIMARY KEY,         -- PocketBase collection name
  last_pushed_seq    TEXT,                     -- opaque server cursor (see §3)
  last_pulled_seq    TEXT,
  last_ok_at_ms      INTEGER,
  last_error         TEXT
);

-- NOTE: credentials — the PocketBase auth token lives in
-- flutter_secure_storage, never in this database. The WEB_REMIX cookie jar
-- (SAPISID/APISID/__Secure-3P* and friends) also lives in secure storage,
-- not here. The PocketBase base URL and account email are non-secret and
-- live in meta or settings as appropriate.

-- ----------------------------------------------------------------------------
-- 2. POCKETBASE COLLECTIONS (self-hosted, single user)
-- ----------------------------------------------------------------------------

-- Server: PocketBase >= 0.23 (JS migrations), Dart SDK pocketbase 0.26.x in
-- the client (verified against pub.dev at planning time; re-verify at
-- implementation time).
--
-- Auth model: the built-in `users` collection, exactly ONE user record (the
-- owner). Both devices sign in with the same account. Every API rule below is
-- `@request.auth.id != ""`; with a single-user server this is sufficient.
-- (If more accounts are ever added, add an `owner` relation and switch the
-- rules to `owner = @request.auth.id`.)

-- Collection: play_events
-- Fields:
--   client_id     text  unique index  (local UUIDv7 hex32; see §1 conventions)
--   video_id      text        index
--   title_snapshot text
--   artist_snapshot text
--   started_at_ms number      index
--   ended_at_ms   number      (nullable, > 0)
--   active_ms     number
--   source        text        (values as SQLite CHECK)
--   offline       bool
--   outcome       text
--   device_id     text        index
--   app_version   text
--   created_at_ms number      index
--   updated_at_ms number      index
-- Rules: list/view/create/update = @request.auth.id != ""
--        delete = false (append-only from clients; see §3)
-- Indexes: (device_id, started_at_ms), (updated_at_ms). PB `id` stays the
--   server auto id; all matching is by client_id.

-- Collection: play_segments
-- Fields:
--   client_id         text  unique index  (local UUIDv7 hex32)
--   event_id          text    index  (local play_events id; soft reference)
--   wall_start_ms     number  index
--   wall_end_ms       number
--   position_start_ms number
--   position_end_ms   number
--   active_ms         number
--   end_reason        text
-- Rules: same as play_events. Append-only.

-- Collection: downloads_meta
-- Fields:
--   client_id     text  unique index  (derived stable id: hex of sha1 of
--                  (video_id + ':' + device_id), so the compound key is
--                  unique on the server too)
--   video_id      text
--   device_id     text
--   state         text
--   itag          number
--   mime          text
--   codec         text
--   bitrate       number
--   sample_rate   number
--   channels      number
--   size_bytes    number
--   completed_at_ms number
--   updated_at_ms number  index
--   deleted       bool
-- Rules: standard authenticated. Unique index: (video_id, device_id).
-- NOTE: file_path and sha256 are device-local and NOT part of this collection.

-- Collection: user_settings (LWW settings bundle per user; see docs/pocketbase_collections.json)
-- Fields:
--   user          relation (users) unique index
--   device_id     text
--   updated_at_ms number  index
--   settings_json json    (equalizer, loudnessNormalizationEnabled, cacheBudgetBytes, watchtimeReportingEnabled)
-- Rules: list/view/create/update/delete = user = @request.auth.id.

-- Not synced (deliberately): tracks metadata cache is derivable from the API
-- and is device-local — play_events carries title_snapshot/artist_snapshot
-- precisely so cross-device summaries do not need it; cache_entries and
-- lyrics_cache are device-local and derivable; sync_state is local.

-- ----------------------------------------------------------------------------
-- 3. SYNC PROTOCOL — append-only + LWW, no merge UI, no vector clocks
-- ----------------------------------------------------------------------------

-- Classification of syncable tables:
--   (A) Append-only, single-writer: play_events, play_segments.
--   (B) Mutable, multi-writer: settings, downloads_meta.
--
-- Identity: every synced collection has a server `client_id` text field with
-- a unique index (local play_events/play_segments id, or the derived stable
-- id for downloads_meta). PB's own record `id` is PB's auto id and is never
-- produced or interpreted by the client. All upserts match on client_id.
--
-- (A) Conflict-freedom argument: an event/segment row is created and updated
-- only by the device that produced it (`device_id` = author). The "update"
-- is closing an open row (ended_at_ms/active_ms/outcome, which also bumps
-- updated_at_ms), and a segment row is never updated at all. Another device
-- never writes the same client_id, so concurrent writes to one row cannot
-- occur — the only possible arrival order is create-then-update, and both
-- are idempotent upserts by client_id.
--
-- (B) Last-write-wins with deterministic tiebreak:
--   winner = max( (updated_at_ms, device_id) ) lexicographically.
--   Deletes are tombstones (deleted=true) and participate in LWW like any
--   other write; a tombstone with a newer timestamp beats a live row.
--   Settings are small JSON values where the newest intent wins; a whole-row
--   text wipe is acceptable for this product (single user, two devices).
--
-- CLIENT ALGORITHM (SyncService, runs opportunistically):
--   push(collection):
--     rows = local rows WHERE updated_at_ms > cursor_push_updated
--            (play_events: closing a row bumps updated_at_ms, so the same
--             cursor covers both insert and close; play_segments rows are
--             written once, so their updated_at_ms == wall_start_ms at
--             insert and never moves)
--     send in batches (pb.createBatch(), <= 500 rows per batch), upsert on
--     client_id
--     cursor_push_updated = max(updated_at_ms sent)   (persisted only after
--     the batch succeeded)
--   pull(collection):
--     rows = pb.getList(filter: updated >= cursor_pull, sort: 'updated,id')
--     apply upserts by client_id with LWW rule (B); for (A) always upsert.
--     cursor_pull = last (updated, id) seen; persisted with sync_state.
--
-- Cursor notes:
--   * PocketBase auto-fields created/updated are server-side and authoritative
--     for pull ordering. Pull filter uses `updated >= cursor` (inclusive) with
--     client-side dedupe by client_id to avoid missing same-millisecond writes.
--   * Push cursor uses client updated_at_ms; clocks on two devices may skew,
--     so the push cursor subtracts a 5-minute overlap window (re-sending rows
--     is harmless because upserts are idempotent).
--   * On first sync after install: pull everything (cursor = 0), then push
--     local rows.
--
-- Failure handling: any network/auth error aborts the run, leaves cursors
-- untouched, records sync_state.last_error, and the service retries on next
-- lifecycle event (app foreground, PB reachability probe). Playback and
-- analytics never depend on sync.
--
-- Sizing: analytics volume for one person is on the order of 10^5 rows/year.
-- No sharding, no compaction, no server aggregates. Summary queries run
-- locally in SQLite over the full log.
--
-- EXAMPLE SUMMARY QUERIES (run on local SQLite; UI passes ranges in ms):
--
-- Monthly totals and counts:
--   SELECT strftime('%Y-%m', started_at_ms/1000, 'unixepoch') AS month,
--          SUM(active_ms) AS active_ms, COUNT(*) AS plays,
--          SUM(outcome='skipped') AS skips
--   FROM play_events
--   WHERE started_at_ms BETWEEN ? AND ?
--   GROUP BY month ORDER BY month;
--
-- Discovery source breakdown for a range:
--   SELECT source, COUNT(*) AS plays, SUM(active_ms) AS active_ms
--   FROM play_events
--   WHERE started_at_ms BETWEEN ? AND ?
--   GROUP BY source ORDER BY active_ms DESC;
--
-- Top tracks for a range. NOTE: no join to tracks — tracks is a device-local,
-- unsynced cache, and joining it would silently drop rows produced by the
-- other device. Snapshots denormalized on play_events keep this correct on
-- any device.
--   SELECT video_id, title_snapshot AS title,
--          SUM(active_ms) AS active_ms, COUNT(*) AS plays
--   FROM play_events
--   WHERE started_at_ms BETWEEN ? AND ?
--   GROUP BY video_id ORDER BY active_ms DESC LIMIT 100;