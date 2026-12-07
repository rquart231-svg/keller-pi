-- Eine schmale Tabelle fuer alle Quellen: neue Sensoren brauchen keine Schemaaenderung.
CREATE TABLE IF NOT EXISTS measurements (
  id      BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  ts      DATETIME(3) NOT NULL,
  source  VARCHAR(64) NOT NULL,
  metric  VARCHAR(64) NOT NULL,
  value   DOUBLE      NOT NULL,
  unit    VARCHAR(16) NULL,
  INDEX idx_src_metric_ts (source, metric, ts),
  INDEX idx_ts (ts)
) ENGINE=InnoDB;

-- Verdichtete Werte (z. B. 5-Minuten-Mittel) fuer schnelle Diagramme
CREATE TABLE IF NOT EXISTS measurements_5min (
  bucket  DATETIME    NOT NULL,
  source  VARCHAR(64) NOT NULL,
  metric  VARCHAR(64) NOT NULL,
  avg_val DOUBLE, min_val DOUBLE, max_val DOUBLE,
  PRIMARY KEY (source, metric, bucket)
) ENGINE=InnoDB;

-- Aktueller Wert je Messgroesse (wird bei jedem Lesen ueberschrieben, fuer die App)
CREATE TABLE IF NOT EXISTS latest (
  source  VARCHAR(64) NOT NULL,
  metric  VARCHAR(64) NOT NULL,
  value   DOUBLE      NOT NULL,
  unit    VARCHAR(16) NULL,
  grp     VARCHAR(32) NULL,
  ts      DATETIME(3) NOT NULL,
  PRIMARY KEY (source, metric)
) ENGINE=InnoDB;
