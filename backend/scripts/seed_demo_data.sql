-- ============================================================================
-- seed_demo_data.sql
--
-- Sample "industrial plant" dataset for demoing Inquire's NL2SQL chat.
-- This is NOT the platform's own metadata database (users/roles/connections)
-- -- it's a separate target database meant to be added as a Connection in
-- the app, so demo questions like "which machines are due for maintenance"
-- or "what's our defect rate this month" have real data to run against.
--
-- Usage:
--   1. Create (or pick) a throwaway Postgres database, e.g.:
--        createdb inquire_demo
--   2. Load this file into it:
--        psql "postgresql://user:password@host:5432/inquire_demo" -f seed_demo_data.sql
--   3. In Inquire, add a new Connection pointing at that database, then
--      start asking questions about machines, production, quality, and
--      inventory.
--
-- Safe to re-run: every table is dropped and recreated from scratch.
-- ============================================================================

DROP TABLE IF EXISTS quality_inspections CASCADE;
DROP TABLE IF EXISTS sensor_readings CASCADE;
DROP TABLE IF EXISTS maintenance_logs CASCADE;
DROP TABLE IF EXISTS production_orders CASCADE;
DROP TABLE IF EXISTS inventory_parts CASCADE;
DROP TABLE IF EXISTS operators CASCADE;
DROP TABLE IF EXISTS machines CASCADE;

-- ----------------------------------------------------------------------------
-- Reference / master data
-- ----------------------------------------------------------------------------

CREATE TABLE machines (
    id SERIAL PRIMARY KEY,
    machine_code VARCHAR(20) UNIQUE NOT NULL,
    name VARCHAR(100) NOT NULL,
    machine_type VARCHAR(50) NOT NULL,
    location VARCHAR(50) NOT NULL,
    manufacturer VARCHAR(100) NOT NULL,
    installed_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('active', 'maintenance', 'retired')),
    last_maintenance_date DATE
);

CREATE TABLE operators (
    id SERIAL PRIMARY KEY,
    employee_code VARCHAR(20) UNIQUE NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    shift VARCHAR(20) NOT NULL CHECK (shift IN ('Morning', 'Afternoon', 'Night')),
    hire_date DATE NOT NULL,
    certification_level VARCHAR(20) NOT NULL CHECK (certification_level IN ('Trainee', 'Certified', 'Senior', 'Lead'))
);

CREATE TABLE inventory_parts (
    id SERIAL PRIMARY KEY,
    part_number VARCHAR(20) UNIQUE NOT NULL,
    part_name VARCHAR(100) NOT NULL,
    category VARCHAR(50) NOT NULL,
    quantity_on_hand INTEGER NOT NULL,
    reorder_threshold INTEGER NOT NULL,
    unit_cost NUMERIC(10, 2) NOT NULL,
    supplier VARCHAR(100) NOT NULL
);

-- ----------------------------------------------------------------------------
-- Transactional data
-- ----------------------------------------------------------------------------

CREATE TABLE production_orders (
    id SERIAL PRIMARY KEY,
    order_number VARCHAR(20) UNIQUE NOT NULL,
    machine_id INTEGER REFERENCES machines(id),
    operator_id INTEGER REFERENCES operators(id),
    product_name VARCHAR(100) NOT NULL,
    quantity_ordered INTEGER NOT NULL,
    quantity_produced INTEGER NOT NULL,
    quantity_defective INTEGER NOT NULL,
    status VARCHAR(20) NOT NULL CHECK (status IN ('scheduled', 'in_progress', 'completed', 'cancelled')),
    start_time TIMESTAMP NOT NULL,
    end_time TIMESTAMP
);

CREATE TABLE maintenance_logs (
    id SERIAL PRIMARY KEY,
    machine_id INTEGER REFERENCES machines(id),
    maintenance_type VARCHAR(20) NOT NULL CHECK (maintenance_type IN ('preventive', 'corrective', 'emergency')),
    performed_by VARCHAR(100) NOT NULL,
    description TEXT,
    cost NUMERIC(10, 2) NOT NULL,
    downtime_minutes INTEGER NOT NULL,
    started_at TIMESTAMP NOT NULL,
    completed_at TIMESTAMP
);

CREATE TABLE quality_inspections (
    id SERIAL PRIMARY KEY,
    production_order_id INTEGER REFERENCES production_orders(id),
    inspector_id INTEGER REFERENCES operators(id),
    inspection_date TIMESTAMP NOT NULL,
    result VARCHAR(20) NOT NULL CHECK (result IN ('pass', 'fail', 'rework')),
    defect_type VARCHAR(50),
    notes TEXT
);

CREATE TABLE sensor_readings (
    id SERIAL PRIMARY KEY,
    machine_id INTEGER REFERENCES machines(id),
    reading_time TIMESTAMP NOT NULL,
    temperature_c NUMERIC(5, 2) NOT NULL,
    vibration_mm_s NUMERIC(5, 2) NOT NULL,
    pressure_bar NUMERIC(5, 2) NOT NULL,
    rpm INTEGER NOT NULL
);

-- ----------------------------------------------------------------------------
-- Master data rows (explicit, curated -- IDs assigned 1..N by SERIAL)
-- ----------------------------------------------------------------------------

INSERT INTO machines (machine_code, name, machine_type, location, manufacturer, installed_date, status, last_maintenance_date) VALUES
('CNC-01', 'CNC Lathe Alpha',        'CNC Lathe',           'Bay 1', 'Haas Automation', '2019-03-12', 'active',      '2026-06-02'),
('CNC-02', 'CNC Lathe Beta',         'CNC Lathe',           'Bay 1', 'Haas Automation', '2019-03-12', 'active',      '2026-05-18'),
('CNC-03', 'CNC Mill Gamma',         'CNC Mill',            'Bay 1', 'DMG Mori',        '2020-07-01', 'maintenance', '2026-07-20'),
('INJ-01', 'Injection Press 1',      'Injection Molder',    'Bay 2', 'Engel',           '2018-11-05', 'active',      '2026-06-28'),
('INJ-02', 'Injection Press 2',      'Injection Molder',    'Bay 2', 'Engel',           '2021-02-14', 'active',      '2026-07-10'),
('WELD-01','Weld Robot Cell 1',      'Welding Robot',       'Bay 3', 'ABB',             '2020-01-20', 'active',      '2026-07-01'),
('WELD-02','Weld Robot Cell 2',      'Welding Robot',       'Bay 3', 'ABB',             '2022-05-09', 'active',      '2026-06-15'),
('PRESS-01','Hydraulic Press A',     'Hydraulic Press',     'Bay 4', 'Schuler',         '2017-09-30', 'maintenance', '2026-07-25'),
('PRESS-02','Hydraulic Press B',     'Hydraulic Press',     'Bay 4', 'Schuler',         '2017-09-30', 'active',      '2026-05-30'),
('CONV-01', 'Conveyor Line 1',       'Conveyor System',     'Bay 5', 'Dematic',         '2016-04-18', 'active',      '2026-04-22'),
('CONV-02', 'Conveyor Line 2',       'Conveyor System',     'Bay 5', 'Dematic',         '2016-04-18', 'retired',     '2025-11-01'),
('PACK-01', 'Packaging Line 1',      'Packaging Machine',   'Bay 6', 'Bosch Packaging', '2021-08-11', 'active',      '2026-07-15'),
('PACK-02', 'Packaging Line 2',      'Packaging Machine',   'Bay 6', 'Bosch Packaging', '2023-01-25', 'active',      '2026-06-05'),
('CNC-04',  'CNC Mill Delta',        'CNC Mill',            'Bay 1', 'DMG Mori',        '2022-10-02', 'active',      '2026-07-12'),
('WELD-03', 'Weld Robot Cell 3',     'Welding Robot',       'Bay 3', 'Fanuc',           '2023-06-19', 'active',      '2026-07-22');

INSERT INTO operators (employee_code, full_name, shift, hire_date, certification_level) VALUES
('EMP-1001', 'Maria Gonzalez',  'Morning',   '2015-06-01', 'Lead'),
('EMP-1002', 'James Whitfield', 'Morning',   '2017-09-15', 'Senior'),
('EMP-1003', 'Aisha Bello',     'Morning',   '2020-02-10', 'Certified'),
('EMP-1004', 'Daniel Kim',      'Afternoon', '2016-11-20', 'Senior'),
('EMP-1005', 'Priya Patel',     'Afternoon', '2019-05-05', 'Certified'),
('EMP-1006', 'Marcus Alden',    'Afternoon', '2022-03-14', 'Trainee'),
('EMP-1007', 'Sofia Rinaldi',   'Night',     '2018-07-22', 'Senior'),
('EMP-1008', 'Tomasz Nowak',    'Night',     '2021-01-11', 'Certified'),
('EMP-1009', 'Grace Okafor',    'Night',     '2023-08-30', 'Trainee'),
('EMP-1010', 'Liam O''Connor',  'Morning',   '2014-04-02', 'Lead'),
('EMP-1011', 'Wei Zhang',       'Afternoon', '2020-10-19', 'Certified'),
('EMP-1012', 'Elena Petrova',   'Night',     '2019-12-01', 'Senior');

INSERT INTO inventory_parts (part_number, part_name, category, quantity_on_hand, reorder_threshold, unit_cost, supplier) VALUES
('PT-2001', 'Ball Bearing 6205',        'Bearings',    420,  100, 3.25,   'SKF'),
('PT-2002', 'Ball Bearing 6305',        'Bearings',     85,  100, 4.10,   'SKF'),
('PT-2003', 'Drive Belt A42',           'Belts',       150,   50, 12.50,  'Gates Industrial'),
('PT-2004', 'Hydraulic Seal Kit HS-9',  'Seals',        30,   40, 28.75,  'Parker Hannifin'),
('PT-2005', 'Servo Motor 2.2kW',        'Motors',       12,   10, 340.00, 'Siemens'),
('PT-2006', 'Proximity Sensor PS-100',  'Sensors',      64,   20, 22.00,  'Omron'),
('PT-2007', 'Lubricant Oil ISO 68 (L)', 'Consumables', 220,  100, 6.40,   'Mobil Industrial'),
('PT-2008', 'Welding Wire ER70S-6 (kg)','Consumables', 340,  150, 3.80,   'Lincoln Electric'),
('PT-2009', 'Hydraulic Hose 3/4in (m)', 'Hoses',        75,   50, 9.20,   'Parker Hannifin'),
('PT-2010', 'Pneumatic Valve PV-22',    'Valves',       18,   25, 45.60,  'Festo'),
('PT-2011', 'Injection Nozzle Tip N-5', 'Tooling',       9,   15, 62.00,  'Engel'),
('PT-2012', 'CNC Insert Carbide C-14',  'Tooling',      140,   80, 8.90,  'Sandvik Coromant'),
('PT-2013', 'Conveyor Roller CR-30',    'Conveyor',      22,   20, 17.30, 'Dematic'),
('PT-2014', 'Packaging Film Roll (m)',  'Consumables',  410,  200, 1.15,  'Sealed Air'),
('PT-2015', 'Control Relay CR-8A',      'Electrical',    55,   30, 11.75, 'Schneider Electric'),
('PT-2016', 'Fuse 10A Fast-Blow',       'Electrical',   300,  150, 0.45,  'Littelfuse'),
('PT-2017', 'Vibration Damper VD-6',    'Mechanical',    14,   15, 33.20, 'Lord Corporation'),
('PT-2018', 'Pressure Gauge PG-0-10',   'Instrumentation', 26, 20, 19.90, 'WIKA'),
('PT-2019', 'Thermocouple Type K',      'Instrumentation', 40, 25, 14.60, 'Omega Engineering'),
('PT-2020', 'Gasket Set GS-14',         'Seals',         33,   30, 7.85,  'Parker Hannifin');

-- ----------------------------------------------------------------------------
-- Production orders -- 80 rows spanning the last ~90 days across all machines
-- ----------------------------------------------------------------------------

WITH order_base AS (
    SELECT
        s,
        'PO-' || LPAD(s::text, 5, '0') AS order_number,
        1 + floor(random() * 15)::int AS machine_id,
        1 + floor(random() * 12)::int AS operator_id,
        (ARRAY[
            'Steel Bracket A12', 'Aluminum Housing X3', 'Gear Assembly G7', 'Valve Body V9',
            'Circuit Enclosure E4', 'Bearing Sleeve B2', 'Pump Casing P6', 'Motor Frame M1',
            'Chassis Rail R5', 'Sensor Mount S3'
        ])[1 + floor(random() * 10)::int] AS product_name,
        (50 + floor(random() * 450))::int AS quantity_ordered,
        (ARRAY['scheduled', 'in_progress', 'completed', 'completed', 'completed', 'completed', 'cancelled'])
            [1 + floor(random() * 7)::int] AS status,
        (NOW() - (INTERVAL '1 day' * floor(random() * 90)) - (INTERVAL '1 hour' * floor(random() * 24))) AS start_time
    FROM generate_series(1, 80) AS s
),
order_with_qty AS (
    SELECT
        *,
        CASE
            WHEN status = 'scheduled' THEN 0
            WHEN status = 'cancelled' THEN floor(quantity_ordered * random() * 0.3)::int
            WHEN status = 'in_progress' THEN floor(quantity_ordered * (0.3 + random() * 0.5))::int
            ELSE floor(quantity_ordered * (0.85 + random() * 0.15))::int
        END AS quantity_produced
    FROM order_base
)
INSERT INTO production_orders (
    order_number, machine_id, operator_id, product_name,
    quantity_ordered, quantity_produced, quantity_defective, status, start_time, end_time
)
SELECT
    order_number,
    machine_id,
    operator_id,
    product_name,
    quantity_ordered,
    quantity_produced,
    floor(quantity_produced * random() * 0.06)::int AS quantity_defective,
    status,
    start_time,
    CASE
        WHEN status IN ('completed', 'cancelled')
            THEN start_time + (INTERVAL '1 hour' * (2 + floor(random() * 10)))
        ELSE NULL
    END AS end_time
FROM order_with_qty;

-- ----------------------------------------------------------------------------
-- Maintenance logs -- 30 rows across all machines
-- ----------------------------------------------------------------------------

WITH log_base AS (
    SELECT
        s,
        1 + floor(random() * 15)::int AS machine_id,
        (ARRAY['preventive', 'preventive', 'corrective', 'corrective', 'emergency'])
            [1 + floor(random() * 5)::int] AS maintenance_type,
        (ARRAY['Maria Gonzalez', 'External Contractor - FixIt Industrial', 'James Whitfield', 'Daniel Kim', 'External Contractor - PlantCare Services'])
            [1 + floor(random() * 5)::int] AS performed_by,
        (NOW() - (INTERVAL '1 day' * floor(random() * 120))) AS started_at
    FROM generate_series(1, 30) AS s
)
INSERT INTO maintenance_logs (machine_id, maintenance_type, performed_by, description, cost, downtime_minutes, started_at, completed_at)
SELECT
    machine_id,
    maintenance_type,
    performed_by,
    CASE maintenance_type
        WHEN 'preventive' THEN 'Scheduled preventive maintenance: lubrication, belt tension check, calibration.'
        WHEN 'corrective' THEN 'Corrective repair following abnormal vibration/noise reported by operator.'
        ELSE 'Emergency shutdown and repair following unplanned failure.'
    END AS description,
    CASE maintenance_type
        WHEN 'preventive' THEN round((80 + random() * 200)::numeric, 2)
        WHEN 'corrective' THEN round((200 + random() * 800)::numeric, 2)
        ELSE round((500 + random() * 2500)::numeric, 2)
    END AS cost,
    CASE maintenance_type
        WHEN 'preventive' THEN (30 + floor(random() * 60))::int
        WHEN 'corrective' THEN (60 + floor(random() * 180))::int
        ELSE (120 + floor(random() * 480))::int
    END AS downtime_minutes,
    started_at,
    started_at + (INTERVAL '1 hour' * (1 + floor(random() * 8)))
FROM log_base;

-- ----------------------------------------------------------------------------
-- Quality inspections -- 100 rows, mostly tied to completed production orders
-- ----------------------------------------------------------------------------

WITH inspection_base AS (
    SELECT
        s,
        1 + floor(random() * 80)::int AS production_order_id,
        1 + floor(random() * 12)::int AS inspector_id,
        (NOW() - (INTERVAL '1 day' * floor(random() * 90))) AS inspection_date,
        (ARRAY['pass', 'pass', 'pass', 'pass', 'rework', 'fail'])
            [1 + floor(random() * 6)::int] AS result
    FROM generate_series(1, 100) AS s
)
INSERT INTO quality_inspections (production_order_id, inspector_id, inspection_date, result, defect_type, notes)
SELECT
    production_order_id,
    inspector_id,
    inspection_date,
    result,
    CASE
        WHEN result = 'pass' THEN NULL
        ELSE (ARRAY['Dimensional out of tolerance', 'Surface finish defect', 'Material porosity', 'Misalignment', 'Contamination'])
            [1 + floor(random() * 5)::int]
    END AS defect_type,
    CASE
        WHEN result = 'pass' THEN 'Meets spec, released to next stage.'
        WHEN result = 'rework' THEN 'Sent back for rework, minor deviation.'
        ELSE 'Rejected, quarantined for review.'
    END AS notes
FROM inspection_base;

-- ----------------------------------------------------------------------------
-- Sensor readings -- 200 recent telemetry rows across all machines
-- ----------------------------------------------------------------------------

INSERT INTO sensor_readings (machine_id, reading_time, temperature_c, vibration_mm_s, pressure_bar, rpm)
SELECT
    1 + floor(random() * 15)::int AS machine_id,
    NOW() - (INTERVAL '1 hour' * floor(random() * 168)) AS reading_time,
    round((45 + random() * 40)::numeric, 2) AS temperature_c,
    round((0.5 + random() * 4.5)::numeric, 2) AS vibration_mm_s,
    round((2 + random() * 8)::numeric, 2) AS pressure_bar,
    (800 + floor(random() * 2400))::int AS rpm
FROM generate_series(1, 200);

-- ----------------------------------------------------------------------------
-- Done. Quick sanity check:
-- ----------------------------------------------------------------------------
-- SELECT 'machines' AS table_name, count(*) FROM machines
-- UNION ALL SELECT 'operators', count(*) FROM operators
-- UNION ALL SELECT 'inventory_parts', count(*) FROM inventory_parts
-- UNION ALL SELECT 'production_orders', count(*) FROM production_orders
-- UNION ALL SELECT 'maintenance_logs', count(*) FROM maintenance_logs
-- UNION ALL SELECT 'quality_inspections', count(*) FROM quality_inspections
-- UNION ALL SELECT 'sensor_readings', count(*) FROM sensor_readings;
