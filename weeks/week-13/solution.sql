/* dag.yml
dag: the_timecard
schedule: "0 6,18 * * *"
tasks:
  wait_punches:
    materialized: sensor
    schedule: nightly
    timeout: 22h
    soft_fail: true
    depends_on: [punches]
  wait_timecard_edits:
    materialized: sensor
    schedule: nightly
    timeout: 22h
    soft_fail: true
    depends_on: [timecard_edits]
  wait_staff:
    materialized: sensor
    schedule: nightly
    timeout: 22h
    soft_fail: true
    depends_on: [staff]
  punches_history:
    materialized: incremental
    schedule: nightly
    incremental_strategy: merge
    unique_key: [punch_id]
    trigger_rule: none_failed
    depends_on: [punches, wait_punches]
  timecard_edits_history:
    materialized: incremental
    schedule: nightly
    incremental_strategy: merge
    unique_key: [edit_id]
    trigger_rule: none_failed
    depends_on: [timecard_edits, wait_timecard_edits]
  staff_history:
    materialized: incremental
    incremental_strategy: merge
    unique_key: [employee_id, loaded_epoch, rate_from_date]
    trigger_rule: none_failed
    depends_on: [staff, wait_staff]
  timecards:
    materialized: table
    schedule: nightly
    trigger_rule: none_failed
    depends_on: [punches_history, timecard_edits_history, staff_history]
    tests:
      - not_null: employee_id
      - not_null: week_start
      - not_null: days_worked
      - not_null: hours_worked
      - not_null: overtime_hours
      - not_null: unpaired_punches
      - not_null: hourly_rate
*/

-- task: wait_punches
SELECT 1 AS ready
FROM (
    SELECT COUNT(*) AS n
    FROM (
        SELECT TRIM(REPLACE(REPLACE(COALESCE(_batch_id, ''), CHAR(13), ''), CHAR(10), '')) AS b0
        FROM punches
    )
    WHERE (
        CASE
            WHEN b0 GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' THEN SUBSTR(b0, 1, 10)
            WHEN b0 GLOB '[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*' THEN REPLACE(SUBSTR(b0, 1, 10), '/', '-')
            WHEN b0 GLOB '[0-9][0-9]/[0-9][0-9]/[0-9][0-9][0-9][0-9]*' THEN SUBSTR(b0, 7, 4) || '-' || SUBSTR(b0, 1, 2) || '-' || SUBSTR(b0, 4, 2)
            WHEN b0 GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' THEN SUBSTR(b0, 1, 4) || '-' || SUBSTR(b0, 5, 2) || '-' || SUBSTR(b0, 7, 2)
            ELSE SUBSTR(REPLACE(b0, '/', '-'), 1, 10)
        END
    ) = '{{ ds }}'
)
WHERE n > 0;

-- task: wait_timecard_edits
SELECT 1 AS ready
FROM (
    SELECT COUNT(*) AS n
    FROM (
        SELECT TRIM(REPLACE(REPLACE(COALESCE(_batch_id, ''), CHAR(13), ''), CHAR(10), '')) AS b0
        FROM timecard_edits
    )
    WHERE (
        CASE
            WHEN b0 GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' THEN SUBSTR(b0, 1, 10)
            WHEN b0 GLOB '[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*' THEN REPLACE(SUBSTR(b0, 1, 10), '/', '-')
            WHEN b0 GLOB '[0-9][0-9]/[0-9][0-9]/[0-9][0-9][0-9][0-9]*' THEN SUBSTR(b0, 7, 4) || '-' || SUBSTR(b0, 1, 2) || '-' || SUBSTR(b0, 4, 2)
            WHEN b0 GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' THEN SUBSTR(b0, 1, 4) || '-' || SUBSTR(b0, 5, 2) || '-' || SUBSTR(b0, 7, 2)
            ELSE SUBSTR(REPLACE(b0, '/', '-'), 1, 10)
        END
    ) = '{{ ds }}'
)
WHERE n > 0;

-- task: wait_staff
SELECT 1 AS ready
FROM (
    SELECT COUNT(*) AS n
    FROM (
        SELECT TRIM(REPLACE(REPLACE(COALESCE(_loaded_at, ''), CHAR(13), ''), CHAR(10), '')) AS l0
        FROM staff
    )
    WHERE (
        CASE
            WHEN l0 GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*' THEN SUBSTR(l0, 1, 10)
            WHEN l0 GLOB '[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*' THEN REPLACE(SUBSTR(l0, 1, 10), '/', '-')
            WHEN l0 GLOB '[0-9][0-9]/[0-9][0-9]/[0-9][0-9][0-9][0-9]*' THEN SUBSTR(l0, 7, 4) || '-' || SUBSTR(l0, 1, 2) || '-' || SUBSTR(l0, 4, 2)
            WHEN l0 GLOB '[0-9]*' AND l0 GLOB '*[0-9]*' AND l0 NOT GLOB '*[^0-9.]*' AND LENGTH(l0) >= 9 THEN
                DATE(
                    CASE
                        WHEN CAST(l0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000000.0 AS INTEGER)
                        WHEN CAST(l0 AS REAL) >= 100000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000.0 AS INTEGER)
                        WHEN CAST(l0 AS REAL) >= 3500000000.0 THEN CAST(CAST(l0 AS REAL) AS INTEGER) - 2082844800
                        ELSE CAST(CAST(l0 AS REAL) AS INTEGER)
                    END,
                    'unixepoch'
                )
            ELSE SUBSTR(REPLACE(l0, '/', '-'), 1, 10)
        END
    ) >= SUBSTR('{{ ts }}', 1, 10)
)
WHERE n > 0;

-- task: punches_history
WITH stg1 AS (
    SELECT
        ROW_NUMBER() OVER () AS _m1,
        pid0,
        cid0,
        b0,
        d0,
        p0,
        batch_id,
        l0,
        CASE
            WHEN UPPER(p0) LIKE '% UTC' OR UPPER(p0) LIKE '% GMT' OR UPPER(p0) LIKE '% EST' OR UPPER(p0) LIKE '% EDT'
              OR UPPER(p0) LIKE '% CST' OR UPPER(p0) LIKE '% CDT' OR UPPER(p0) LIKE '% MST' OR UPPER(p0) LIKE '% MDT'
              OR UPPER(p0) LIKE '% PST' OR UPPER(p0) LIKE '% PDT' OR UPPER(p0) LIKE '% CET'
                THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 4))
            WHEN UPPER(p0) LIKE '% CEST' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 5))
            WHEN UPPER(p0) GLOB '*[0-9]Z' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 1))
            WHEN p0 GLOB '*[0-9][+-][0-9][0-9]:[0-9][0-9]' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 6))
            WHEN p0 GLOB '*[0-9] [+-][0-9][0-9]:[0-9][0-9]' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 7))
            WHEN p0 GLOB '*[0-9][+-][0-9][0-9][0-9][0-9]' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 5))
            WHEN p0 GLOB '*[0-9] [+-][0-9][0-9][0-9][0-9]' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 6))
            WHEN p0 GLOB '*[0-9][+-][0-9][0-9]' AND LENGTH(p0) >= 16 THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 3))
            WHEN p0 GLOB '*[0-9] [+-][0-9][0-9]' AND LENGTH(p0) >= 17 THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 4))
            ELSE p0
        END AS p_notz,
        CASE
            WHEN UPPER(p0) LIKE '% UTC' OR UPPER(p0) LIKE '% GMT' OR UPPER(p0) GLOB '*[0-9]Z' THEN 'Z'
            WHEN UPPER(p0) LIKE '% EST' OR UPPER(p0) LIKE '% CDT' THEN '-05:00'
            WHEN UPPER(p0) LIKE '% EDT' THEN '-04:00'
            WHEN UPPER(p0) LIKE '% CST' OR UPPER(p0) LIKE '% MDT' THEN '-06:00'
            WHEN UPPER(p0) LIKE '% MST' OR UPPER(p0) LIKE '% PDT' THEN '-07:00'
            WHEN UPPER(p0) LIKE '% PST' THEN '-08:00'
            WHEN UPPER(p0) LIKE '% CET' THEN '+01:00'
            WHEN UPPER(p0) LIKE '% CEST' THEN '+02:00'
            WHEN p0 GLOB '*[0-9][+-][0-9][0-9]:[0-9][0-9]' OR p0 GLOB '*[0-9] [+-][0-9][0-9]:[0-9][0-9]' THEN SUBSTR(p0, -6)
            WHEN p0 GLOB '*[0-9][+-][0-9][0-9][0-9][0-9]' OR p0 GLOB '*[0-9] [+-][0-9][0-9][0-9][0-9]' THEN SUBSTR(p0, -5, 3) || ':' || SUBSTR(p0, -2)
            WHEN (p0 GLOB '*[0-9][+-][0-9][0-9]' AND LENGTH(p0) >= 16) OR (p0 GLOB '*[0-9] [+-][0-9][0-9]' AND LENGTH(p0) >= 17) THEN SUBSTR(p0, -3) || ':00'
            ELSE ''
        END AS p_tz,
        CASE
            WHEN b0 LIKE ';%' OR b0 LIKE '%?%' OR b0 LIKE '%=%' THEN
                LTRIM(
                    CASE
                        WHEN INSTR(LTRIM(LTRIM(b0, ';'), '%'), '^') > 0 THEN SUBSTR(LTRIM(LTRIM(b0, ';'), '%'), 1, INSTR(LTRIM(LTRIM(b0, ';'), '%'), '^') - 1)
                        WHEN INSTR(LTRIM(LTRIM(b0, ';'), '%'), '=') > 0 THEN SUBSTR(LTRIM(LTRIM(b0, ';'), '%'), 1, INSTR(LTRIM(LTRIM(b0, ';'), '%'), '=') - 1)
                        WHEN INSTR(LTRIM(LTRIM(b0, ';'), '%'), '?') > 0 THEN SUBSTR(LTRIM(LTRIM(b0, ';'), '%'), 1, INSTR(LTRIM(LTRIM(b0, ';'), '%'), '?') - 1)
                        ELSE LTRIM(LTRIM(b0, ';'), '%')
                    END,
                    ' '
                )
            WHEN INSTR(b0, ':') > 0 THEN TRIM(SUBSTR(b0, INSTR(b0, ':') + 1))
            ELSE b0
        END AS b1,
        CASE
            WHEN UPPER(l0) LIKE '% UTC' OR UPPER(l0) LIKE '% GMT' THEN TRIM(SUBSTR(l0, 1, LENGTH(l0) - 4)) || 'Z'
            WHEN l0 GLOB '[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*' THEN REPLACE(SUBSTR(l0, 1, 10), '/', '-') || SUBSTR(l0, 11)
            ELSE l0
        END AS l1
    FROM (
        SELECT
            LOWER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(punch_id, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS pid0,
            UPPER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(clock_id, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS cid0,
            UPPER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(badge, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS b0,
            UPPER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(direction, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS d0,
            TRIM(REPLACE(REPLACE(REPLACE(COALESCE(punched_at, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')) AS p0,
            TRIM(REPLACE(REPLACE(REPLACE(COALESCE(_batch_id, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')) AS batch_id,
            TRIM(REPLACE(REPLACE(REPLACE(COALESCE(_loaded_at, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')) AS l0
        FROM punches
        WHERE LOWER(TRIM(COALESCE(punch_id, ''))) != 'punch_id'
          AND LOWER(TRIM(COALESCE(badge, ''))) != 'badge'
    )
),
stg2 AS (
    SELECT
        ROW_NUMBER() OVER () AS _m2,
        pid0,
        cid0,
        b0,
        d0,
        p0,
        p_tz,
        batch_id,
        l0,
        l1,
        ampm,
        p_core,
        CASE WHEN INSTR(REPLACE(p_core, 'T', ' '), ' ') > 0 THEN SUBSTR(REPLACE(p_core, 'T', ' '), 1, INSTR(REPLACE(p_core, 'T', ' '), ' ') - 1) ELSE p_core END AS d_part,
        CASE WHEN INSTR(REPLACE(p_core, 'T', ' '), ' ') > 0 THEN TRIM(SUBSTR(REPLACE(p_core, 'T', ' '), INSTR(REPLACE(p_core, 'T', ' '), ' ') + 1)) ELSE '' END AS t_part,
        CASE
            WHEN b1 GLOB '0X[0-9A-F]*' AND SUBSTR(b1, 3) NOT GLOB '*[^0-9A-F]*' AND LENGTH(b1) BETWEEN 3 AND 10 THEN SUBSTR(b1, 3)
            WHEN b1 GLOB 'BADGE[-_ ]*' THEN TRIM(SUBSTR(b1, 7))
            WHEN b1 GLOB 'BADGE[0-9]*' THEN SUBSTR(b1, 6)
            WHEN b1 GLOB 'CARD[-_ ]*' THEN TRIM(SUBSTR(b1, 6))
            WHEN b1 GLOB 'ID[-_ ]*' THEN TRIM(SUBSTR(b1, 4))
            WHEN b1 GLOB 'B[-_ ]*' THEN TRIM(SUBSTR(b1, 3))
            WHEN b1 GLOB '#*' THEN TRIM(SUBSTR(b1, 2))
            WHEN b1 GLOB 'B[0-9][0-9][0-9][0-9][0-9][0-9]*' AND SUBSTR(b1, 2) NOT GLOB '*[^0-9]*' THEN SUBSTR(b1, 2)
            WHEN INSTR(b1, '-') > 0 AND SUBSTR(b1, INSTR(b1, '-') + 1) GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]*' AND SUBSTR(b1, INSTR(b1, '-') + 1) NOT GLOB '*[^0-9]*'
                THEN SUBSTR(b1, INSTR(b1, '-') + 1)
            ELSE REPLACE(REPLACE(b1, '-', ''), ' ', '')
        END AS b2,
        CASE WHEN b1 GLOB '0X[0-9A-F]*' AND SUBSTR(b1, 3) NOT GLOB '*[^0-9A-F]*' AND LENGTH(b1) BETWEEN 3 AND 10 THEN 1 ELSE 0 END AS had_0x
    FROM (
        SELECT
            ROW_NUMBER() OVER () AS _m1b,
            pid0, cid0, b0, b1, d0, p0, p_tz, batch_id, l0, l1,
            CASE
                WHEN UPPER(REPLACE(p_notz, '.', '')) LIKE '%AM' THEN 'AM'
                WHEN UPPER(REPLACE(p_notz, '.', '')) LIKE '%PM' THEN 'PM'
                ELSE ''
            END AS ampm,
            TRIM(
                CASE
                    WHEN UPPER(p_notz) LIKE '%A.M.' OR UPPER(p_notz) LIKE '%P.M.' THEN SUBSTR(p_notz, 1, LENGTH(p_notz) - 4)
                    WHEN UPPER(p_notz) LIKE '%AM' OR UPPER(p_notz) LIKE '%PM' THEN SUBSTR(p_notz, 1, LENGTH(p_notz) - 2)
                    ELSE p_notz
                END
            ) AS p_core
        FROM stg1
    )
),
parsed AS (
    SELECT
        CASE
            WHEN pid0 != '' AND pid0 NOT IN ('null', 'none', 'n/a', 'na', '-') THEN pid0
            ELSE 'syn|' || clock_id || '|' || b0 || '|' || COALESCE(raw_dir, '') || '|' || CAST(punched_at_epoch AS TEXT)
        END AS punch_id,
        clock_id,
        b0 AS badge_raw,
        CASE
            WHEN b2 GLOB '[0-9]*' AND b2 NOT GLOB '*[^0-9]*' AND LENGTH(b2) >= 1 THEN COALESCE(NULLIF(LTRIM(b2, '0'), ''), '0')
            ELSE b2
        END AS badge_dec,
        CASE
            WHEN b2 NOT GLOB '*[^0-9A-F]*' AND LENGTH(b2) BETWEEN 1 AND 8 THEN
                CAST(
                    (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('00000000' || b2, -8), 1, 1)) - 1) * 268435456
                  + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('00000000' || b2, -8), 2, 1)) - 1) * 16777216
                  + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('00000000' || b2, -8), 3, 1)) - 1) * 1048576
                  + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('00000000' || b2, -8), 4, 1)) - 1) * 65536
                  + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('00000000' || b2, -8), 5, 1)) - 1) * 4096
                  + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('00000000' || b2, -8), 6, 1)) - 1) * 256
                  + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('00000000' || b2, -8), 7, 1)) - 1) * 16
                  + (INSTR('0123456789ABCDEF', SUBSTR(SUBSTR('00000000' || b2, -8), 8, 1)) - 1)
                AS TEXT)
            ELSE NULL
        END AS badge_hex,
        CASE
            WHEN b2 GLOB '[0-9]*' AND b2 NOT GLOB '*[^0-9]*' AND LENGTH(LTRIM(b2, '0')) > 6
                THEN COALESCE(NULLIF(LTRIM(SUBSTR(b2, -6), '0'), ''), '0')
            ELSE NULL
        END AS badge_suf6,
        CASE
            WHEN had_0x = 1 THEN 1
            WHEN b2 GLOB '*[A-F]*' AND b2 NOT GLOB '*[^0-9A-F]*' AND LENGTH(b2) BETWEEN 4 AND 8
             AND NOT (b2 GLOB 'E[0-9][0-9][0-9][0-9][0-9][0-9]') THEN 1
            ELSE 0
        END AS is_explicit_hex,
        raw_dir,
        punched_at_epoch,
        batch_id,
        loaded_epoch
    FROM (
        SELECT
            ROW_NUMBER() OVER () AS _m3,
            pid0, b0, b2, had_0x, batch_id,
            CASE
                WHEN cid0 IN ('', 'NULL', 'NONE', 'N/A', 'NA', '-') THEN ''
                WHEN cid0 GLOB 'C-[0-9]*' AND SUBSTR(cid0, 3) NOT GLOB '*[^0-9]*' AND LENGTH(cid0) > 2
                    THEN CASE WHEN LENGTH(SUBSTR(cid0, 3)) <= 3 THEN 'C-' || SUBSTR('000' || SUBSTR(cid0, 3), -3) ELSE 'C-' || SUBSTR(cid0, 3) END
                WHEN cid0 GLOB 'C[0-9]*' AND SUBSTR(cid0, 2) NOT GLOB '*[^0-9]*' AND LENGTH(cid0) > 1
                    THEN CASE WHEN LENGTH(SUBSTR(cid0, 2)) <= 3 THEN 'C-' || SUBSTR('000' || SUBSTR(cid0, 2), -3) ELSE 'C-' || SUBSTR(cid0, 2) END
                WHEN cid0 GLOB 'C[_ ][0-9]*' AND SUBSTR(cid0, 3) NOT GLOB '*[^0-9]*' AND LENGTH(cid0) > 2
                    THEN CASE WHEN LENGTH(SUBSTR(cid0, 3)) <= 3 THEN 'C-' || SUBSTR('000' || SUBSTR(cid0, 3), -3) ELSE 'C-' || SUBSTR(cid0, 3) END
                WHEN cid0 GLOB 'CLOCK[-_ ][0-9]*' AND SUBSTR(cid0, 7) NOT GLOB '*[^0-9]*' AND LENGTH(cid0) > 6
                    THEN CASE WHEN LENGTH(SUBSTR(cid0, 7)) <= 3 THEN 'C-' || SUBSTR('000' || SUBSTR(cid0, 7), -3) ELSE 'C-' || SUBSTR(cid0, 7) END
                WHEN cid0 GLOB '[0-9]*' AND cid0 NOT GLOB '*[^0-9]*'
                    THEN CASE WHEN LENGTH(cid0) <= 3 THEN 'C-' || SUBSTR('000' || cid0, -3) ELSE 'C-' || cid0 END
                ELSE cid0
            END AS clock_id,
            CASE
                WHEN REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%MEAL%' OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%LUNCH%' THEN
                    CASE
                        WHEN REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%_IN' OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE 'IN_%'
                          OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%END%' OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%RETURN%'
                          OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%BACK%' OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') IN ('MEALIN', 'LUNCHIN') THEN 'IN'
                        WHEN REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%_OUT' OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE 'OUT_%'
                          OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%START%' OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%BEGIN%'
                          OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') IN ('MEALOUT', 'LUNCHOUT') THEN 'OUT'
                        ELSE 'MEAL'
                    END
                WHEN REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%BREAK%' OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') LIKE '%REST%'
                  OR REPLACE(REPLACE(d0, '-', '_'), ' ', '_') IN ('B', 'BRK', 'BO', 'BI') THEN 'BREAK'
                WHEN REPLACE(REPLACE(d0, '-', '_'), ' ', '_') IN (
                    'IN', 'I', 'CLOCK_IN', 'CLOCKIN', 'PUNCH_IN', 'PUNCHIN', 'START', 'SHIFT_IN', 'SHIFT_START',
                    'ARRIVE', 'ENTER', 'ENTRY', 'IN_WORK', 'WORK_IN', 'ON', 'MI', 'M_IN'
                ) THEN 'IN'
                WHEN REPLACE(REPLACE(d0, '-', '_'), ' ', '_') IN (
                    'OUT', 'O', 'CLOCK_OUT', 'CLOCKOUT', 'PUNCH_OUT', 'PUNCHOUT', 'STOP', 'END', 'SHIFT_OUT', 'SHIFT_END',
                    'DEPART', 'EXIT', 'LEAVE', 'OUT_WORK', 'WORK_OUT', 'OFF', 'MO', 'M_OUT'
                ) THEN 'OUT'
                WHEN REPLACE(REPLACE(d0, '-', '_'), ' ', '_') IN ('M') THEN 'MEAL'
                WHEN REPLACE(REPLACE(d0, '-', '_'), ' ', '_') IN ('SWIPE', 'PUNCH', 'TOGGLE', 'AUTO') THEN 'TOGGLE'
                ELSE NULL
            END AS raw_dir,
            CASE
                WHEN p0 GLOB '[0-9]*' AND p0 GLOB '*[0-9]*' AND p0 NOT GLOB '*[^0-9.]*'
                 AND (LENGTH(p0) - LENGTH(REPLACE(p0, '.', ''))) <= 1 AND LENGTH(p0) >= 9
                 AND NOT (LENGTH(p0) IN (12, 14) AND CAST(SUBSTR(p0, 1, 4) AS INTEGER) BETWEEN 2020 AND 2030) THEN
                    CASE
                        WHEN CAST(p0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(p0 AS REAL) / 1000000.0 AS INTEGER)
                        WHEN CAST(p0 AS REAL) >= 100000000000.0 THEN CAST(CAST(p0 AS REAL) / 1000.0 AS INTEGER)
                        WHEN CAST(p0 AS REAL) >= 3500000000.0 AND CAST(p0 AS REAL) <= 4300000000.0 THEN CAST(CAST(p0 AS REAL) AS INTEGER) - 2082844800
                        ELSE CAST(CAST(p0 AS REAL) AS INTEGER)
                    END
                ELSE CAST(STRFTIME('%s',
                    (
                        CASE
                            WHEN d_part GLOB '[0-9][0-9][0-9][0-9]-[0-9]*-[0-9]*' THEN
                                SUBSTR(d_part, 1, 4) || '-' || SUBSTR('00' || SUBSTR(d_part, 6, INSTR(SUBSTR(d_part, 6), '-') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, 6), INSTR(SUBSTR(d_part, 6), '-') + 1), -2)
                            WHEN d_part GLOB '[0-9][0-9][0-9][0-9]/[0-9]*/[0-9]*' THEN
                                SUBSTR(d_part, 1, 4) || '-' || SUBSTR('00' || SUBSTR(d_part, 6, INSTR(SUBSTR(d_part, 6), '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, 6), INSTR(SUBSTR(d_part, 6), '/') + 1), -2)
                            WHEN d_part GLOB '[0-9]*/[0-9]*/[0-9][0-9][0-9][0-9]' THEN
                                CASE
                                    WHEN CAST(SUBSTR(d_part, 1, INSTR(d_part, '/') - 1) AS INTEGER) > 12
                                     AND CAST(SUBSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), '/') - 1) AS INTEGER) <= 12
                                        THEN SUBSTR(d_part, -4) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(d_part, 1, INSTR(d_part, '/') - 1), -2)
                                    ELSE SUBSTR(d_part, -4) || '-' || SUBSTR('00' || SUBSTR(d_part, 1, INSTR(d_part, '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), '/') - 1), -2)
                                END
                            WHEN d_part GLOB '[0-9]*/[0-9]*/[0-9][0-9]' THEN
                                CASE
                                    WHEN CAST(SUBSTR(d_part, 1, INSTR(d_part, '/') - 1) AS INTEGER) > 12
                                     AND CAST(SUBSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), '/') - 1) AS INTEGER) <= 12
                                        THEN '20' || SUBSTR(d_part, -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(d_part, 1, INSTR(d_part, '/') - 1), -2)
                                    ELSE '20' || SUBSTR(d_part, -2) || '-' || SUBSTR('00' || SUBSTR(d_part, 1, INSTR(d_part, '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), '/') - 1), -2)
                                END
                            WHEN d_part GLOB '[0-9]*-[0-9]*-[0-9][0-9][0-9][0-9]' THEN
                                CASE
                                    WHEN CAST(SUBSTR(d_part, 1, INSTR(d_part, '-') - 1) AS INTEGER) > 12
                                     AND CAST(SUBSTR(SUBSTR(d_part, INSTR(d_part, '-') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '-') + 1), '-') - 1) AS INTEGER) <= 12
                                        THEN SUBSTR(d_part, -4) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, INSTR(d_part, '-') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '-') + 1), '-') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(d_part, 1, INSTR(d_part, '-') - 1), -2)
                                    ELSE SUBSTR(d_part, -4) || '-' || SUBSTR('00' || SUBSTR(d_part, 1, INSTR(d_part, '-') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, INSTR(d_part, '-') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '-') + 1), '-') - 1), -2)
                                END
                            WHEN d_part GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' AND t_part GLOB '[0-9][0-9][0-9][0-9]*'
                                THEN SUBSTR(d_part, 1, 4) || '-' || SUBSTR(d_part, 5, 2) || '-' || SUBSTR(d_part, 7, 2)
                            WHEN p_core GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]*' AND LENGTH(p_core) IN (12, 14) AND CAST(SUBSTR(p_core, 1, 4) AS INTEGER) BETWEEN 2020 AND 2030
                                THEN SUBSTR(p_core, 1, 4) || '-' || SUBSTR(p_core, 5, 2) || '-' || SUBSTR(p_core, 7, 2)
                            ELSE d_part
                        END
                    ) || (
                        CASE
                            WHEN INSTR(t_part, ':') > 0 THEN
                                'T' || SUBSTR('00' || CAST(
                                    CASE
                                        WHEN ampm = 'AM' AND CAST(SUBSTR(t_part, 1, INSTR(t_part, ':') - 1) AS INTEGER) = 12 THEN 0
                                        WHEN ampm = 'PM' AND CAST(SUBSTR(t_part, 1, INSTR(t_part, ':') - 1) AS INTEGER) BETWEEN 1 AND 11 THEN CAST(SUBSTR(t_part, 1, INSTR(t_part, ':') - 1) AS INTEGER) + 12
                                        ELSE CAST(SUBSTR(t_part, 1, INSTR(t_part, ':') - 1) AS INTEGER)
                                    END AS TEXT
                                ), -2) || SUBSTR(t_part, INSTR(t_part, ':'))
                            WHEN d_part GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' AND t_part GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]*'
                                THEN 'T' || SUBSTR(t_part, 1, 2) || ':' || SUBSTR(t_part, 3, 2) || ':' || SUBSTR(t_part, 5, 2)
                            WHEN d_part GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' AND t_part GLOB '[0-9][0-9][0-9][0-9]'
                                THEN 'T' || SUBSTR(t_part, 1, 2) || ':' || SUBSTR(t_part, 3, 2)
                            WHEN p_core GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' AND CAST(SUBSTR(p_core, 1, 4) AS INTEGER) BETWEEN 2020 AND 2030
                                THEN 'T' || SUBSTR(p_core, 9, 2) || ':' || SUBSTR(p_core, 11, 2) || ':' || SUBSTR(p_core, 13, 2)
                            WHEN p_core GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' AND CAST(SUBSTR(p_core, 1, 4) AS INTEGER) BETWEEN 2020 AND 2030
                                THEN 'T' || SUBSTR(p_core, 9, 2) || ':' || SUBSTR(p_core, 11, 2)
                            ELSE ''
                        END
                    ) || p_tz
                ) AS INTEGER)
            END AS punched_at_epoch,
            COALESCE(
                CASE
                    WHEN l0 GLOB '[0-9]*' AND l0 GLOB '*[0-9]*' AND l0 NOT GLOB '*[^0-9.]*' AND (LENGTH(l0) - LENGTH(REPLACE(l0, '.', ''))) <= 1 AND LENGTH(l0) >= 9 THEN
                        CASE
                            WHEN CAST(l0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000000.0 AS INTEGER)
                            WHEN CAST(l0 AS REAL) >= 100000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000.0 AS INTEGER)
                            WHEN CAST(l0 AS REAL) >= 3500000000.0 AND CAST(l0 AS REAL) <= 4300000000.0 THEN CAST(CAST(l0 AS REAL) AS INTEGER) - 2082844800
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
        FROM stg2
    )
    WHERE b0 NOT IN ('', 'NULL', 'NONE', 'N/A', 'NA', '-')
      AND raw_dir IS NOT NULL
      AND raw_dir != 'BREAK'
      AND punched_at_epoch BETWEEN 1577836800 AND 1893456000
),
deduped AS (
    SELECT
        punch_id, clock_id, badge_raw, badge_dec, badge_hex, badge_suf6, is_explicit_hex, raw_dir, punched_at_epoch, batch_id, loaded_epoch,
        ROW_NUMBER() OVER (PARTITION BY punch_id ORDER BY loaded_epoch DESC, batch_id DESC) AS rn
    FROM parsed
)
SELECT
    src.punch_id, src.clock_id, src.badge_raw, src.badge_dec, src.badge_hex, src.badge_suf6, src.is_explicit_hex, src.raw_dir, src.punched_at_epoch, src.batch_id, src.loaded_epoch
FROM deduped AS src
{% if is_incremental() %}
LEFT JOIN {{ this }} AS t
  ON t.punch_id = src.punch_id
{% endif %}
WHERE src.rn = 1
{% if is_incremental() %}
  AND (
      t.punch_id IS NULL
      OR src.loaded_epoch > t.loaded_epoch
      OR (src.loaded_epoch = t.loaded_epoch AND src.batch_id > t.batch_id)
  )
{% endif %}
;

-- task: timecard_edits_history
WITH stg AS (
    SELECT
        ROW_NUMBER() OVER () AS _m2,
        eid0, emp0, act0, dir0, p0, p_tz, ampm, p_core, ent0, ent1, batch_id, l0, l1,
        CASE WHEN INSTR(REPLACE(p_core, 'T', ' '), ' ') > 0 THEN SUBSTR(REPLACE(p_core, 'T', ' '), 1, INSTR(REPLACE(p_core, 'T', ' '), ' ') - 1) ELSE p_core END AS d_part,
        CASE WHEN INSTR(REPLACE(p_core, 'T', ' '), ' ') > 0 THEN TRIM(SUBSTR(REPLACE(p_core, 'T', ' '), INSTR(REPLACE(p_core, 'T', ' '), ' ') + 1)) ELSE '' END AS t_part
    FROM (
        SELECT
            ROW_NUMBER() OVER () AS _m1,
            eid0, emp0, act0, dir0, p0, p_tz, ent0, ent1, batch_id, l0, l1,
            CASE WHEN UPPER(REPLACE(p_notz, '.', '')) LIKE '%AM' THEN 'AM' WHEN UPPER(REPLACE(p_notz, '.', '')) LIKE '%PM' THEN 'PM' ELSE '' END AS ampm,
            TRIM(
                CASE
                    WHEN UPPER(p_notz) LIKE '%A.M.' OR UPPER(p_notz) LIKE '%P.M.' THEN SUBSTR(p_notz, 1, LENGTH(p_notz) - 4)
                    WHEN UPPER(p_notz) LIKE '%AM' OR UPPER(p_notz) LIKE '%PM' THEN SUBSTR(p_notz, 1, LENGTH(p_notz) - 2)
                    ELSE p_notz
                END
            ) AS p_core
        FROM (
            SELECT
                ROW_NUMBER() OVER () AS _m0,
                eid0, emp0, act0, dir0, p0, ent0, batch_id, l0,
                CASE
                    WHEN UPPER(p0) LIKE '% UTC' OR UPPER(p0) LIKE '% GMT' OR UPPER(p0) LIKE '% EST' OR UPPER(p0) LIKE '% EDT'
                      OR UPPER(p0) LIKE '% CST' OR UPPER(p0) LIKE '% CDT' OR UPPER(p0) LIKE '% MST' OR UPPER(p0) LIKE '% MDT'
                      OR UPPER(p0) LIKE '% PST' OR UPPER(p0) LIKE '% PDT' OR UPPER(p0) LIKE '% CET' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 4))
                    WHEN UPPER(p0) LIKE '% CEST' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 5))
                    WHEN UPPER(p0) GLOB '*[0-9]Z' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 1))
                    WHEN p0 GLOB '*[0-9][+-][0-9][0-9]:[0-9][0-9]' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 6))
                    WHEN p0 GLOB '*[0-9] [+-][0-9][0-9]:[0-9][0-9]' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 7))
                    WHEN p0 GLOB '*[0-9][+-][0-9][0-9][0-9][0-9]' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 5))
                    WHEN p0 GLOB '*[0-9] [+-][0-9][0-9][0-9][0-9]' THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 6))
                    WHEN p0 GLOB '*[0-9][+-][0-9][0-9]' AND LENGTH(p0) >= 16 THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 3))
                    WHEN p0 GLOB '*[0-9] [+-][0-9][0-9]' AND LENGTH(p0) >= 17 THEN TRIM(SUBSTR(p0, 1, LENGTH(p0) - 4))
                    ELSE p0
                END AS p_notz,
                CASE
                    WHEN UPPER(p0) LIKE '% UTC' OR UPPER(p0) LIKE '% GMT' OR UPPER(p0) GLOB '*[0-9]Z' THEN 'Z'
                    WHEN UPPER(p0) LIKE '% EST' OR UPPER(p0) LIKE '% CDT' THEN '-05:00'
                    WHEN UPPER(p0) LIKE '% EDT' THEN '-04:00'
                    WHEN UPPER(p0) LIKE '% CST' OR UPPER(p0) LIKE '% MDT' THEN '-06:00'
                    WHEN UPPER(p0) LIKE '% MST' OR UPPER(p0) LIKE '% PDT' THEN '-07:00'
                    WHEN UPPER(p0) LIKE '% PST' THEN '-08:00'
                    WHEN UPPER(p0) LIKE '% CET' THEN '+01:00'
                    WHEN UPPER(p0) LIKE '% CEST' THEN '+02:00'
                    WHEN p0 GLOB '*[0-9][+-][0-9][0-9]:[0-9][0-9]' OR p0 GLOB '*[0-9] [+-][0-9][0-9]:[0-9][0-9]' THEN SUBSTR(p0, -6)
                    WHEN p0 GLOB '*[0-9][+-][0-9][0-9][0-9][0-9]' OR p0 GLOB '*[0-9] [+-][0-9][0-9][0-9][0-9]' THEN SUBSTR(p0, -5, 3) || ':' || SUBSTR(p0, -2)
                    WHEN (p0 GLOB '*[0-9][+-][0-9][0-9]' AND LENGTH(p0) >= 16) OR (p0 GLOB '*[0-9] [+-][0-9][0-9]' AND LENGTH(p0) >= 17) THEN SUBSTR(p0, -3) || ':00'
                    ELSE ''
                END AS p_tz,
                CASE
                    WHEN UPPER(ent0) LIKE '% UTC' OR UPPER(ent0) LIKE '% GMT' THEN TRIM(SUBSTR(ent0, 1, LENGTH(ent0) - 4)) || 'Z'
                    WHEN ent0 GLOB '[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*' THEN REPLACE(SUBSTR(ent0, 1, 10), '/', '-') || SUBSTR(ent0, 11)
                    ELSE ent0
                END AS ent1,
                CASE
                    WHEN UPPER(l0) LIKE '% UTC' OR UPPER(l0) LIKE '% GMT' THEN TRIM(SUBSTR(l0, 1, LENGTH(l0) - 4)) || 'Z'
                    WHEN l0 GLOB '[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*' THEN REPLACE(SUBSTR(l0, 1, 10), '/', '-') || SUBSTR(l0, 11)
                    ELSE l0
                END AS l1
            FROM (
                SELECT
                    LOWER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(edit_id, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS eid0,
                    UPPER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(employee_id, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS emp0,
                    LOWER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(action, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS act0,
                    UPPER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(direction, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS dir0,
                    TRIM(REPLACE(REPLACE(REPLACE(COALESCE(punch_time, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')) AS p0,
                    TRIM(REPLACE(REPLACE(REPLACE(COALESCE(entered_at, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')) AS ent0,
                    TRIM(REPLACE(REPLACE(REPLACE(COALESCE(_batch_id, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')) AS batch_id,
                    TRIM(REPLACE(REPLACE(REPLACE(COALESCE(_loaded_at, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')) AS l0
                FROM timecard_edits
                WHERE LOWER(TRIM(COALESCE(edit_id, ''))) != 'edit_id'
                  AND LOWER(TRIM(COALESCE(employee_id, ''))) != 'employee_id'
            )
        )
    )
),
deduped AS (
    SELECT
        edit_id, employee_id, action_norm, direction_norm, punch_epoch, entered_epoch, batch_id, loaded_epoch,
        ROW_NUMBER() OVER (PARTITION BY edit_id ORDER BY loaded_epoch DESC, batch_id DESC, entered_epoch DESC) AS rn
    FROM (
        SELECT
            CASE
                WHEN eid0 != '' AND eid0 NOT IN ('null', 'none', 'n/a', 'na', '-') THEN eid0
                ELSE 'syn|' || employee_id || '|' || action_norm || '|' || direction_norm || '|' || CAST(punch_epoch AS TEXT) || '|' || CAST(entered_epoch AS TEXT)
            END AS edit_id,
            employee_id, action_norm, direction_norm, punch_epoch, entered_epoch, batch_id, loaded_epoch
        FROM (
            SELECT
                ROW_NUMBER() OVER () AS _m3,
                eid0, batch_id,
                CASE
                    WHEN emp0 IN ('', 'NULL', 'NONE', 'N/A', 'NA', '-') THEN NULL
                    WHEN emp0 GLOB 'E[0-9]*' AND SUBSTR(emp0, 2) NOT GLOB '*[^0-9]*' AND LENGTH(emp0) > 1
                        THEN CASE WHEN LENGTH(SUBSTR(emp0, 2)) <= 6 THEN 'E' || SUBSTR('000000' || SUBSTR(emp0, 2), -6) ELSE 'E' || SUBSTR(emp0, 2) END
                    WHEN emp0 GLOB 'E[-_ ][0-9]*' AND SUBSTR(emp0, 3) NOT GLOB '*[^0-9]*' AND LENGTH(emp0) > 2
                        THEN CASE WHEN LENGTH(SUBSTR(emp0, 3)) <= 6 THEN 'E' || SUBSTR('000000' || SUBSTR(emp0, 3), -6) ELSE 'E' || SUBSTR(emp0, 3) END
                    WHEN emp0 GLOB 'EMP[-_ ][0-9]*' AND SUBSTR(emp0, 5) NOT GLOB '*[^0-9]*' AND LENGTH(emp0) > 4
                        THEN CASE WHEN LENGTH(SUBSTR(emp0, 5)) <= 6 THEN 'E' || SUBSTR('000000' || SUBSTR(emp0, 5), -6) ELSE 'E' || SUBSTR(emp0, 5) END
                    WHEN emp0 GLOB '[0-9]*' AND emp0 NOT GLOB '*[^0-9]*' AND LENGTH(emp0) BETWEEN 1 AND 7
                        THEN CASE WHEN LENGTH(emp0) <= 6 THEN 'E' || SUBSTR('000000' || emp0, -6) ELSE 'E' || emp0 END
                    ELSE emp0
                END AS employee_id,
                CASE
                    WHEN act0 IN ('add', 'insert', 'create', 'new', '+') THEN 'add'
                    WHEN act0 IN ('delete', 'del', 'remove', 'rm', 'void', 'cancel', '-') THEN 'delete'
                    ELSE NULL
                END AS action_norm,
                CASE
                    WHEN REPLACE(REPLACE(dir0, '-', '_'), ' ', '_') IN ('IN', 'I', 'CLOCK_IN', 'CLOCKIN', 'PUNCH_IN', 'START', 'MEAL_IN', 'MEAL_END', 'LUNCH_IN', 'LUNCH_END') THEN 'IN'
                    WHEN REPLACE(REPLACE(dir0, '-', '_'), ' ', '_') IN ('OUT', 'O', 'CLOCK_OUT', 'CLOCKOUT', 'PUNCH_OUT', 'STOP', 'END', 'MEAL_OUT', 'MEAL_START', 'LUNCH_OUT', 'LUNCH_START') THEN 'OUT'
                    ELSE NULL
                END AS direction_norm,
                CASE
                    WHEN p0 GLOB '[0-9]*' AND p0 GLOB '*[0-9]*' AND p0 NOT GLOB '*[^0-9.]*' AND (LENGTH(p0) - LENGTH(REPLACE(p0, '.', ''))) <= 1 AND LENGTH(p0) >= 9 THEN
                        CASE
                            WHEN CAST(p0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(p0 AS REAL) / 1000000.0 AS INTEGER)
                            WHEN CAST(p0 AS REAL) >= 100000000000.0 THEN CAST(CAST(p0 AS REAL) / 1000.0 AS INTEGER)
                            WHEN CAST(p0 AS REAL) >= 3500000000.0 AND CAST(p0 AS REAL) <= 4300000000.0 THEN CAST(CAST(p0 AS REAL) AS INTEGER) - 2082844800
                            ELSE CAST(CAST(p0 AS REAL) AS INTEGER)
                        END
                    ELSE CAST(STRFTIME('%s',
                        (
                            CASE
                                WHEN d_part GLOB '[0-9][0-9][0-9][0-9]-[0-9]*-[0-9]*' THEN
                                    SUBSTR(d_part, 1, 4) || '-' || SUBSTR('00' || SUBSTR(d_part, 6, INSTR(SUBSTR(d_part, 6), '-') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, 6), INSTR(SUBSTR(d_part, 6), '-') + 1), -2)
                                WHEN d_part GLOB '[0-9][0-9][0-9][0-9]/[0-9]*/[0-9]*' THEN
                                    SUBSTR(d_part, 1, 4) || '-' || SUBSTR('00' || SUBSTR(d_part, 6, INSTR(SUBSTR(d_part, 6), '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, 6), INSTR(SUBSTR(d_part, 6), '/') + 1), -2)
                                WHEN d_part GLOB '[0-9]*/[0-9]*/[0-9][0-9][0-9][0-9]' THEN
                                    CASE
                                        WHEN CAST(SUBSTR(d_part, 1, INSTR(d_part, '/') - 1) AS INTEGER) > 12
                                         AND CAST(SUBSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), '/') - 1) AS INTEGER) <= 12
                                            THEN SUBSTR(d_part, -4) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(d_part, 1, INSTR(d_part, '/') - 1), -2)
                                        ELSE SUBSTR(d_part, -4) || '-' || SUBSTR('00' || SUBSTR(d_part, 1, INSTR(d_part, '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), 1, INSTR(SUBSTR(d_part, INSTR(d_part, '/') + 1), '/') - 1), -2)
                                    END
                                ELSE d_part
                            END
                        ) || (
                            CASE
                                WHEN INSTR(t_part, ':') > 0 THEN
                                    'T' || SUBSTR('00' || CAST(
                                        CASE
                                            WHEN ampm = 'AM' AND CAST(SUBSTR(t_part, 1, INSTR(t_part, ':') - 1) AS INTEGER) = 12 THEN 0
                                            WHEN ampm = 'PM' AND CAST(SUBSTR(t_part, 1, INSTR(t_part, ':') - 1) AS INTEGER) BETWEEN 1 AND 11 THEN CAST(SUBSTR(t_part, 1, INSTR(t_part, ':') - 1) AS INTEGER) + 12
                                            ELSE CAST(SUBSTR(t_part, 1, INSTR(t_part, ':') - 1) AS INTEGER)
                                        END AS TEXT
                                    ), -2) || SUBSTR(t_part, INSTR(t_part, ':'))
                                ELSE ''
                            END
                        ) || p_tz
                    ) AS INTEGER)
                END AS punch_epoch,
                COALESCE(
                    CASE
                        WHEN ent0 GLOB '[0-9]*' AND ent0 GLOB '*[0-9]*' AND ent0 NOT GLOB '*[^0-9.]*' AND (LENGTH(ent0) - LENGTH(REPLACE(ent0, '.', ''))) <= 1 AND LENGTH(ent0) >= 9 THEN
                            CASE WHEN CAST(ent0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(ent0 AS REAL) / 1000000.0 AS INTEGER) WHEN CAST(ent0 AS REAL) >= 100000000000.0 THEN CAST(CAST(ent0 AS REAL) / 1000.0 AS INTEGER) ELSE CAST(CAST(ent0 AS REAL) AS INTEGER) END
                        ELSE CAST(STRFTIME('%s', CASE WHEN ent1 GLOB '*[+-][0-9][0-9]' THEN ent1 || ':00' WHEN ent1 GLOB '*[+-][0-9][0-9][0-9][0-9]' THEN SUBSTR(ent1, 1, LENGTH(ent1) - 2) || ':' || SUBSTR(ent1, -2) ELSE ent1 END) AS INTEGER)
                    END,
                    0
                ) AS entered_epoch,
                COALESCE(
                    CASE
                        WHEN l0 GLOB '[0-9]*' AND l0 GLOB '*[0-9]*' AND l0 NOT GLOB '*[^0-9.]*' AND (LENGTH(l0) - LENGTH(REPLACE(l0, '.', ''))) <= 1 AND LENGTH(l0) >= 9 THEN
                            CASE WHEN CAST(l0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000000.0 AS INTEGER) WHEN CAST(l0 AS REAL) >= 100000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000.0 AS INTEGER) ELSE CAST(CAST(l0 AS REAL) AS INTEGER) END
                        ELSE CAST(STRFTIME('%s', CASE WHEN l1 GLOB '*[+-][0-9][0-9]' THEN l1 || ':00' WHEN l1 GLOB '*[+-][0-9][0-9][0-9][0-9]' THEN SUBSTR(l1, 1, LENGTH(l1) - 2) || ':' || SUBSTR(l1, -2) ELSE l1 END) AS INTEGER)
                    END,
                    0
                ) AS loaded_epoch
            FROM stg
        )
        WHERE employee_id IS NOT NULL
          AND action_norm IS NOT NULL
          AND direction_norm IS NOT NULL
          AND punch_epoch BETWEEN 1577836800 AND 1893456000
    )
)
SELECT
    src.edit_id, src.employee_id, src.action_norm, src.direction_norm, src.punch_epoch, src.entered_epoch, src.batch_id, src.loaded_epoch
FROM deduped AS src
{% if is_incremental() %}
LEFT JOIN {{ this }} AS t
  ON t.edit_id = src.edit_id
{% endif %}
WHERE src.rn = 1
{% if is_incremental() %}
  AND (
      t.edit_id IS NULL
      OR src.loaded_epoch > t.loaded_epoch
      OR (src.loaded_epoch = t.loaded_epoch AND src.batch_id > t.batch_id)
  )
{% endif %}
;

-- task: staff_history
WITH clean_step AS (
    SELECT
        ROW_NUMBER() OVER () AS _m1,
        emp0, b0, pt0, l0,
        REPLACE(
            CASE
                WHEN hr0 LIKE '%/hr' THEN TRIM(SUBSTR(hr0, 1, LENGTH(hr0) - 3))
                WHEN hr0 LIKE '%/h' THEN TRIM(SUBSTR(hr0, 1, LENGTH(hr0) - 2))
                WHEN hr0 LIKE '%hr' THEN TRIM(SUBSTR(hr0, 1, LENGTH(hr0) - 2))
                WHEN hr0 LIKE '%usd' THEN TRIM(SUBSTR(hr0, 1, LENGTH(hr0) - 3))
                ELSE hr0
            END,
            ' ', ''
        ) AS hr1,
        CASE WHEN INSTR(REPLACE(rf0, 'T', ' '), ' ') > 0 THEN SUBSTR(REPLACE(rf0, 'T', ' '), 1, INSTR(REPLACE(rf0, 'T', ' '), ' ') - 1) ELSE rf0 END AS rf_d,
        CASE
            WHEN UPPER(l0) LIKE '% UTC' OR UPPER(l0) LIKE '% GMT' THEN TRIM(SUBSTR(l0, 1, LENGTH(l0) - 4)) || 'Z'
            WHEN l0 GLOB '[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]*' THEN REPLACE(SUBSTR(l0, 1, 10), '/', '-') || SUBSTR(l0, 11)
            ELSE l0
        END AS l1
    FROM (
        SELECT
            UPPER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(employee_id, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS emp0,
            UPPER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(badge, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS b0,
            LOWER(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(pay_type, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), ''))) AS pt0,
            LOWER(REPLACE(REPLACE(TRIM(REPLACE(REPLACE(REPLACE(COALESCE(hourly_rate, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')), '$', ''), ',', '')) AS hr0,
            TRIM(REPLACE(REPLACE(REPLACE(COALESCE(rate_from, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')) AS rf0,
            TRIM(REPLACE(REPLACE(REPLACE(COALESCE(_loaded_at, ''), CHAR(13), ''), CHAR(10), ''), CHAR(65279), '')) AS l0
        FROM staff
        WHERE LOWER(TRIM(COALESCE(employee_id, ''))) != 'employee_id'
    )
),
deduped AS (
    SELECT
        employee_id, badge_norm, pay_type, hourly_rate, rate_from_date, loaded_epoch,
        DATE(loaded_epoch, 'unixepoch') AS snap_date,
        ROW_NUMBER() OVER (
            PARTITION BY employee_id, loaded_epoch, rate_from_date
            ORDER BY CASE WHEN hourly_rate IS NOT NULL THEN 1 ELSE 0 END DESC, CASE WHEN badge_norm IS NOT NULL THEN 1 ELSE 0 END DESC, CASE WHEN pay_type IS NOT NULL THEN 1 ELSE 0 END DESC
        ) AS rn
    FROM (
        SELECT
            CASE
                WHEN emp0 IN ('', 'NULL', 'NONE', 'N/A', 'NA', '-') THEN NULL
                WHEN emp0 GLOB 'E[0-9]*' AND SUBSTR(emp0, 2) NOT GLOB '*[^0-9]*' AND LENGTH(emp0) > 1
                    THEN CASE WHEN LENGTH(SUBSTR(emp0, 2)) <= 6 THEN 'E' || SUBSTR('000000' || SUBSTR(emp0, 2), -6) ELSE 'E' || SUBSTR(emp0, 2) END
                WHEN emp0 GLOB 'E[-_ ][0-9]*' AND SUBSTR(emp0, 3) NOT GLOB '*[^0-9]*' AND LENGTH(emp0) > 2
                    THEN CASE WHEN LENGTH(SUBSTR(emp0, 3)) <= 6 THEN 'E' || SUBSTR('000000' || SUBSTR(emp0, 3), -6) ELSE 'E' || SUBSTR(emp0, 3) END
                WHEN emp0 GLOB '[0-9]*' AND emp0 NOT GLOB '*[^0-9]*' AND LENGTH(emp0) BETWEEN 1 AND 7
                    THEN CASE WHEN LENGTH(emp0) <= 6 THEN 'E' || SUBSTR('000000' || emp0, -6) ELSE 'E' || emp0 END
                ELSE emp0
            END AS employee_id,
            CASE
                WHEN b0 IN ('', 'NULL', 'NONE', 'N/A', 'NA', '-') THEN NULL
                WHEN REPLACE(REPLACE(b0, '-', ''), ' ', '') GLOB '[0-9]*' AND REPLACE(REPLACE(b0, '-', ''), ' ', '') NOT GLOB '*[^0-9]*'
                    THEN COALESCE(NULLIF(LTRIM(REPLACE(REPLACE(b0, '-', ''), ' ', ''), '0'), ''), '0')
                ELSE REPLACE(REPLACE(b0, '-', ''), ' ', '')
            END AS badge_norm,
            CASE
                WHEN pt0 IN ('hourly', 'hour', 'hr', 'h', 'non-exempt', 'non_exempt', 'nonexempt') THEN 'hourly'
                WHEN pt0 IN ('salaried', 'salary', 'sal', 's', 'exempt') THEN 'salaried'
                WHEN pt0 IN ('', 'null', 'none', 'n/a', 'na', '-') THEN NULL
                ELSE pt0
            END AS pay_type,
            CASE
                WHEN hr1 GLOB '*[0-9]*' AND hr1 NOT GLOB '*[^0-9.]*' AND (LENGTH(hr1) - LENGTH(REPLACE(hr1, '.', ''))) <= 1 AND CAST(hr1 AS REAL) > 0
                    THEN ROUND(CAST(hr1 AS REAL), 2)
                ELSE NULL
            END AS hourly_rate,
            COALESCE(
                CASE
                    WHEN rf_d GLOB '[0-9][0-9][0-9][0-9]-[0-9]*-[0-9]*' THEN
                        SUBSTR(rf_d, 1, 4) || '-' || SUBSTR('00' || SUBSTR(rf_d, 6, INSTR(SUBSTR(rf_d, 6), '-') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(rf_d, 6), INSTR(SUBSTR(rf_d, 6), '-') + 1), -2)
                    WHEN rf_d GLOB '[0-9][0-9][0-9][0-9]/[0-9]*/[0-9]*' THEN
                        SUBSTR(rf_d, 1, 4) || '-' || SUBSTR('00' || SUBSTR(rf_d, 6, INSTR(SUBSTR(rf_d, 6), '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(rf_d, 6), INSTR(SUBSTR(rf_d, 6), '/') + 1), -2)
                    WHEN rf_d GLOB '[0-9]*/[0-9]*/[0-9][0-9][0-9][0-9]' THEN
                        CASE
                            WHEN CAST(SUBSTR(rf_d, 1, INSTR(rf_d, '/') - 1) AS INTEGER) > 12
                             AND CAST(SUBSTR(SUBSTR(rf_d, INSTR(rf_d, '/') + 1), 1, INSTR(SUBSTR(rf_d, INSTR(rf_d, '/') + 1), '/') - 1) AS INTEGER) <= 12
                                THEN SUBSTR(rf_d, -4) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(rf_d, INSTR(rf_d, '/') + 1), 1, INSTR(SUBSTR(rf_d, INSTR(rf_d, '/') + 1), '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(rf_d, 1, INSTR(rf_d, '/') - 1), -2)
                            ELSE SUBSTR(rf_d, -4) || '-' || SUBSTR('00' || SUBSTR(rf_d, 1, INSTR(rf_d, '/') - 1), -2) || '-' || SUBSTR('00' || SUBSTR(SUBSTR(rf_d, INSTR(rf_d, '/') + 1), 1, INSTR(SUBSTR(rf_d, INSTR(rf_d, '/') + 1), '/') - 1), -2)
                        END
                    WHEN rf_d GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' THEN SUBSTR(rf_d, 1, 4) || '-' || SUBSTR(rf_d, 5, 2) || '-' || SUBSTR(rf_d, 7, 2)
                    ELSE NULL
                END,
                ''
            ) AS rate_from_date,
            CASE
                WHEN l0 GLOB '[0-9]*' AND l0 GLOB '*[0-9]*' AND l0 NOT GLOB '*[^0-9.]*' AND (LENGTH(l0) - LENGTH(REPLACE(l0, '.', ''))) <= 1 AND LENGTH(l0) >= 9 THEN
                    CASE
                        WHEN CAST(l0 AS REAL) >= 100000000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000000.0 AS INTEGER)
                        WHEN CAST(l0 AS REAL) >= 100000000000.0 THEN CAST(CAST(l0 AS REAL) / 1000.0 AS INTEGER)
                        WHEN CAST(l0 AS REAL) >= 3500000000.0 AND CAST(l0 AS REAL) <= 4300000000.0 THEN CAST(CAST(l0 AS REAL) AS INTEGER) - 2082844800
                        ELSE CAST(CAST(l0 AS REAL) AS INTEGER)
                    END
                ELSE CAST(STRFTIME('%s', CASE WHEN l1 GLOB '*[+-][0-9][0-9]' THEN l1 || ':00' WHEN l1 GLOB '*[+-][0-9][0-9][0-9][0-9]' THEN SUBSTR(l1, 1, LENGTH(l1) - 2) || ':' || SUBSTR(l1, -2) ELSE l1 END) AS INTEGER)
            END AS loaded_epoch
        FROM clean_step
    )
    WHERE employee_id IS NOT NULL
      AND loaded_epoch BETWEEN 1577836800 AND 1893456000
)
SELECT
    src.employee_id, src.badge_norm, src.pay_type, src.hourly_rate, src.rate_from_date, src.loaded_epoch, src.snap_date
FROM deduped AS src
{% if is_incremental() %}
LEFT JOIN {{ this }} AS t
  ON t.employee_id = src.employee_id
 AND t.loaded_epoch = src.loaded_epoch
 AND t.rate_from_date = src.rate_from_date
{% endif %}
WHERE src.rn = 1
{% if is_incremental() %}
  AND t.employee_id IS NULL
{% endif %}
;

-- task: timecards
WITH known_badges AS (
    SELECT DISTINCT badge_norm
    FROM staff_history
    WHERE badge_norm IS NOT NULL
),
badge_scd AS (
    SELECT
        badge_norm,
        employee_id,
        pay_type,
        CASE
            WHEN ver_rn = 1 THEN 0
            WHEN prev_snap_date IS NOT NULL AND snap_date > prev_snap_date THEN CAST(STRFTIME('%s', snap_date || 'T00:00:00Z') AS INTEGER)
            ELSE loaded_epoch
        END AS valid_from,
        CASE
            WHEN next_loaded_epoch IS NULL THEN 9999999999
            WHEN next_snap_date IS NOT NULL AND next_snap_date > snap_date THEN CAST(STRFTIME('%s', next_snap_date || 'T00:00:00Z') AS INTEGER)
            ELSE next_loaded_epoch
        END AS valid_to
    FROM (
        SELECT
            badge_norm, employee_id, pay_type, loaded_epoch, snap_date, prev_snap_date,
            ROW_NUMBER() OVER (PARTITION BY badge_norm ORDER BY loaded_epoch) AS ver_rn,
            LEAD(loaded_epoch) OVER (PARTITION BY badge_norm ORDER BY loaded_epoch) AS next_loaded_epoch,
            LEAD(snap_date) OVER (PARTITION BY badge_norm ORDER BY loaded_epoch) AS next_snap_date
        FROM (
            SELECT
                badge_norm, employee_id, pay_type, loaded_epoch, snap_date,
                LAG(employee_id) OVER (PARTITION BY badge_norm ORDER BY loaded_epoch) AS prev_emp,
                LAG(pay_type) OVER (PARTITION BY badge_norm ORDER BY loaded_epoch) AS prev_pay_type,
                LAG(snap_date) OVER (PARTITION BY badge_norm ORDER BY loaded_epoch) AS prev_snap_date
            FROM (
                SELECT
                    badge_norm,
                    employee_id,
                    COALESCE(pay_type, CASE WHEN hourly_rate IS NOT NULL THEN 'hourly' ELSE 'salaried' END) AS pay_type,
                    loaded_epoch,
                    snap_date,
                    ROW_NUMBER() OVER (PARTITION BY badge_norm, loaded_epoch ORDER BY employee_id DESC) AS rn
                FROM staff_history
                WHERE badge_norm IS NOT NULL
            )
            WHERE rn = 1
        )
        WHERE prev_emp IS NULL OR employee_id != prev_emp OR pay_type != prev_pay_type
    )
),
clock_stats AS (
    SELECT
        p.clock_id,
        SUM(p.is_explicit_hex) AS hex_hits,
        SUM(CASE WHEN kd.badge_norm IS NULL AND ks.badge_norm IS NOT NULL THEN 1 ELSE 0 END) AS suf6_only_hits
    FROM punches_history AS p
    LEFT JOIN known_badges AS kd ON kd.badge_norm = p.badge_dec
    LEFT JOIN known_badges AS ks ON ks.badge_norm = p.badge_suf6
    GROUP BY p.clock_id
),
clock_debounced AS (
    SELECT
        employee_id,
        punch_id,
        raw_dir,
        punched_at_epoch,
        CAST(punched_at_epoch / 60 AS INTEGER) AS punch_min
    FROM (
        SELECT
            b.employee_id,
            p.punch_id,
            p.raw_dir,
            p.punched_at_epoch,
            LAG(p.raw_dir) OVER (PARTITION BY b.employee_id ORDER BY p.punched_at_epoch, p.punch_id) AS prev_dir,
            LAG(p.punched_at_epoch) OVER (PARTITION BY b.employee_id ORDER BY p.punched_at_epoch, p.punch_id) AS prev_epoch
        FROM (
            SELECT
                p.punch_id,
                p.raw_dir,
                p.punched_at_epoch,
                CASE
                    WHEN p.is_explicit_hex = 1 OR COALESCE(cs.hex_hits, 0) >= 1 THEN p.badge_hex
                    WHEN kd.badge_norm IS NOT NULL THEN p.badge_dec
                    WHEN kh.badge_norm IS NOT NULL AND kd.badge_norm IS NULL THEN p.badge_hex
                    WHEN ks.badge_norm IS NOT NULL AND COALESCE(cs.suf6_only_hits, 0) >= 1 THEN p.badge_suf6
                    ELSE p.badge_dec
                END AS badge_resolved
            FROM punches_history AS p
            LEFT JOIN clock_stats AS cs ON cs.clock_id = p.clock_id
            LEFT JOIN known_badges AS kd ON kd.badge_norm = p.badge_dec
            LEFT JOIN known_badges AS kh ON kh.badge_norm = p.badge_hex
            LEFT JOIN known_badges AS ks ON ks.badge_norm = p.badge_suf6
        ) AS p
        JOIN badge_scd AS b
          ON b.badge_norm = p.badge_resolved
         AND p.punched_at_epoch >= b.valid_from
         AND p.punched_at_epoch < b.valid_to
        WHERE b.pay_type = 'hourly'
    )
    WHERE prev_dir IS NULL
       OR prev_dir != raw_dir
       OR (punched_at_epoch - prev_epoch) > 180
),
edits_latest AS (
    SELECT
        e.employee_id,
        e.action_norm,
        e.direction_norm,
        e.punch_epoch,
        CAST(e.punch_epoch / 60 AS INTEGER) AS punch_min,
        e.edit_id,
        ROW_NUMBER() OVER (
            PARTITION BY e.employee_id, e.direction_norm, CAST(e.punch_epoch / 60 AS INTEGER)
            ORDER BY e.entered_epoch DESC, e.loaded_epoch DESC, e.edit_id DESC
        ) AS rn
    FROM timecard_edits_history AS e
    JOIN (
        SELECT DISTINCT employee_id
        FROM staff_history
        WHERE COALESCE(pay_type, CASE WHEN hourly_rate IS NOT NULL THEN 'hourly' ELSE 'salaried' END) = 'hourly'
    ) AS h
      ON h.employee_id = e.employee_id
),
resolved_events AS (
    SELECT
        t.employee_id,
        t.punch_epoch,
        t.punch_min,
        t.event_id,
        CASE
            WHEN t.raw_dir IN ('IN', 'OUT') THEN t.raw_dir
            WHEN t.raw_dir = 'MEAL' THEN
                CASE
                    WHEN t.anchor_dir = 'IN' THEN CASE WHEN ((t.grp_rn - 1) % 2) = 1 THEN 'OUT' ELSE 'IN' END
                    WHEN t.anchor_dir = 'OUT' THEN
                        CASE
                            WHEN (t.first_toggle_epoch - t.anchor_epoch) <= 10800 THEN CASE WHEN ((t.grp_rn - 1) % 2) = 1 THEN 'IN' ELSE 'OUT' END
                            ELSE CASE WHEN ((t.grp_rn - 1) % 2) = 1 THEN 'OUT' ELSE 'IN' END
                        END
                    ELSE CASE WHEN (t.grp_rn % 2) = 1 THEN 'OUT' ELSE 'IN' END
                END
            ELSE
                CASE
                    WHEN t.anchor_dir = 'IN' THEN CASE WHEN ((t.grp_rn - 1) % 2) = 1 THEN 'OUT' ELSE 'IN' END
                    WHEN t.anchor_dir = 'OUT' THEN CASE WHEN ((t.grp_rn - 1) % 2) = 1 THEN 'IN' ELSE 'OUT' END
                    ELSE CASE WHEN (t.grp_rn % 2) = 1 THEN 'IN' ELSE 'OUT' END
                END
        END AS dir,
        CASE WHEN t.raw_dir NOT IN ('IN', 'OUT') THEN 1 ELSE 0 END AS was_toggle
    FROM (
        SELECT
            employee_id, raw_dir, punch_epoch, punch_min, event_id, grp,
            MAX(CASE WHEN raw_dir IN ('IN', 'OUT') THEN raw_dir END) OVER (PARTITION BY employee_id, grp) AS anchor_dir,
            MAX(CASE WHEN raw_dir IN ('IN', 'OUT') THEN punch_epoch END) OVER (PARTITION BY employee_id, grp) AS anchor_epoch,
            MIN(CASE WHEN raw_dir NOT IN ('IN', 'OUT') THEN punch_epoch END) OVER (PARTITION BY employee_id, grp) AS first_toggle_epoch,
            ROW_NUMBER() OVER (PARTITION BY employee_id, grp ORDER BY punch_epoch ASC, CASE WHEN raw_dir = 'OUT' THEN 0 ELSE 1 END ASC, event_id ASC) AS grp_rn
        FROM (
            SELECT
                employee_id, raw_dir, punch_epoch, punch_min, event_id,
                SUM(CASE WHEN raw_dir IN ('IN', 'OUT') THEN 1 ELSE 0 END) OVER (
                    PARTITION BY employee_id
                    ORDER BY punch_epoch ASC, CASE WHEN raw_dir = 'OUT' THEN 0 ELSE 1 END ASC, event_id ASC
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS grp
            FROM (
                SELECT
                    employee_id, raw_dir, punch_epoch, punch_min, event_id,
                    ROW_NUMBER() OVER (PARTITION BY employee_id, raw_dir, punch_min ORDER BY is_add ASC, punch_epoch ASC, event_id ASC) AS dup_rn
                FROM (
                    SELECT c.employee_id, c.raw_dir, c.punched_at_epoch AS punch_epoch, c.punch_min, c.punch_id AS event_id, 0 AS is_add
                    FROM clock_debounced AS c
                    LEFT JOIN edits_latest AS d
                      ON d.rn = 1 AND d.action_norm = 'delete'
                     AND d.employee_id = c.employee_id AND d.direction_norm = c.raw_dir AND d.punch_min = c.punch_min
                    WHERE d.employee_id IS NULL
                    UNION ALL
                    SELECT a.employee_id, a.direction_norm AS raw_dir, a.punch_epoch, a.punch_min, a.edit_id AS event_id, 1 AS is_add
                    FROM edits_latest AS a
                    WHERE a.rn = 1 AND a.action_norm = 'add'
                )
            )
            WHERE dup_rn = 1
        )
    ) AS t
),
paired_stream AS (
    SELECT
        employee_id,
        punch_epoch,
        dir,
        event_id,
        LAG(dir) OVER (PARTITION BY employee_id ORDER BY punch_epoch ASC, CASE WHEN dir = 'OUT' THEN 0 ELSE 1 END ASC, event_id ASC) AS prev_dir,
        LAG(punch_epoch) OVER (PARTITION BY employee_id ORDER BY punch_epoch ASC, CASE WHEN dir = 'OUT' THEN 0 ELSE 1 END ASC, event_id ASC) AS prev_epoch,
        LEAD(dir) OVER (PARTITION BY employee_id ORDER BY punch_epoch ASC, CASE WHEN dir = 'OUT' THEN 0 ELSE 1 END ASC, event_id ASC) AS next_dir
    FROM (
        SELECT employee_id, punch_epoch, dir, event_id
        FROM (
            SELECT
                r.employee_id, r.punch_epoch, r.dir, r.event_id,
                LAG(r.dir) OVER (PARTITION BY r.employee_id ORDER BY r.punch_epoch ASC, CASE WHEN r.dir = 'OUT' THEN 0 ELSE 1 END ASC, r.event_id ASC) AS prev_dir_check,
                LAG(r.punch_epoch) OVER (PARTITION BY r.employee_id ORDER BY r.punch_epoch ASC, CASE WHEN r.dir = 'OUT' THEN 0 ELSE 1 END ASC, r.event_id ASC) AS prev_ep_check
            FROM resolved_events AS r
            LEFT JOIN edits_latest AS d
              ON r.was_toggle = 1 AND d.rn = 1 AND d.action_norm = 'delete'
             AND d.employee_id = r.employee_id AND d.direction_norm = r.dir AND d.punch_min = r.punch_min
            WHERE d.employee_id IS NULL
        )
        WHERE prev_dir_check IS NULL
           OR prev_dir_check != dir
           OR (punch_epoch - prev_ep_check) > 180
    )
),
weekly_shifts AS (
    SELECT
        employee_id,
        week_start,
        COUNT(DISTINCT CASE WHEN shift_paid_s > 0 THEN shift_day END) AS days_worked,
        SUM(shift_paid_s) AS total_paid_s
    FROM (
        SELECT
            employee_id,
            shift_id,
            DATE(MIN(in_epoch), 'unixepoch') AS shift_day,
            DATE(DATE(MIN(in_epoch), 'unixepoch'), '-' || STRFTIME('%w', DATE(MIN(in_epoch), 'unixepoch')) || ' days') AS week_start,
            SUM(paid_s) AS shift_paid_s
        FROM (
            SELECT
                employee_id, in_epoch, out_epoch, paid_s,
                SUM(CASE WHEN prev_out_epoch IS NULL OR (in_epoch - prev_out_epoch) > 10800 THEN 1 ELSE 0 END) OVER (
                    PARTITION BY employee_id ORDER BY in_epoch ASC, out_epoch ASC ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS shift_id
            FROM (
                SELECT
                    employee_id,
                    prev_epoch AS in_epoch,
                    punch_epoch AS out_epoch,
                    punch_epoch - prev_epoch AS paid_s,
                    LAG(punch_epoch) OVER (PARTITION BY employee_id ORDER BY prev_epoch ASC, punch_epoch ASC) AS prev_out_epoch
                FROM paired_stream
                WHERE dir = 'OUT' AND prev_dir = 'IN' AND punch_epoch >= prev_epoch
            )
        )
        GROUP BY employee_id, shift_id
    )
    WHERE week_start IN ('2026-11-15', '2026-11-22', '2026-11-29', '2026-12-06')
    GROUP BY employee_id, week_start
),
weekly_unpaired AS (
    SELECT
        employee_id,
        DATE(DATE(punch_epoch, 'unixepoch'), '-' || STRFTIME('%w', DATE(punch_epoch, 'unixepoch')) || ' days') AS week_start,
        COUNT(*) AS unpaired_punches
    FROM paired_stream
    WHERE (dir = 'IN' AND COALESCE(next_dir, '') != 'OUT')
       OR (dir = 'OUT' AND COALESCE(prev_dir, '') != 'IN')
    GROUP BY employee_id, DATE(DATE(punch_epoch, 'unixepoch'), '-' || STRFTIME('%w', DATE(punch_epoch, 'unixepoch')) || ' days')
    HAVING week_start IN ('2026-11-15', '2026-11-22', '2026-11-29', '2026-12-06')
),
emp_weeks AS (
    SELECT employee_id, week_start FROM weekly_shifts WHERE total_paid_s > 0
    UNION
    SELECT employee_id, week_start FROM weekly_unpaired
),
emp_week_rates AS (
    SELECT
        ew.employee_id,
        ew.week_start,
        rv.hourly_rate,
        ROW_NUMBER() OVER (
            PARTITION BY ew.employee_id, ew.week_start
            ORDER BY
                CASE WHEN rv.rate_from_date <= ew.week_start THEN 0 ELSE 1 END ASC,
                CASE WHEN rv.rate_from_date <= ew.week_start THEN rv.rate_from_date END DESC,
                CASE WHEN rv.rate_from_date > ew.week_start THEN rv.rate_from_date END ASC,
                rv.loaded_epoch DESC
        ) AS rate_rn
    FROM emp_weeks AS ew
    JOIN (
        SELECT
            employee_id, rate_from_date, hourly_rate, loaded_epoch,
            ROW_NUMBER() OVER (PARTITION BY employee_id, rate_from_date ORDER BY loaded_epoch DESC) AS rn
        FROM staff_history
        WHERE hourly_rate IS NOT NULL
    ) AS rv
      ON rv.employee_id = ew.employee_id
     AND rv.rn = 1
)
SELECT
    ew.employee_id AS employee_id,
    ew.week_start AS week_start,
    CAST(COALESCE(ws.days_worked, 0) AS INTEGER) AS days_worked,
    ROUND(COALESCE(ws.total_paid_s, 0) / 3600.0, 2) AS hours_worked,
    ROUND(CASE WHEN COALESCE(ws.total_paid_s, 0) > 144000 THEN (COALESCE(ws.total_paid_s, 0) - 144000) / 3600.0 ELSE 0.0 END, 2) AS overtime_hours,
    CAST(COALESCE(wu.unpaired_punches, 0) AS INTEGER) AS unpaired_punches,
    ROUND(ewr.hourly_rate, 2) AS hourly_rate
FROM emp_weeks AS ew
LEFT JOIN weekly_shifts AS ws
  ON ws.employee_id = ew.employee_id AND ws.week_start = ew.week_start
LEFT JOIN weekly_unpaired AS wu
  ON wu.employee_id = ew.employee_id AND wu.week_start = ew.week_start
JOIN emp_week_rates AS ewr
  ON ewr.employee_id = ew.employee_id AND ewr.week_start = ew.week_start AND ewr.rate_rn = 1
ORDER BY ew.week_start, ew.employee_id;
