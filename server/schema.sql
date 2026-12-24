PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=15000;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, ding TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('admin','editor','member')), active INTEGER NOT NULL DEFAULT 1,
 created INTEGER NOT NULL, seen INTEGER NOT NULL, verified INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS grants (
 uid TEXT REFERENCES users(id), tool TEXT, allow INTEGER NOT NULL, PRIMARY KEY(uid,tool)
);
CREATE TABLE IF NOT EXISTS auth_states (
 hash TEXT PRIMARY KEY, kind TEXT, host TEXT, target TEXT, link TEXT, expires INTEGER
);
CREATE INDEX IF NOT EXISTS states_exp ON auth_states(expires);
CREATE TABLE IF NOT EXISTS logins (
 hash TEXT PRIMARY KEY, uid TEXT REFERENCES users(id), host TEXT, family TEXT,
 csrf TEXT NOT NULL, expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS login_family ON logins(family);
CREATE TABLE IF NOT EXISTS tokens (
 id TEXT PRIMARY KEY, uid TEXT REFERENCES users(id), label TEXT NOT NULL,
 digest TEXT UNIQUE NOT NULL, prefix TEXT, scopes TEXT, created INTEGER,
 last_used INTEGER, expires INTEGER, revoked INTEGER
);
CREATE TABLE IF NOT EXISTS audit (
 seq INTEGER PRIMARY KEY, uid TEXT, actor TEXT NOT NULL, channel TEXT NOT NULL,
 token TEXT, action TEXT, result TEXT, target TEXT, time INTEGER, duration INTEGER
);
CREATE INDEX IF NOT EXISTS event_by_user ON audit(uid,seq DESC);
CREATE TABLE IF NOT EXISTS dedup (
 uid TEXT, action TEXT, req TEXT, digest TEXT, result TEXT, expires INTEGER, PRIMARY KEY(uid,action,req)
);
CREATE TABLE IF NOT EXISTS projects (
 id TEXT PRIMARY KEY, title TEXT, description TEXT, status TEXT, start TEXT, end TEXT,
 progress INTEGER, owner TEXT, updated INTEGER, revision INTEGER, created_by TEXT, as_of TEXT
);
CREATE TABLE IF NOT EXISTS project_items (
 id TEXT PRIMARY KEY, project TEXT REFERENCES projects(id), kind TEXT, title TEXT,
 person TEXT, start TEXT, end TEXT, hours REAL, url TEXT, note TEXT, source TEXT, status TEXT,
 updated INTEGER, revision INTEGER
);
CREATE INDEX IF NOT EXISTS project_by_time ON project_items(project,start);
CREATE TABLE IF NOT EXISTS project_changes (
 project TEXT REFERENCES projects(id), revision INTEGER, action TEXT NOT NULL, item TEXT, actor TEXT,
 channel TEXT NOT NULL, happened INTEGER, changes TEXT NOT NULL, PRIMARY KEY(project,revision)
);
CREATE TABLE IF NOT EXISTS sessions (
 id TEXT PRIMARY KEY, owner TEXT REFERENCES users(id), title TEXT NOT NULL, device TEXT,
 agent TEXT, alias TEXT, kind TEXT, parent TEXT, latest INTEGER, published INTEGER,
 pin_order INTEGER DEFAULT 0, created INTEGER, updated INTEGER, withdrawn INTEGER DEFAULT 0,
 UNIQUE(owner,device,agent,alias)
);
CREATE TABLE IF NOT EXISTS revisions (
 session TEXT REFERENCES sessions(id), version INTEGER, title TEXT, preview TEXT, sha TEXT,
 size INTEGER, created INTEGER, PRIMARY KEY(session,version)
);
CREATE TABLE IF NOT EXISTS cards (
 uid TEXT REFERENCES users(id), session TEXT REFERENCES sessions(id), x FLOAT, y FLOAT, hidden INTEGER DEFAULT 0,
 PRIMARY KEY(uid,session)
);
CREATE TABLE IF NOT EXISTS links (
 id TEXT PRIMARY KEY, src TEXT REFERENCES sessions(id), dst TEXT REFERENCES sessions(id), version INTEGER,
 actor TEXT, created INTEGER, revoked INTEGER, reason TEXT, ack INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS active_edge ON links(src,dst) WHERE revoked IS NULL;
CREATE INDEX IF NOT EXISTS inbound ON links(dst,revoked);
CREATE TABLE IF NOT EXISTS notices (
 seq INTEGER PRIMARY KEY, dst TEXT, edge TEXT, kind TEXT, time INTEGER
);
CREATE INDEX IF NOT EXISTS notices_dst ON notices(dst,seq);
CREATE TABLE IF NOT EXISTS skills (
 id TEXT PRIMARY KEY, owner TEXT, meta TEXT, status TEXT, created INTEGER, updated INTEGER
);
CREATE TABLE IF NOT EXISTS hidden_skills (id TEXT PRIMARY KEY, hidden INTEGER);
CREATE TABLE IF NOT EXISTS connectors (
 id TEXT PRIMARY KEY, owner TEXT, title TEXT, description TEXT, endpoint TEXT, instructions TEXT,
 status TEXT, created INTEGER, updated INTEGER
);
CREATE TABLE IF NOT EXISTS specs (
 id TEXT PRIMARY KEY, name TEXT, objective TEXT, rules TEXT, required TEXT, allowed TEXT,
 owner TEXT, revision INTEGER, updated INTEGER, active INTEGER
);
CREATE TABLE IF NOT EXISTS workflows (
 id TEXT PRIMARY KEY, name TEXT, owner TEXT, spec TEXT REFERENCES specs(id), spec_rev INTEGER,
 steps TEXT, trigger_type TEXT, trigger_arg TEXT, enabled INTEGER DEFAULT 0, last_event INTEGER DEFAULT 0,
 last_fired INTEGER, revision INTEGER, updated INTEGER
);
CREATE TABLE IF NOT EXISTS runs (
 id TEXT PRIMARY KEY, workflow TEXT REFERENCES workflows(id), owner TEXT, reason TEXT, status TEXT, cursor INTEGER,
 spec_rev INTEGER, flow_rev INTEGER, timeline TEXT, started INTEGER, updated INTEGER, inputs TEXT, event_key TEXT,
 UNIQUE(workflow,event_key)
);
CREATE TABLE IF NOT EXISTS markers (name TEXT PRIMARY KEY, val TEXT);
CREATE TABLE IF NOT EXISTS run_plans (
 id TEXT PRIMARY KEY REFERENCES runs(id), workflow_name TEXT NOT NULL, spec_name TEXT NOT NULL,
 objective TEXT NOT NULL, rules TEXT NOT NULL, steps TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pins (uid TEXT, kind TEXT, item TEXT, time INTEGER, PRIMARY KEY(uid,kind,item));
CREATE TABLE IF NOT EXISTS minutes (
 id TEXT PRIMARY KEY REFERENCES sessions(id), source_key TEXT UNIQUE, source_url TEXT, occurred TEXT,
 owner TEXT REFERENCES users(id), title TEXT, version INTEGER, summary_size INTEGER, transcript_size INTEGER,
 active INTEGER, updated INTEGER, created INTEGER
);
CREATE TABLE IF NOT EXISTS index_queue (
 id TEXT PRIMARY KEY, version INTEGER, active INTEGER, updated INTEGER, attempts INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS memories (
 id TEXT PRIMARY KEY, owner TEXT, title TEXT, session TEXT, version INTEGER, sha TEXT, updated INTEGER
);
CREATE TABLE IF NOT EXISTS bindings (
 object TEXT PRIMARY KEY, token TEXT, scopes TEXT, created INTEGER
);

CREATE TABLE IF NOT EXISTS homework_tickets (
 hash TEXT PRIMARY KEY, uid TEXT REFERENCES users(id), room TEXT NOT NULL, task TEXT NOT NULL,
 student TEXT NOT NULL, expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS homework_expiry ON homework_tickets(expires);

-- Editions reference the catalog or a team minutes version, never the live
-- document body. A new draft leaves the team pointer and its links unchanged.
CREATE TABLE IF NOT EXISTS case_files (
 id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id), source_id TEXT NOT NULL,
 source_tag TEXT NOT NULL, part INTEGER NOT NULL, latest INTEGER NOT NULL, team INTEGER,
 created INTEGER NOT NULL, updated INTEGER NOT NULL, archived INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS case_one_draft ON case_files(owner,source_id,source_tag,part) WHERE archived=0;
CREATE INDEX IF NOT EXISTS case_published ON case_files(team,archived);
CREATE TABLE IF NOT EXISTS case_editions (
 item TEXT NOT NULL REFERENCES case_files(id), version INTEGER NOT NULL, body TEXT NOT NULL,
 checksum TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(item,version)
);
-- A public page has its own field whitelist and is never rendered from the source.
CREATE TABLE IF NOT EXISTS case_exhibits (
 id TEXT PRIMARY KEY, item TEXT NOT NULL, item_tag TEXT NOT NULL, publisher TEXT NOT NULL REFERENCES users(id),
 manuscript TEXT NOT NULL, sha TEXT NOT NULL, reason TEXT NOT NULL, lock TEXT NOT NULL,
 created INTEGER NOT NULL, expires INTEGER NOT NULL, revoked INTEGER, revoked_by TEXT REFERENCES users(id),
 views INTEGER NOT NULL DEFAULT 0, seen INTEGER
);
CREATE INDEX IF NOT EXISTS case_exhibits_item ON case_exhibits(item,publisher,expires);

-- OAuth grants reference a stable device row. No client secret, code or token is stored in full.
CREATE TABLE IF NOT EXISTS oauth_clients (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, redirects TEXT NOT NULL, method TEXT NOT NULL,
 secret_hash TEXT, grants TEXT NOT NULL, scopes TEXT NOT NULL, created INTEGER NOT NULL, touched INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS oauth_client_age ON oauth_clients(touched);
CREATE TABLE IF NOT EXISTS oauth_grants (
 id TEXT PRIMARY KEY REFERENCES tokens(id), client TEXT NOT NULL REFERENCES oauth_clients(id),
 resource TEXT NOT NULL, scope TEXT NOT NULL, issued INTEGER NOT NULL, valid_until INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS grant_client ON oauth_grants(client);
CREATE TABLE IF NOT EXISTS oauth_refresh (
 hash TEXT PRIMARY KEY, grant_id TEXT NOT NULL REFERENCES oauth_grants(id),
 created INTEGER NOT NULL, used INTEGER
);
CREATE INDEX IF NOT EXISTS oauth_family ON oauth_refresh(grant_id);
CREATE TABLE IF NOT EXISTS oauth_codes (
 hash TEXT PRIMARY KEY, client TEXT NOT NULL REFERENCES oauth_clients(id), uid TEXT NOT NULL REFERENCES users(id),
 redirect TEXT NOT NULL, resource TEXT NOT NULL, challenge TEXT NOT NULL, scope TEXT NOT NULL,
 tools TEXT NOT NULL, expires INTEGER NOT NULL, redeemed TEXT REFERENCES oauth_grants(id)
);
CREATE INDEX IF NOT EXISTS oauth_code_exp ON oauth_codes(expires);

-- A theme groups live team disclosures. No private canvas coordinates or agent links are shared.
CREATE TABLE IF NOT EXISTS topics (
 id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users(id),
 name TEXT NOT NULL, purpose TEXT NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL,
 revision INTEGER NOT NULL DEFAULT 1, archived INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS live_topic_name ON topics(name COLLATE NOCASE) WHERE archived=0;
CREATE TABLE IF NOT EXISTS topic_cards (
 topic TEXT NOT NULL REFERENCES topics(id), session TEXT NOT NULL REFERENCES sessions(id),
 curator TEXT NOT NULL REFERENCES users(id), x REAL NOT NULL, y REAL NOT NULL, added INTEGER NOT NULL,
 PRIMARY KEY(topic,session)
);
CREATE INDEX IF NOT EXISTS topic_disclosures ON topic_cards(session);
CREATE TABLE IF NOT EXISTS topic_edges (
 topic TEXT NOT NULL, src TEXT NOT NULL, dst TEXT NOT NULL, label TEXT NOT NULL, curator TEXT NOT NULL REFERENCES users(id),
 PRIMARY KEY(topic,src,dst),
 FOREIGN KEY(topic,src) REFERENCES topic_cards(topic,session) ON DELETE CASCADE,
 FOREIGN KEY(topic,dst) REFERENCES topic_cards(topic,session) ON DELETE CASCADE
);
CREATE TRIGGER IF NOT EXISTS topic_disclosure_change AFTER UPDATE OF published,withdrawn ON sessions
WHEN NEW.published IS NOT OLD.published OR NEW.withdrawn!=OLD.withdrawn BEGIN
 UPDATE topics SET revision=revision+1,updated=unixepoch() WHERE id IN (SELECT topic FROM topic_cards WHERE session=NEW.id);
 DELETE FROM topic_cards WHERE session=NEW.id AND (NEW.published IS NULL OR NEW.withdrawn=1);
END;
CREATE TABLE IF NOT EXISTS materials (
 session TEXT PRIMARY KEY REFERENCES sessions(id), filename TEXT NOT NULL, sha TEXT NOT NULL, size INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS spec_sources (
 spec TEXT PRIMARY KEY REFERENCES specs(id), doc TEXT NOT NULL, part INTEGER NOT NULL, offset INTEGER NOT NULL,
 fingerprint TEXT NOT NULL, label TEXT NOT NULL
);

-- Preserve where each revision actually came from. Never infer a client from an API key name.
CREATE TABLE IF NOT EXISTS session_sources (
 session TEXT NOT NULL, version INTEGER NOT NULL, channel TEXT NOT NULL,
 agent TEXT NOT NULL, device TEXT NOT NULL, mode TEXT NOT NULL, start_seq INTEGER NOT NULL,
 PRIMARY KEY(session,version),FOREIGN KEY(session,version) REFERENCES revisions(session,version)
);

-- Content provenance for newly submitted capability packages, services and personal notes.
CREATE TABLE IF NOT EXISTS upload_sources (
 kind TEXT NOT NULL, target TEXT NOT NULL, version INTEGER NOT NULL,
 agent TEXT NOT NULL, device TEXT NOT NULL, channel TEXT NOT NULL,
 owner TEXT NOT NULL REFERENCES users(id), PRIMARY KEY(kind,target,version)
);

-- Only opaque channel names and hashes of client credentials belong here.
-- An in-flight call holds its reservation in nanoyuan until it is settled.
CREATE TABLE IF NOT EXISTS compute_models (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, provider TEXT NOT NULL, channel TEXT NOT NULL,
 enabled INTEGER NOT NULL DEFAULT 0, max_output INTEGER NOT NULL, revision INTEGER NOT NULL,
 custom_price TEXT
);
CREATE TABLE IF NOT EXISTS compute_policies (
 id TEXT PRIMARY KEY, enabled INTEGER NOT NULL, models TEXT NOT NULL, apps TEXT NOT NULL,
 day_requests INTEGER NOT NULL, day_tokens INTEGER NOT NULL, week_tokens INTEGER NOT NULL,
 month_tokens INTEGER NOT NULL, rpm INTEGER NOT NULL, parallel INTEGER NOT NULL,
 revision INTEGER NOT NULL, day_fen INTEGER, week_fen INTEGER, month_fen INTEGER
);
CREATE TABLE IF NOT EXISTS compute_keys (
 id TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES users(id), label TEXT NOT NULL,
 digest TEXT UNIQUE NOT NULL, prefix TEXT NOT NULL, models TEXT NOT NULL,
 created INTEGER NOT NULL, expires INTEGER NOT NULL, last_used INTEGER, revoked INTEGER
);
CREATE INDEX IF NOT EXISTS compute_keys_owner ON compute_keys(uid,created DESC);
CREATE TABLE IF NOT EXISTS compute_guards (
 channel TEXT PRIMARY KEY, config TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS compute_calls (
 id TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES users(id), app TEXT NOT NULL,
 model TEXT NOT NULL REFERENCES compute_models(id), key_id TEXT REFERENCES compute_keys(id),
 room TEXT NOT NULL DEFAULT '', started INTEGER NOT NULL, finished INTEGER, elapsed_ms INTEGER,
 state TEXT NOT NULL, units INTEGER NOT NULL, input_tokens INTEGER, output_tokens INTEGER,
 estimated INTEGER NOT NULL DEFAULT 0, code INTEGER,
 cost_nano INTEGER, reserved_nano INTEGER, price_snapshot TEXT,
 cached_tokens INTEGER, write_tokens INTEGER, long_write_tokens INTEGER,
 gateway_channel TEXT, gateway_nano INTEGER
);
CREATE INDEX IF NOT EXISTS compute_call_time ON compute_calls(started DESC);
CREATE INDEX IF NOT EXISTS compute_call_user ON compute_calls(uid,started DESC);
CREATE INDEX IF NOT EXISTS compute_call_app ON compute_calls(app,started DESC);
CREATE INDEX IF NOT EXISTS compute_call_pending ON compute_calls(started) WHERE finished IS NULL;

-- A skill version may originate in either the uploaded or the imported catalog.
CREATE TABLE IF NOT EXISTS skill_reviews (
    id TEXT PRIMARY KEY,
    digest TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('pending','verified','demo')),
    evidence TEXT NOT NULL,
    reviewer TEXT NOT NULL REFERENCES users(id),
    revision INTEGER NOT NULL CHECK (revision > 0),
    updated INTEGER NOT NULL
);

-- Confirmed contributions are separate from the immutable DingTalk snapshot.
CREATE TABLE IF NOT EXISTS kb_contributions (
    id TEXT PRIMARY KEY,owner TEXT NOT NULL REFERENCES users(id),sha TEXT NOT NULL,
    filename TEXT NOT NULL,size INTEGER NOT NULL,agent TEXT NOT NULL,device TEXT NOT NULL,
    created INTEGER NOT NULL,updated INTEGER NOT NULL,stage TEXT NOT NULL CHECK(stage IN ('pending','team','private','withdrawn')),
    meta TEXT NOT NULL,chars INTEGER NOT NULL,sections INTEGER NOT NULL,excerpt TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS contributions_owner ON kb_contributions(owner,stage,updated);
CREATE INDEX IF NOT EXISTS contributions_hash ON kb_contributions(sha,stage);
CREATE TABLE IF NOT EXISTS kb_sections(
    doc TEXT NOT NULL REFERENCES kb_contributions(id) ON DELETE CASCADE,part INTEGER NOT NULL,
    label TEXT NOT NULL,content TEXT NOT NULL,first_line INTEGER NOT NULL,last_line INTEGER NOT NULL,
    PRIMARY KEY (doc,part)
);
CREATE TABLE IF NOT EXISTS kb_terms(
    term TEXT NOT NULL,doc TEXT NOT NULL REFERENCES kb_contributions(id) ON DELETE CASCADE,
    PRIMARY KEY(term,doc)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS kb_terms_doc ON kb_terms(doc);

-- Imported task references are stable only within one project. Store their hashes.
CREATE TABLE IF NOT EXISTS project_task_keys (
  project TEXT NOT NULL REFERENCES projects(id),
  task_key TEXT NOT NULL,
  item TEXT NOT NULL REFERENCES project_items(id),
  PRIMARY KEY (project, task_key)
);
CREATE INDEX IF NOT EXISTS project_key_item ON project_task_keys(item);

-- A collaboration is private to the named participants of one project revision.
-- A private grant never creates a team-visible session or a general-purpose edge.
CREATE TABLE IF NOT EXISTS co_spaces (
 project TEXT PRIMARY KEY REFERENCES projects(id), lead TEXT NOT NULL REFERENCES users(id),
 enabled INTEGER NOT NULL, generation INTEGER NOT NULL, updated INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS co_tasks (
 id TEXT PRIMARY KEY, project TEXT NOT NULL REFERENCES co_spaces(project), owner TEXT NOT NULL REFERENCES users(id),
 revision INTEGER NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS co_project_tasks ON co_tasks(project,updated DESC,id);
CREATE TABLE IF NOT EXISTS co_plans (
 task TEXT NOT NULL REFERENCES co_tasks(id), version INTEGER NOT NULL, generation INTEGER NOT NULL,
 source TEXT NOT NULL, source_version INTEGER NOT NULL, reviewer TEXT NOT NULL REFERENCES users(id),
 title TEXT NOT NULL, expires INTEGER NOT NULL, plan TEXT NOT NULL, basis TEXT NOT NULL,
 created INTEGER NOT NULL, closed INTEGER, reason TEXT, PRIMARY KEY(task,version),
 FOREIGN KEY(source,source_version) REFERENCES revisions(session,version)
);
CREATE INDEX IF NOT EXISTS co_plans_source ON co_plans(source,task,version);
CREATE INDEX IF NOT EXISTS co_plans_reviewer ON co_plans(reviewer,task,version);
CREATE TABLE IF NOT EXISTS co_slots (
 task TEXT NOT NULL, version INTEGER NOT NULL, slot TEXT NOT NULL, actor TEXT NOT NULL REFERENCES users(id),
 attempt INTEGER NOT NULL DEFAULT 0, detached INTEGER, PRIMARY KEY(task,version,slot),
 FOREIGN KEY(task,version) REFERENCES co_plans(task,version)
);
CREATE INDEX IF NOT EXISTS co_assigned ON co_slots(actor,task,version);
CREATE TABLE IF NOT EXISTS co_runs (
 id TEXT PRIMARY KEY, task TEXT NOT NULL, version INTEGER NOT NULL, slot TEXT NOT NULL,
 attempt INTEGER NOT NULL, actor TEXT NOT NULL REFERENCES users(id),
 target TEXT NOT NULL REFERENCES sessions(id), target_version INTEGER NOT NULL,
 device TEXT NOT NULL, channel TEXT NOT NULL, credential TEXT, handle TEXT NOT NULL, native TEXT,
 packet TEXT NOT NULL, receipt TEXT NOT NULL, reserved INTEGER NOT NULL, used INTEGER,
 status TEXT NOT NULL, seq INTEGER NOT NULL, lease INTEGER NOT NULL, started INTEGER NOT NULL, updated INTEGER NOT NULL,
 FOREIGN KEY(task,version,slot) REFERENCES co_slots(task,version,slot),
 UNIQUE(task,version,slot,attempt), UNIQUE(task,version,target), UNIQUE(actor,handle)
);
CREATE UNIQUE INDEX IF NOT EXISTS co_one_native_per_plan ON co_runs(task,version,native) WHERE native IS NOT NULL;
CREATE TABLE IF NOT EXISTS co_turns (
 run TEXT NOT NULL REFERENCES co_runs(id), turn INTEGER NOT NULL, confirmation TEXT NOT NULL,
 native TEXT, reserved INTEGER NOT NULL, created INTEGER NOT NULL,
 PRIMARY KEY(run,turn), UNIQUE(run,confirmation)
);
CREATE TABLE IF NOT EXISTS co_outputs (
 id TEXT PRIMARY KEY, run TEXT NOT NULL UNIQUE REFERENCES co_runs(id), content TEXT NOT NULL,
 meta TEXT NOT NULL, sha TEXT NOT NULL, created INTEGER NOT NULL, withdrawn INTEGER
);
CREATE TABLE IF NOT EXISTS co_reviews (
 task TEXT NOT NULL, version INTEGER NOT NULL, reviewer TEXT NOT NULL REFERENCES users(id), seal TEXT NOT NULL,
 approved INTEGER NOT NULL, note TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(task,version),
 FOREIGN KEY(task,version) REFERENCES co_plans(task,version)
);
CREATE TABLE IF NOT EXISTS co_decisions (
 task TEXT NOT NULL, version INTEGER NOT NULL, actor TEXT NOT NULL REFERENCES users(id), proof TEXT NOT NULL,
 approved INTEGER NOT NULL, note TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(task,version),
 FOREIGN KEY(task,version) REFERENCES co_plans(task,version)
);
CREATE TABLE IF NOT EXISTS co_actions (
 id TEXT PRIMARY KEY, task TEXT NOT NULL, version INTEGER NOT NULL, state TEXT NOT NULL, preview TEXT NOT NULL,
 created INTEGER NOT NULL, completed INTEGER, result TEXT, UNIQUE(task,version),
 FOREIGN KEY(task,version) REFERENCES co_decisions(task,version)
);
CREATE TABLE IF NOT EXISTS co_events (
 seq INTEGER PRIMARY KEY, task TEXT NOT NULL, version INTEGER NOT NULL, actor TEXT REFERENCES users(id),
 event TEXT NOT NULL, slot TEXT, moment INTEGER NOT NULL, info TEXT NOT NULL,
 FOREIGN KEY(task,version) REFERENCES co_plans(task,version)
);
CREATE INDEX IF NOT EXISTS co_timeline ON co_events(task,version,seq);
CREATE TABLE IF NOT EXISTS co_epochs (
 session TEXT PRIMARY KEY REFERENCES sessions(id), epoch INTEGER NOT NULL
);
CREATE TRIGGER IF NOT EXISTS co_session_visibility AFTER UPDATE OF published,withdrawn ON sessions
 WHEN NEW.published IS NOT OLD.published OR NEW.withdrawn IS NOT OLD.withdrawn
 BEGIN
 INSERT INTO co_epochs(session,epoch) VALUES(NEW.id,1)
 ON CONFLICT(session) DO UPDATE SET epoch=epoch+1;
 END;
CREATE TRIGGER IF NOT EXISTS co_member_disabled AFTER UPDATE OF active ON users
 WHEN OLD.active=1 AND NEW.active=0
 BEGIN
 UPDATE co_slots SET detached=unixepoch() WHERE actor=NEW.id AND detached IS NULL;
 UPDATE co_plans SET closed=unixepoch(),reason='成员已停用' WHERE closed IS NULL AND
 (reviewer=NEW.id OR task IN (SELECT id FROM co_tasks WHERE owner=NEW.id)
  OR source IN (SELECT id FROM sessions WHERE owner=NEW.id));
 END;
CREATE TABLE IF NOT EXISTS co_intake (
 actor TEXT REFERENCES users(id), origin TEXT NOT NULL, message TEXT NOT NULL, fingerprint TEXT NOT NULL,
 session TEXT REFERENCES sessions(id), created INTEGER NOT NULL, PRIMARY KEY(actor,origin,message)
);
CREATE TABLE IF NOT EXISTS co_lessons (
 id TEXT PRIMARY KEY, task TEXT NOT NULL, version INTEGER NOT NULL, author TEXT NOT NULL REFERENCES users(id),
 body TEXT NOT NULL, exception TEXT NOT NULL, expires INTEGER NOT NULL, state TEXT NOT NULL,
 checked_by TEXT REFERENCES users(id), created INTEGER NOT NULL, checked INTEGER,
 FOREIGN KEY(task,version) REFERENCES co_plans(task,version)
);
CREATE INDEX IF NOT EXISTS co_lesson_origins ON co_lessons(task,version);
