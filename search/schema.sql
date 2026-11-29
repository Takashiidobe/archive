DROP TABLE IF EXISTS messages_fts;
DROP TABLE IF EXISTS messages;

CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL,
    msg_num INTEGER NOT NULL,
    title TEXT NOT NULL,
    topic TEXT NOT NULL,
    author TEXT NOT NULL,
    origin TEXT NOT NULL,
    msg_author TEXT NOT NULL,
    msg_date TEXT NOT NULL,
    body TEXT NOT NULL,
    content_hash TEXT NOT NULL DEFAULT ''
);

CREATE UNIQUE INDEX idx_messages_slug_num ON messages(slug, msg_num);
CREATE INDEX idx_messages_topic ON messages(topic);

CREATE VIRTUAL TABLE messages_fts USING fts5(
    title,
    topic,
    author,
    origin,
    msg_author,
    body,
    content='messages',
    content_rowid='id',
    tokenize='porter unicode61'
);

CREATE TRIGGER messages_ai AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, title, topic, author, origin, msg_author, body)
    VALUES (new.id, new.title, new.topic, new.author, new.origin, new.msg_author, new.body);
END;

CREATE TRIGGER messages_ad AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, title, topic, author, origin, msg_author, body)
    VALUES ('delete', old.id, old.title, old.topic, old.author, old.origin, old.msg_author, old.body);
END;

CREATE TRIGGER messages_au AFTER UPDATE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, title, topic, author, origin, msg_author, body)
    VALUES ('delete', old.id, old.title, old.topic, old.author, old.origin, old.msg_author, old.body);
    INSERT INTO messages_fts(rowid, title, topic, author, origin, msg_author, body)
    VALUES (new.id, new.title, new.topic, new.author, new.origin, new.msg_author, new.body);
END;
