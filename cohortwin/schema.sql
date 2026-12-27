PRAGMA foreign_keys = ON;
CREATE TABLE patients(
    person BLOB PRIMARY KEY NOT NULL, birth TEXT NOT NULL, death TEXT
) WITHOUT ROWID;
CREATE TABLE conditions(
    person BLOB NOT NULL REFERENCES patients, code TEXT NOT NULL, start TEXT NOT NULL, stop TEXT
);
CREATE TABLE medications(
    person BLOB NOT NULL REFERENCES patients, code TEXT NOT NULL, generic TEXT NOT NULL,
    start TEXT NOT NULL, stop TEXT, age_at_start INTEGER NOT NULL
);
CREATE TABLE observations(
    person BLOB NOT NULL REFERENCES patients, code TEXT NOT NULL, day TEXT NOT NULL,
    value REAL, category BLOB, unit TEXT NOT NULL,
    CHECK ((value IS NULL) <> (category IS NULL))
);
-- Source ordinals identify records only inside the private operator store.
CREATE TABLE removals(
    source TEXT NOT NULL, ordinal INTEGER NOT NULL, reason TEXT NOT NULL,
    PRIMARY KEY(source, ordinal)
) WITHOUT ROWID;
CREATE TABLE report(payload TEXT NOT NULL);
CREATE TABLE corrections(
    source TEXT NOT NULL, ordinal INTEGER NOT NULL, rule TEXT NOT NULL,
    PRIMARY KEY(source, ordinal, rule)
) WITHOUT ROWID;
