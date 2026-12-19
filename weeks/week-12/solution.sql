/* dag.yml
dag: the_shot
schedule: "0 6,18 * * *"
tasks:
  wait_shot_counts:
    materialized: sensor
    schedule: nightly
    timeout: 22h
    soft_fail: true
    depends_on: [shot_counts]
  wait_scrap_tickets:
    materialized: sensor
    schedule: nightly
    timeout: 22h
    soft_fail: true
    depends_on: [scrap_tickets]
  wait_jobs:
    materialized: sensor
    schedule: nightly
    timeout: 22h
    soft_fail: true
    depends_on: [jobs]
  shot_counts_history:
    materialized: incremental
    schedule: nightly
    incremental_strategy: merge
    unique_key: [machine, read_at_epoch]
    trigger_rule: none_failed
    depends_on: [shot_counts, wait_shot_counts]
  scrap_tickets_history:
    materialized: incremental
    schedule: nightly
    incremental_strategy: merge
    unique_key: [ticket_id]
    trigger_rule: none_failed
    depends_on: [scrap_tickets, wait_scrap_tickets]
  jobs_history:
    materialized: incremental
    incremental_strategy: merge
    unique_key: [job, loaded_epoch]
    trigger_rule: none_failed
    depends_on: [jobs, wait_jobs]
  job_output:
    materialized: table
    schedule: nightly
    trigger_rule: none_failed
    depends_on: [shot_counts_history, scrap_tickets_history, jobs_history]
    tests:
      - unique: job
      - not_null: job
      - not_null: shots
      - not_null: parts_made
      - not_null: scrap_parts
      - not_null: started_at
      - not_null: run_hours
*/

-- task: wait_shot_counts
SELECT 1 AS ready
FROM (
    SELECT COUNT(*) AS n
    FROM shot_counts
    WHERE SUBSTR(REPLACE(TRIM(COALESCE(_batch_id, '')), '/', '-'), 1, 10) = '{{ ds }}'
)
WHERE n > 0;

-- task: wait_scrap_tickets
SELECT 1 AS ready
FROM (
    SELECT COUNT(*) AS n
    FROM scrap_tickets
    WHERE SUBSTR(REPLACE(TRIM(COALESCE(_batch_id, '')), '/', '-'), 1, 10) = '{{ ds }}'
)
WHERE n > 0;

-- task: wait_jobs
SELECT 1 AS ready
FROM (
    SELECT COUNT(*) AS n
    FROM jobs
    WHERE SUBSTR(REPLACE(TRIM(COALESCE(_loaded_at, '')), '/', '-'), 1, 10) >= SUBSTR('{{ ts }}', 1, 10)
)
WHERE n > 0;

-- task: shot_counts_history
WITH raw_pre AS (
    SELECT
        UPPER(TRIM(COALESCE(machine, ''))) AS m0,
        UPPER(TRIM(COALESCE(job, ''))) AS j0,
        REPLACE(REPLACE(UPPER(TRIM(COALESCE(counter, ''))), ',', ''), ' ', '') AS c0,
        UPPER(TRIM(COALESCE(quality, ''))) AS q0,
        TRIM(COALESCE(read_at, '')) AS r0,
        TRIM(COALESCE(_batch_id, '')) AS batch_id,
        TRIM(COALESCE(_loaded_at, '')) AS l0
    FROM shot_counts
    WHERE LOWER(TRIM(COALESCE(machine, ''))) != 'machine'
),
ts_step1 AS (
    SELECT
        m0,
        j0,
        c0,
        q0,
        batch_id,
        r0,
        l0,
        CASE
            WHEN UPPER(r0) LIKE '% UTC' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || 'Z'
            WHEN UPPER(r0) LIKE '% GMT' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || 'Z'
            WHEN UPPER(r0) LIKE '% EST' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || '-05:00'
            WHEN UPPER(r0) LIKE '% EDT' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || '-04:00'
            WHEN UPPER(r0) LIKE '% CST' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || '-06:00'
            WHEN UPPER(r0) LIKE '% CDT' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || '-05:00'
            WHEN UPPER(r0) LIKE '% MST' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || '-07:00'
            WHEN UPPER(r0) LIKE '% MDT' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || '-06:00'
            WHEN UPPER(r0) LIKE '% PST' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || '-08:00'
            WHEN UPPER(r0) LIKE '% PDT' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || '-07:00'
            WHEN UPPER(r0) LIKE '% CET' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 4)) || '+01:00'
            WHEN UPPER(r0) LIKE '% CEST' THEN TRIM(SUBSTR(r0, 1, LENGTH(r0) - 5)) || '+02:00'
            ELSE r0
        END AS r1,
        CASE
            WHEN UPPER(l0) LIKE '% UTC' THEN TRIM(SUBSTR(l0, 1, LENGTH(l0) - 4)) || 'Z'
            WHEN UPPER(l0) LIKE '% GMT' THEN TRIM(SUBSTR(l0, 1, LENGTH(l0) - 4)) || 'Z'
            ELSE l0
        END AS l1
    FROM raw_pre
),
ts_step2 AS (
    SELECT
        m0,
        j0,
        c0,
        q0,
        batch_id,
        r0,
        l0,
        CASE
            WHEN r1 GLOB '[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*'
                THEN REPLACE(SUBSTR(r1, 1, 10), '/', '-') || SUBSTR(r1, 11)
            WHEN r1 GLOB '[0-9][0-9]/[0-9][0-9]/[0-9][0-9][0-9][0-9]*'
                THEN SUBSTR(r1, 7, 4) || '-' || SUBSTR(r1, 1, 2) || '-' || SUBSTR(r1, 4, 2) || SUBSTR(r1, 11)
            WHEN r1 GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][Tt ][0-9][0-9][0-9][0-9][0-9][0-9]*'
                THEN SUBSTR(r1, 1, 4) || '-' || SUBSTR(r1, 5, 2) || '-' || SUBSTR(r1, 7, 2) || 'T'
                     || SUBSTR(r1, 10, 2) || ':' || SUBSTR(r1, 12, 2) || ':' || SUBSTR(r1, 14, 2) || SUBSTR(r1, 16)
            WHEN r1 GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
                AND CAST(SUBSTR(r1, 1, 4) AS INTEGER) BETWEEN 2020 AND 2030
                THEN SUBSTR(r1, 1, 4) || '-' || SUBSTR(r1, 5, 2) || '-' || SUBSTR(r1, 7, 2) || 'T'
                     || SUBSTR(r1, 9, 2) || ':' || SUBSTR(r1, 11, 2) || ':' || SUBSTR(r1, 13, 2) || 'Z'
            ELSE r1
        END AS r2,
        CASE
            WHEN l1 GLOB '[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*'
                THEN REPLACE(SUBSTR(l1, 1, 10), '/', '-') || SUBSTR(l1, 11)
            ELSE l1
        END AS l2
    FROM ts_step1
),
parsed AS (
    SELECT
        CASE
            WHEN m0 IN ('', 'NULL', 'NONE', 'N/A', 'NA', '-', '--') THEN NULL
            WHEN m0 GLOB 'M-[0-9]*' AND SUBSTR(m0, 3) NOT GLOB '*[^0-9]*' AND LENGTH(m0) > 2
                THEN CASE WHEN LENGTH(SUBSTR(m0, 3)) <= 3 THEN 'M-' || SUBSTR('000' || SUBSTR(m0, 3), -3) ELSE 'M-' || SUBSTR(m0, 3) END
            WHEN m0 GLOB 'M[0-9]*' AND SUBSTR(m0, 2) NOT GLOB '*[^0-9]*' AND LENGTH(m0) > 1
                THEN CASE WHEN LENGTH(SUBSTR(m0, 2)) <= 3 THEN 'M-' || SUBSTR('000' || SUBSTR(m0, 2), -3) ELSE 'M-' || SUBSTR(m0, 2) END
            WHEN m0 GLOB 'M[_ ][0-9]*' AND SUBSTR(m0, 3) NOT GLOB '*[^0-9]*' AND LENGTH(m0) > 2
                THEN CASE WHEN LENGTH(SUBSTR(m0, 3)) <= 3 THEN 'M-' || SUBSTR('000' || SUBSTR(m0, 3), -3) ELSE 'M-' || SUBSTR(m0, 3) END
            WHEN m0 GLOB 'MACHINE[-_ ][0-9]*' AND SUBSTR(m0, 9) NOT GLOB '*[^0-9]*' AND LENGTH(m0) > 8
                THEN CASE WHEN LENGTH(SUBSTR(m0, 9)) <= 3 THEN 'M-' || SUBSTR('000' || SUBSTR(m0, 9), -3) ELSE 'M-' || SUBSTR(m0, 9) END
            WHEN m0 GLOB '[0-9]*' AND m0 NOT GLOB '*[^0-9]*'
                THEN CASE WHEN LENGTH(m0) <= 3 THEN 'M-' || SUBSTR('000' || m0, -3) ELSE 'M-' || m0 END
            ELSE m0
        END AS machine,
        CASE
            WHEN j0 IN ('', 'NULL', 'NONE', 'N/A', 'NA', 'IDLE', '-', '--', '0', '000000') THEN NULL
            WHEN j0 GLOB 'J[0-9]*' AND SUBSTR(j0, 2) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 1 AND CAST(SUBSTR(j0, 2) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 2)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 2), -6) ELSE 'J' || SUBSTR(j0, 2) END
            WHEN j0 GLOB 'J[-_ ][0-9]*' AND SUBSTR(j0, 3) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 2 AND CAST(SUBSTR(j0, 3) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 3)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 3), -6) ELSE 'J' || SUBSTR(j0, 3) END
            WHEN j0 GLOB 'JOB[0-9]*' AND SUBSTR(j0, 4) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 3 AND CAST(SUBSTR(j0, 4) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 4)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 4), -6) ELSE 'J' || SUBSTR(j0, 4) END
            WHEN j0 GLOB 'JOB[-_ ][0-9]*' AND SUBSTR(j0, 5) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 4 AND CAST(SUBSTR(j0, 5) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 5)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 5), -6) ELSE 'J' || SUBSTR(j0, 5) END
            WHEN j0 GLOB '[0-9]*' AND j0 NOT GLOB '*[^0-9]*' AND LENGTH(j0) BETWEEN 1 AND 7 AND CAST(j0 AS INTEGER) > 0
                THEN CASE WHEN LENGTH(j0) <= 6 THEN 'J' || SUBSTR('000000' || j0, -6) ELSE 'J' || j0 END
            ELSE NULL
        END AS job,
        CASE
            WHEN c0 GLOB '0X[0-9A-F]*' AND SUBSTR(c0, 3) NOT GLOB '*[^0-9A-F]*' AND LENGTH(c0) BETWEEN 3 AND 10 THEN
                (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('0000' || SUBSTR(c0, 3), -4), 1, 1)) - 1) * 4096
                + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('0000' || SUBSTR(c0, 3), -4), 2, 1)) - 1) * 256
                + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('0000' || SUBSTR(c0, 3), -4), 3, 1)) - 1) * 16
                + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('0000' || SUBSTR(c0, 3), -4), 4, 1)) - 1)
            WHEN c0 GLOB '*[0-9]*'
                AND LTRIM(LTRIM(c0, '+'), '-') NOT GLOB '*[^0-9.]*'
                AND (LENGTH(c0) - LENGTH(REPLACE(c0, '.', ''))) <= 1
                AND (LENGTH(c0) - LENGTH(REPLACE(REPLACE(c0, '+', ''), '-', ''))) <= 1
                AND (c0 NOT LIKE '%+%' OR SUBSTR(c0, 1, 1) = '+')
                AND (c0 NOT LIKE '%-%' OR SUBSTR(c0, 1, 1) = '-') THEN
                CASE
                    WHEN CAST(ROUND(CAST(c0 AS REAL)) AS INTEGER) BETWEEN -32768 AND -1
                        THEN CAST(ROUND(CAST(c0 AS REAL)) AS INTEGER) + 65536
                    WHEN CAST(ROUND(CAST(c0 AS REAL)) AS INTEGER) BETWEEN 0 AND 65535
                        THEN CAST(ROUND(CAST(c0 AS REAL)) AS INTEGER)
                    WHEN CAST(ROUND(CAST(c0 AS REAL)) AS INTEGER) >= 65536
                        THEN CAST(ROUND(CAST(c0 AS REAL)) AS INTEGER) % 65536
                    ELSE NULL
                END
            ELSE NULL
        END AS counter_u16,
        CASE
            WHEN q0 IN ('192', '192.0', '192.00', '0XC0', 'GOOD') THEN 1
            ELSE 0
        END AS quality_ok,
        CASE
            WHEN r0 GLOB '[0-9]*' AND r0 GLOB '*[0-9]*' AND r0 NOT GLOB '*[^0-9.]*' AND (LENGTH(r0) - LENGTH(REPLACE(r0, '.', ''))) <= 1 AND LENGTH(r0) >= 9
                AND NOT (r0 GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' AND CAST(SUBSTR(r0, 1, 4) AS INTEGER) BETWEEN 2020 AND 2030) THEN
                CASE
                    WHEN CAST(r0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(r0 AS REAL) / 1000000.0 AS INTEGER)
                    WHEN CAST(r0 AS REAL) >= 100000000000.0 THEN CAST(CAST(r0 AS REAL) / 1000.0 AS INTEGER)
                    ELSE CAST(CAST(r0 AS REAL) AS INTEGER)
                END
            ELSE CAST(STRFTIME('%s',
                CASE
                    WHEN r2 GLOB '*[+-][0-9][0-9]' THEN r2 || ':00'
                    WHEN r2 GLOB '*[+-][0-9][0-9][0-9][0-9]' THEN SUBSTR(r2, 1, LENGTH(r2) - 2) || ':' || SUBSTR(r2, -2)
                    ELSE r2
                END
            ) AS INTEGER)
        END AS read_at_epoch,
        batch_id,
        COALESCE(
            CASE
                WHEN l0 GLOB '[0-9]*' AND l0 GLOB '*[0-9]*' AND l0 NOT GLOB '*[^0-9.]*' AND (LENGTH(l0) - LENGTH(REPLACE(l0, '.', ''))) <= 1 AND LENGTH(l0) >= 9 THEN
                    CASE
                        WHEN CAST(l0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000000.0 AS INTEGER)
                        WHEN CAST(l0 AS REAL) >= 100000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000.0 AS INTEGER)
                        ELSE CAST(CAST(l0 AS REAL) AS INTEGER)
                    END
                ELSE CAST(STRFTIME('%s',
                    CASE
                        WHEN l2 GLOB '*[+-][0-9][0-9]' THEN l2 || ':00'
                        WHEN l2 GLOB '*[+-][0-9][0-9][0-9][0-9]' THEN SUBSTR(l2, 1, LENGTH(l2) - 2) || ':' || SUBSTR(l2, -2)
                        ELSE l2
                    END
                ) AS INTEGER)
            END,
            0
        ) AS loaded_epoch
    FROM ts_step2
),
deduped AS (
    SELECT
        machine,
        job,
        counter_u16,
        quality_ok,
        read_at_epoch,
        batch_id,
        loaded_epoch,
        ROW_NUMBER() OVER (
            PARTITION BY machine, read_at_epoch
            ORDER BY
                loaded_epoch DESC,
                batch_id DESC,
                quality_ok DESC,
                CASE WHEN counter_u16 IS NOT NULL THEN 1 ELSE 0 END DESC,
                CASE WHEN job IS NOT NULL THEN 1 ELSE 0 END DESC
        ) AS rn
    FROM parsed
    WHERE machine IS NOT NULL
      AND read_at_epoch BETWEEN 1577836800 AND 1893456000
)
SELECT
    src.machine,
    src.job,
    src.counter_u16,
    src.quality_ok,
    src.read_at_epoch,
    src.batch_id,
    src.loaded_epoch
FROM deduped AS src
{% if is_incremental() %}
LEFT JOIN {{ this }} AS t
  ON t.machine = src.machine
 AND t.read_at_epoch = src.read_at_epoch
{% endif %}
WHERE src.rn = 1
{% if is_incremental() %}
  AND (
      t.machine IS NULL
      OR src.loaded_epoch > t.loaded_epoch
      OR (src.loaded_epoch = t.loaded_epoch AND src.batch_id > t.batch_id)
  )
{% endif %}
;

-- task: scrap_tickets_history
WITH raw_pre AS (
    SELECT
        UPPER(TRIM(COALESCE(ticket_id, ''))) AS tid,
        UPPER(TRIM(COALESCE(job, ''))) AS j0,
        LOWER(REPLACE(TRIM(COALESCE(qty, '')), ',', '')) AS q_raw,
        LOWER(TRIM(COALESCE(unit, ''))) AS u_raw,
        TRIM(COALESCE(_batch_id, '')) AS batch_id,
        TRIM(COALESCE(_loaded_at, '')) AS l0
    FROM scrap_tickets
    WHERE LOWER(TRIM(COALESCE(ticket_id, ''))) != 'ticket_id'
),
ts_step AS (
    SELECT
        tid,
        j0,
        REPLACE(
            CASE
                WHEN q_raw LIKE '%pcs' THEN TRIM(SUBSTR(q_raw, 1, LENGTH(q_raw) - 3))
                WHEN q_raw LIKE '%kg' THEN TRIM(SUBSTR(q_raw, 1, LENGTH(q_raw) - 2))
                WHEN q_raw LIKE '%lb' THEN TRIM(SUBSTR(q_raw, 1, LENGTH(q_raw) - 2))
                WHEN q_raw LIKE '%oz' THEN TRIM(SUBSTR(q_raw, 1, LENGTH(q_raw) - 2))
                WHEN q_raw LIKE '%g' THEN TRIM(SUBSTR(q_raw, 1, LENGTH(q_raw) - 1))
                ELSE q_raw
            END,
            ' ',
            ''
        ) AS q0,
        CASE
            WHEN u_raw != '' THEN u_raw
            WHEN q_raw LIKE '%pcs' THEN 'pcs'
            WHEN q_raw LIKE '%kg' THEN 'kg'
            WHEN q_raw LIKE '%lb' THEN 'lb'
            WHEN q_raw LIKE '%oz' THEN 'oz'
            WHEN q_raw LIKE '%g' THEN 'g'
            ELSE ''
        END AS u0,
        batch_id,
        l0,
        CASE
            WHEN UPPER(l0) LIKE '% UTC' THEN TRIM(SUBSTR(l0, 1, LENGTH(l0) - 4)) || 'Z'
            WHEN UPPER(l0) LIKE '% GMT' THEN TRIM(SUBSTR(l0, 1, LENGTH(l0) - 4)) || 'Z'
            ELSE l0
        END AS l1
    FROM raw_pre
),
parsed AS (
    SELECT
        CASE WHEN tid IN ('', 'NULL', 'NONE', 'N/A', 'NA', '-') THEN NULL ELSE tid END AS ticket_id,
        CASE
            WHEN j0 IN ('', 'NULL', 'NONE', 'N/A', 'NA', 'IDLE', '-', '--', '0', '000000') THEN NULL
            WHEN j0 GLOB 'J[0-9]*' AND SUBSTR(j0, 2) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 1 AND CAST(SUBSTR(j0, 2) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 2)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 2), -6) ELSE 'J' || SUBSTR(j0, 2) END
            WHEN j0 GLOB 'J[-_ ][0-9]*' AND SUBSTR(j0, 3) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 2 AND CAST(SUBSTR(j0, 3) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 3)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 3), -6) ELSE 'J' || SUBSTR(j0, 3) END
            WHEN j0 GLOB 'JOB[0-9]*' AND SUBSTR(j0, 4) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 3 AND CAST(SUBSTR(j0, 4) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 4)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 4), -6) ELSE 'J' || SUBSTR(j0, 4) END
            WHEN j0 GLOB 'JOB[-_ ][0-9]*' AND SUBSTR(j0, 5) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 4 AND CAST(SUBSTR(j0, 5) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 5)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 5), -6) ELSE 'J' || SUBSTR(j0, 5) END
            WHEN j0 GLOB '[0-9]*' AND j0 NOT GLOB '*[^0-9]*' AND LENGTH(j0) BETWEEN 1 AND 7 AND CAST(j0 AS INTEGER) > 0
                THEN CASE WHEN LENGTH(j0) <= 6 THEN 'J' || SUBSTR('000000' || j0, -6) ELSE 'J' || j0 END
            ELSE NULL
        END AS job,
        CASE
            WHEN q0 GLOB '*[0-9]*'
                AND LTRIM(LTRIM(q0, '+'), '-') NOT GLOB '*[^0-9.]*'
                AND (LENGTH(q0) - LENGTH(REPLACE(q0, '.', ''))) <= 1
                AND (LENGTH(q0) - LENGTH(REPLACE(REPLACE(q0, '+', ''), '-', ''))) <= 1
                AND (q0 NOT LIKE '%+%' OR SUBSTR(q0, 1, 1) = '+')
                AND (q0 NOT LIKE '%-%' OR SUBSTR(q0, 1, 1) = '-')
                THEN CAST(q0 AS REAL)
            ELSE NULL
        END AS qty_val,
        CASE
            WHEN u0 IN ('pcs', 'pc', 'piece', 'pieces', 'ea', 'each', 'parts', 'part', 'units', 'unit', 'count', 'ct') THEN 'pcs'
            WHEN u0 IN ('kg', 'kgs', 'kilo', 'kilos', 'kilogram', 'kilograms') THEN 'kg'
            WHEN u0 IN ('g', 'gr', 'gm', 'gms', 'gram', 'grams') THEN 'g'
            WHEN u0 IN ('lb', 'lbs', 'pound', 'pounds') THEN 'lb'
            WHEN u0 IN ('oz', 'ounce', 'ounces') THEN 'oz'
            ELSE NULL
        END AS unit_norm,
        batch_id,
        COALESCE(
            CASE
                WHEN l0 GLOB '[0-9]*' AND l0 GLOB '*[0-9]*' AND l0 NOT GLOB '*[^0-9.]*' AND (LENGTH(l0) - LENGTH(REPLACE(l0, '.', ''))) <= 1 AND LENGTH(l0) >= 9 THEN
                    CASE
                        WHEN CAST(l0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000000.0 AS INTEGER)
                        WHEN CAST(l0 AS REAL) >= 100000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000.0 AS INTEGER)
                        ELSE CAST(CAST(l0 AS REAL) AS INTEGER)
                    END
                ELSE CAST(STRFTIME('%s',
                    CASE
                        WHEN l1 GLOB '*[+-][0-9][0-9]' THEN l1 || ':00'
                        WHEN l1 GLOB '*[+-][0-9][0-9][0-9][0-9]' THEN SUBSTR(l1, 1, LENGTH(l1) - 2) || ':' || SUBSTR(l1, -2)
                        ELSE l1
                    END
                ) AS INTEGER)
            END,
            0
        ) AS loaded_epoch
    FROM ts_step
),
deduped AS (
    SELECT
        ticket_id,
        job,
        qty_val,
        unit_norm,
        batch_id,
        loaded_epoch,
        ROW_NUMBER() OVER (
            PARTITION BY ticket_id
            ORDER BY
                loaded_epoch DESC,
                batch_id DESC,
                CASE WHEN qty_val IS NOT NULL AND unit_norm IS NOT NULL AND job IS NOT NULL THEN 1 ELSE 0 END DESC
        ) AS rn
    FROM parsed
    WHERE ticket_id IS NOT NULL
)
SELECT
    src.ticket_id,
    src.job,
    src.qty_val,
    src.unit_norm,
    src.batch_id,
    src.loaded_epoch
FROM deduped AS src
{% if is_incremental() %}
LEFT JOIN {{ this }} AS t
  ON t.ticket_id = src.ticket_id
{% endif %}
WHERE src.rn = 1
{% if is_incremental() %}
  AND (
      t.ticket_id IS NULL
      OR src.loaded_epoch > t.loaded_epoch
      OR (src.loaded_epoch = t.loaded_epoch AND src.batch_id > t.batch_id)
  )
{% endif %}
;

-- task: jobs_history
WITH raw_pre AS (
    SELECT
        UPPER(TRIM(COALESCE(job, ''))) AS j0,
        UPPER(TRIM(COALESCE(part, ''))) AS p0,
        REPLACE(REPLACE(TRIM(COALESCE(cavities, '')), ',', ''), ' ', '') AS cav0,
        LOWER(REPLACE(TRIM(COALESCE(part_weight_g, '')), ',', '')) AS w0,
        LOWER(TRIM(COALESCE(job_type, ''))) AS jt0,
        TRIM(COALESCE(_loaded_at, '')) AS l0
    FROM jobs
    WHERE LOWER(TRIM(COALESCE(job, ''))) != 'job'
),
ts_step AS (
    SELECT
        j0,
        p0,
        cav0,
        REPLACE(
            CASE
                WHEN w0 LIKE '%kg' THEN TRIM(SUBSTR(w0, 1, LENGTH(w0) - 2))
                WHEN w0 LIKE '%g' THEN TRIM(SUBSTR(w0, 1, LENGTH(w0) - 1))
                ELSE w0
            END,
            ' ',
            ''
        ) AS w_num,
        CASE WHEN w0 LIKE '%kg' THEN 1000.0 ELSE 1.0 END AS w_mult,
        jt0,
        l0,
        CASE
            WHEN UPPER(l0) LIKE '% UTC' THEN TRIM(SUBSTR(l0, 1, LENGTH(l0) - 4)) || 'Z'
            WHEN UPPER(l0) LIKE '% GMT' THEN TRIM(SUBSTR(l0, 1, LENGTH(l0) - 4)) || 'Z'
            ELSE l0
        END AS l1
    FROM raw_pre
),
parsed AS (
    SELECT
        CASE
            WHEN j0 IN ('', 'NULL', 'NONE', 'N/A', 'NA', 'IDLE', '-', '--', '0', '000000') THEN NULL
            WHEN j0 GLOB 'J[0-9]*' AND SUBSTR(j0, 2) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 1 AND CAST(SUBSTR(j0, 2) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 2)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 2), -6) ELSE 'J' || SUBSTR(j0, 2) END
            WHEN j0 GLOB 'J[-_ ][0-9]*' AND SUBSTR(j0, 3) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 2 AND CAST(SUBSTR(j0, 3) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 3)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 3), -6) ELSE 'J' || SUBSTR(j0, 3) END
            WHEN j0 GLOB 'JOB[0-9]*' AND SUBSTR(j0, 4) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 3 AND CAST(SUBSTR(j0, 4) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 4)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 4), -6) ELSE 'J' || SUBSTR(j0, 4) END
            WHEN j0 GLOB 'JOB[-_ ][0-9]*' AND SUBSTR(j0, 5) NOT GLOB '*[^0-9]*' AND LENGTH(j0) > 4 AND CAST(SUBSTR(j0, 5) AS INTEGER) > 0
                THEN CASE WHEN LENGTH(SUBSTR(j0, 5)) <= 6 THEN 'J' || SUBSTR('000000' || SUBSTR(j0, 5), -6) ELSE 'J' || SUBSTR(j0, 5) END
            WHEN j0 GLOB '[0-9]*' AND j0 NOT GLOB '*[^0-9]*' AND LENGTH(j0) BETWEEN 1 AND 7 AND CAST(j0 AS INTEGER) > 0
                THEN CASE WHEN LENGTH(j0) <= 6 THEN 'J' || SUBSTR('000000' || j0, -6) ELSE 'J' || j0 END
            ELSE NULL
        END AS job,
        CASE
            WHEN p0 IN ('', 'PART', 'NULL', 'NONE', 'N/A', 'NA', 'TBD', 'UNKNOWN', '-', '--') THEN NULL
            WHEN p0 GLOB 'P[0-9]*' AND SUBSTR(p0, 2) NOT GLOB '*[^0-9]*' THEN 'P-' || SUBSTR(p0, 2)
            WHEN p0 GLOB 'P[_ ][0-9]*' AND SUBSTR(p0, 3) NOT GLOB '*[^0-9]*' THEN 'P-' || SUBSTR(p0, 3)
            ELSE p0
        END AS part,
        CASE
            WHEN cav0 GLOB '*[0-9]*' AND cav0 NOT GLOB '*[^0-9.]*' AND (LENGTH(cav0) - LENGTH(REPLACE(cav0, '.', ''))) <= 1
                AND CAST(ROUND(CAST(cav0 AS REAL)) AS INTEGER) > 0
                THEN CAST(ROUND(CAST(cav0 AS REAL)) AS INTEGER)
            ELSE NULL
        END AS cavities,
        CASE
            WHEN w_num GLOB '*[0-9]*' AND w_num NOT GLOB '*[^0-9.]*' AND (LENGTH(w_num) - LENGTH(REPLACE(w_num, '.', ''))) <= 1
                AND CAST(w_num AS REAL) > 0
                THEN CAST(w_num AS REAL) * w_mult
            ELSE NULL
        END AS part_weight_g,
        CASE
            WHEN jt0 IN ('trial', 'tryout', 'mold tryout', 'mold_tryout', 'test', 'sample', 't') THEN 'trial'
            WHEN jt0 IN ('production', 'prod', 'p', 'standard', 'normal', 'run') THEN 'production'
            WHEN jt0 = '' OR jt0 IN ('null', 'none', 'n/a', 'na', '-') THEN NULL
            ELSE jt0
        END AS job_type,
        CASE
            WHEN l0 GLOB '[0-9]*' AND l0 GLOB '*[0-9]*' AND l0 NOT GLOB '*[^0-9.]*' AND (LENGTH(l0) - LENGTH(REPLACE(l0, '.', ''))) <= 1 AND LENGTH(l0) >= 9 THEN
                CASE
                    WHEN CAST(l0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000000.0 AS INTEGER)
                    WHEN CAST(l0 AS REAL) >= 100000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000.0 AS INTEGER)
                    ELSE CAST(CAST(l0 AS REAL) AS INTEGER)
                END
            ELSE CAST(STRFTIME('%s',
                CASE
                    WHEN l1 GLOB '*[+-][0-9][0-9]' THEN l1 || ':00'
                    WHEN l1 GLOB '*[+-][0-9][0-9][0-9][0-9]' THEN SUBSTR(l1, 1, LENGTH(l1) - 2) || ':' || SUBSTR(l1, -2)
                    ELSE l1
                END
            ) AS INTEGER)
        END AS loaded_epoch
    FROM ts_step
),
deduped AS (
    SELECT
        job,
        part,
        cavities,
        part_weight_g,
        job_type,
        loaded_epoch,
        ROW_NUMBER() OVER (
            PARTITION BY job, loaded_epoch
            ORDER BY
                CASE WHEN cavities IS NOT NULL THEN 1 ELSE 0 END DESC,
                CASE WHEN part_weight_g IS NOT NULL THEN 1 ELSE 0 END DESC,
                CASE WHEN part IS NOT NULL THEN 1 ELSE 0 END DESC
        ) AS rn
    FROM parsed
    WHERE job IS NOT NULL
      AND loaded_epoch BETWEEN 1577836800 AND 1893456000
)
SELECT
    src.job,
    src.part,
    src.cavities,
    src.part_weight_g,
    src.job_type,
    src.loaded_epoch
FROM deduped AS src
{% if is_incremental() %}
LEFT JOIN {{ this }} AS t
  ON t.job = src.job
 AND t.loaded_epoch = src.loaded_epoch
{% endif %}
WHERE src.rn = 1
{% if is_incremental() %}
  AND t.job IS NULL
{% endif %}
;

-- task: job_output
WITH valid_reads AS (
    SELECT
        machine,
        job,
        counter_u16,
        read_at_epoch,
        LAG(job) OVER (PARTITION BY machine ORDER BY read_at_epoch) AS prev_job,
        LAG(counter_u16) OVER (PARTITION BY machine ORDER BY read_at_epoch) AS prev_counter,
        LAG(read_at_epoch) OVER (PARTITION BY machine ORDER BY read_at_epoch) AS prev_read_at
    FROM shot_counts_history
    WHERE quality_ok = 1
      AND counter_u16 IS NOT NULL
),
same_job_intervals AS (
    SELECT
        machine,
        job,
        read_at_epoch,
        prev_read_at,
        read_at_epoch - prev_read_at AS dt_s,
        prev_counter,
        counter_u16
    FROM valid_reads
    WHERE job IS NOT NULL
      AND prev_job = job
      AND read_at_epoch > prev_read_at
),
job_rates AS (
    SELECT
        job,
        SUM(counter_u16 - prev_counter) * 1.0 / NULLIF(SUM(dt_s), 0) AS job_rate_per_s
    FROM same_job_intervals
    WHERE counter_u16 >= prev_counter
      AND dt_s > 0
    GROUP BY job
),
machine_rates AS (
    SELECT
        machine,
        SUM(counter_u16 - prev_counter) * 1.0 / NULLIF(SUM(dt_s), 0) AS mach_rate_per_s
    FROM same_job_intervals
    WHERE counter_u16 >= prev_counter
      AND dt_s > 0
    GROUP BY machine
),
interval_shots AS (
    SELECT
        s.machine,
        s.job,
        s.read_at_epoch,
        s.dt_s,
        CASE
            WHEN s.counter_u16 >= s.prev_counter THEN s.counter_u16 - s.prev_counter
            ELSE (
                CASE
                    WHEN (65536 - s.prev_counter + s.counter_u16) <= 32768
                        AND (
                            (
                                jr.job_rate_per_s IS NOT NULL
                                AND (65536 - s.prev_counter + s.counter_u16) <= (jr.job_rate_per_s * s.dt_s * 1.8 + 200.0)
                            )
                            OR (
                                jr.job_rate_per_s IS NULL
                                AND (65536 - s.prev_counter + s.counter_u16) <= MAX(
                                    COALESCE(mr.mach_rate_per_s, 0.35) * s.dt_s * 2.0 + 250.0,
                                    s.dt_s * 0.8 + 250.0
                                )
                            )
                        )
                        THEN 65536 - s.prev_counter + s.counter_u16
                    ELSE s.counter_u16
                END
            )
        END AS shots_delta
    FROM same_job_intervals AS s
    LEFT JOIN job_rates AS jr ON jr.job = s.job
    LEFT JOIN machine_rates AS mr ON mr.machine = s.machine
),
cav_ordered AS (
    SELECT
        job,
        cavities,
        loaded_epoch,
        LAG(cavities) OVER (PARTITION BY job ORDER BY loaded_epoch) AS prev_cavities
    FROM jobs_history
    WHERE cavities IS NOT NULL
),
cav_changes AS (
    SELECT
        job,
        cavities,
        loaded_epoch,
        ROW_NUMBER() OVER (PARTITION BY job ORDER BY loaded_epoch) AS ver_rn,
        LEAD(loaded_epoch) OVER (PARTITION BY job ORDER BY loaded_epoch) AS next_loaded_epoch
    FROM cav_ordered
    WHERE prev_cavities IS NULL OR cavities != prev_cavities
),
cav_scd AS (
    SELECT
        job,
        cavities,
        CASE WHEN ver_rn = 1 THEN 0 ELSE loaded_epoch END AS valid_from,
        COALESCE(next_loaded_epoch, 9999999999) AS valid_to
    FROM cav_changes
),
job_meta AS (
    SELECT
        job,
        MAX(CASE WHEN part_rn = 1 THEN part END) AS part,
        MAX(CASE WHEN wt_rn = 1 THEN part_weight_g END) AS part_weight_g,
        MAX(CASE WHEN jt_rn = 1 THEN job_type END) AS job_type
    FROM (
        SELECT
            job,
            part,
            part_weight_g,
            job_type,
            ROW_NUMBER() OVER (PARTITION BY job ORDER BY CASE WHEN part IS NOT NULL THEN 0 ELSE 1 END, loaded_epoch DESC) AS part_rn,
            ROW_NUMBER() OVER (PARTITION BY job ORDER BY CASE WHEN part_weight_g IS NOT NULL THEN 0 ELSE 1 END, loaded_epoch DESC) AS wt_rn,
            ROW_NUMBER() OVER (PARTITION BY job ORDER BY CASE WHEN job_type IS NOT NULL THEN 0 ELSE 1 END, loaded_epoch DESC) AS jt_rn
        FROM jobs_history
    )
    GROUP BY job
),
job_first_read AS (
    SELECT
        job,
        MIN(read_at_epoch) AS first_read_epoch
    FROM valid_reads
    WHERE job IS NOT NULL
    GROUP BY job
),
job_prod AS (
    SELECT
        i.job,
        SUM(i.shots_delta) AS shots,
        SUM(i.shots_delta * COALESCE(c.cavities, 0)) AS parts_made,
        SUM(i.dt_s) AS total_dt_s
    FROM interval_shots AS i
    LEFT JOIN cav_scd AS c
      ON c.job = i.job
     AND i.read_at_epoch >= c.valid_from
     AND i.read_at_epoch < c.valid_to
    GROUP BY i.job
),
job_scrap AS (
    SELECT
        t.job,
        CAST(
            SUM(
                CASE
                    WHEN t.unit_norm = 'pcs' THEN ROUND(t.qty_val)
                    WHEN t.unit_norm = 'kg' AND m.part_weight_g > 0 THEN ROUND((t.qty_val * 1000.0) / m.part_weight_g)
                    WHEN t.unit_norm = 'g' AND m.part_weight_g > 0 THEN ROUND(t.qty_val / m.part_weight_g)
                    WHEN t.unit_norm = 'lb' AND m.part_weight_g > 0 THEN ROUND((t.qty_val * 453.59237) / m.part_weight_g)
                    WHEN t.unit_norm = 'oz' AND m.part_weight_g > 0 THEN ROUND((t.qty_val * 28.349523125) / m.part_weight_g)
                    ELSE 0
                END
            ) AS INTEGER
        ) AS scrap_parts
    FROM scrap_tickets_history AS t
    JOIN job_meta AS m ON m.job = t.job
    WHERE t.job IS NOT NULL
      AND t.qty_val IS NOT NULL
      AND t.unit_norm IS NOT NULL
    GROUP BY t.job
)
SELECT
    f.job AS job,
    m.part AS part,
    CAST(COALESCE(p.shots, 0) AS INTEGER) AS shots,
    CAST(COALESCE(p.parts_made, 0) AS INTEGER) AS parts_made,
    CAST(CASE WHEN COALESCE(sc.scrap_parts, 0) < 0 THEN 0 ELSE COALESCE(sc.scrap_parts, 0) END AS INTEGER) AS scrap_parts,
    STRFTIME('%Y-%m-%dT%H:%M:%SZ', f.first_read_epoch, 'unixepoch') AS started_at,
    ROUND(COALESCE(p.total_dt_s, 0) / 3600.0, 2) AS run_hours
FROM job_first_read AS f
JOIN job_meta AS m ON m.job = f.job
LEFT JOIN job_prod AS p ON p.job = f.job
LEFT JOIN job_scrap AS sc ON sc.job = f.job
WHERE COALESCE(m.job_type, 'production') != 'trial'
ORDER BY f.first_read_epoch, f.job;
