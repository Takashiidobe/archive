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
    body TEXT NOT NULL
);

CREATE INDEX idx_messages_slug ON messages(slug);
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
