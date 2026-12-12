CREATE TABLE IF NOT EXISTS sources (
    source TEXT PRIMARY KEY NOT NULL CHECK (length(trim(source)) > 0),
    reference TEXT NOT NULL UNIQUE CHECK (length(trim(reference)) > 0)
);

CREATE TABLE IF NOT EXISTS history (
    code TEXT NOT NULL CHECK (length(trim(code)) > 0),
    indicator TEXT NOT NULL CHECK (length(trim(indicator)) > 0),
    territory TEXT NOT NULL CHECK (length(trim(territory)) > 0),
    source TEXT NOT NULL REFERENCES sources(source),
    kind TEXT NOT NULL CHECK (kind IN ('факт','оцінка','прогноз')),
    period TEXT NOT NULL CHECK (valid_period_or_year(period)),
    value TEXT NOT NULL CHECK (finite_number(value)),
    unit TEXT NOT NULL CHECK (length(trim(unit)) > 0),
    published_at TEXT NOT NULL CHECK (valid_date(published_at)),
    retrieved_at TEXT NOT NULL CHECK (valid_date(retrieved_at) AND retrieved_at >= published_at),
    confidence TEXT NOT NULL CHECK (confidence IN ('високий','середній','низький')),
    methodology TEXT NOT NULL CHECK (length(trim(methodology)) > 0),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (code, territory, source, kind, period, revision)
);

CREATE VIEW IF NOT EXISTS latest AS
SELECT h.* FROM history h WHERE NOT EXISTS (
    SELECT 1 FROM history n WHERE
    (n.code,n.territory,n.source,n.kind,n.period) =
    (h.code,h.territory,h.source,h.kind,h.period) AND n.revision > h.revision
);

CREATE VIEW IF NOT EXISTS observations AS
SELECT * FROM latest WHERE length(period) > 4;

CREATE VIEW IF NOT EXISTS annual AS
SELECT a.* FROM latest a WHERE length(a.period) = 4 AND NOT EXISTS (
    SELECT 1 FROM observations d WHERE
    (a.code,a.territory,a.source,a.kind) = (d.code,d.territory,d.source,d.kind)
    AND substr(d.period,1,4) = a.period
);

CREATE TRIGGER IF NOT EXISTS annual_fallback BEFORE INSERT ON history
WHEN length(NEW.period) = 4 AND EXISTS (
    SELECT 1 FROM observations d WHERE
    (d.code,d.territory,d.source,d.kind) = (NEW.code,NEW.territory,NEW.source,NEW.kind)
    AND substr(d.period,1,4) = NEW.period
)
BEGIN SELECT RAISE(ABORT, 'Уже є детальніші дані за цей рік'); END;

CREATE TRIGGER IF NOT EXISTS history_update BEFORE UPDATE ON history
BEGIN SELECT RAISE(ABORT, 'Додайте нову версію'); END;
CREATE TRIGGER IF NOT EXISTS history_delete BEFORE DELETE ON history
BEGIN SELECT RAISE(ABORT, 'Видалення історії заборонено'); END;
CREATE TRIGGER IF NOT EXISTS source_update BEFORE UPDATE ON sources
BEGIN SELECT RAISE(ABORT, 'Зареєструйте нове джерело'); END;

-- REPLACE видаляє попередній рядок перед вставкою нового.
CREATE TRIGGER IF NOT EXISTS source_delete BEFORE DELETE ON sources
BEGIN SELECT RAISE(ABORT, 'Видалення зареєстрованого джерела заборонено'); END;
