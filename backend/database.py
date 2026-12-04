import os
import sqlite3

_DEFAULT_DB_PATH = os.path.join(os.path.dirname(__file__), "emews.db")
DB_PATH = os.environ.get("EMEWS_DB_PATH") or _DEFAULT_DB_PATH

EVIDENCE_TYPES = ("support", "refute", "fact-check", "web-search")


def get_db_connection():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    conn.row_factory = sqlite3.Row
    return conn


def migrate_evidence_types(conn):
    """Allow web-search rows in databases created with the narrower type check.

    SQLite cannot alter a CHECK constraint in place, so the table is rebuilt
    when the stored DDL does not already list web-search.
    """
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'evidence'"
    ).fetchone()
    if row is None:
        return
    ddl = row[0] if not isinstance(row, sqlite3.Row) else row["sql"]
    if not ddl or "web-search" in ddl:
        return

    type_list = ", ".join(f"'{item}'" for item in EVIDENCE_TYPES)
    conn.execute(f"""
    CREATE TABLE evidence_migrated (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        title TEXT,
        snippet TEXT,
        url TEXT,
        source TEXT,
        type TEXT CHECK(type IN ({type_list})),
        similarity_score REAL,
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
    )
    """)
    conn.execute("""
        INSERT INTO evidence_migrated (
            id, post_id, title, snippet, url, source, type, similarity_score
        )
        SELECT id, post_id, title, snippet, url, source, type, similarity_score
        FROM evidence
    """)
    conn.execute("DROP TABLE evidence")
    conn.execute("ALTER TABLE evidence_migrated RENAME TO evidence")


def init_db():
    conn = get_db_connection()
    conn.execute("PRAGMA journal_mode=WAL")
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS clusters (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        claim_title TEXT NOT NULL,
        main_entities TEXT,
        average_risk REAL DEFAULT 0.0,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        text TEXT NOT NULL,
        claim_text TEXT,
        url TEXT,
        domain TEXT,
        verdict TEXT NOT NULL,
        confidence REAL DEFAULT 0.0,
        overall_risk REAL DEFAULT 0.0,
        explanation TEXT,
        linguistic_bias REAL,
        domain_credibility REAL,
        evidence_contradiction REAL,
        image_analysis TEXT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
        cluster_id INTEGER,
        FOREIGN KEY (cluster_id) REFERENCES clusters(id)
    )
    """)

    cursor.execute("PRAGMA table_info(posts)")
    post_columns = {row[1] for row in cursor.fetchall()}
    for column in ("linguistic_bias", "domain_credibility", "evidence_contradiction", "image_analysis"):
        if column not in post_columns:
            column_type = "TEXT" if column == "image_analysis" else "REAL"
            cursor.execute(f"ALTER TABLE posts ADD COLUMN {column} {column_type}")

    type_list = ", ".join(f"'{item}'" for item in EVIDENCE_TYPES)
    cursor.execute(f"""
    CREATE TABLE IF NOT EXISTS evidence (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        title TEXT,
        snippet TEXT,
        url TEXT,
        source TEXT,
        type TEXT CHECK(type IN ({type_list})),
        similarity_score REAL,
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS highlights (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        phrase TEXT NOT NULL,
        category TEXT CHECK(category IN ('sensational', 'fallacy', 'unverified')),
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS feedback (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        voter_token TEXT NOT NULL,
        vote INTEGER NOT NULL CHECK(vote IN (-1, 1)),
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(post_id, voter_token),
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE
    )
    """)

    cursor.execute("CREATE INDEX IF NOT EXISTS idx_posts_cluster_timestamp ON posts(cluster_id, timestamp)")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_feedback_post ON feedback(post_id)")

    migrate_evidence_types(conn)
    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print("Database initialized successfully.")
