-- ============================================================================
-- seed_demo_data_mysql.sql
--
-- MySQL version of the demo "industrial plant" dataset (see
-- seed_demo_data.sql for the Postgres original). Requires MySQL 8.0+
-- (uses recursive CTEs).
--
-- Usage:
--   mysql -u <user> -p Inquire < seed_demo_data_mysql.sql
-- ============================================================================

SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS quality_inspections;
DROP TABLE IF EXISTS sensor_readings;
DROP TABLE IF EXISTS maintenance_logs;
DROP TABLE IF EXISTS production_orders;
DROP TABLE IF EXISTS inventory_parts;
DROP TABLE IF EXISTS operators;
DROP TABLE IF EXISTS machines;

SET FOREIGN_KEY_CHECKS = 1;

-- ----------------------------------------------------------------------------
-- Reference / master data
-- ----------------------------------------------------------------------------

CREATE TABLE machines (
    id INT AUTO_INCREMENT PRIMARY KEY,
    machine_code VARCHAR(20) UNIQUE NOT NULL,
    name VARCHAR(100) NOT NULL,
    machine_type VARCHAR(50) NOT NULL,
    location VARCHAR(50) NOT NULL,
    manufacturer VARCHAR(100) NOT NULL,
    installed_date DATE NOT NULL,
    status ENUM('active', 'maintenance', 'retired') NOT NULL,
    last_maintenance_date DATE
);

CREATE TABLE operators (
    id INT AUTO_INCREMENT PRIMARY KEY,
    employee_code VARCHAR(20) UNIQUE NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    shift ENUM('Morning', 'Afternoon', 'Night') NOT NULL,
    hire_date DATE NOT NULL,
    certification_level ENUM('Trainee', 'Certified', 'Senior', 'Lead') NOT NULL
);

CREATE TABLE inventory_parts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    part_number VARCHAR(20) UNIQUE NOT NULL,
    part_name VARCHAR(100) NOT NULL,
    category VARCHAR(50) NOT NULL,
    quantity_on_hand INT NOT NULL,
    reorder_threshold INT NOT NULL,
    unit_cost DECIMAL(10, 2) NOT NULL,
    supplier VARCHAR(100) NOT NULL
);

-- ----------------------------------------------------------------------------
-- Transactional data
-- ----------------------------------------------------------------------------

CREATE TABLE production_orders (
    id INT AUTO_INCREMENT PRIMARY KEY,
    order_number VARCHAR(20) UNIQUE NOT NULL,
    machine_id INT,
    operator_id INT,
    product_name VARCHAR(100) NOT NULL,
    quantity_ordered INT NOT NULL,
    quantity_produced INT NOT NULL,
    quantity_defective INT NOT NULL,
    status ENUM('scheduled', 'in_progress', 'completed', 'cancelled') NOT NULL,
    start_time DATETIME NOT NULL,
    end_time DATETIME,
    FOREIGN KEY (machine_id) REFERENCES machines(id),
    FOREIGN KEY (operator_id) REFERENCES operators(id)
);

CREATE TABLE maintenance_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    machine_id INT,
    maintenance_type ENUM('preventive', 'corrective', 'emergency') NOT NULL,
    performed_by VARCHAR(100) NOT NULL,
    description TEXT,
    cost DECIMAL(10, 2) NOT NULL,
    downtime_minutes INT NOT NULL,
    started_at DATETIME NOT NULL,
    completed_at DATETIME,
    FOREIGN KEY (machine_id) REFERENCES machines(id)
);

CREATE TABLE quality_inspections (
    id INT AUTO_INCREMENT PRIMARY KEY,
    production_order_id INT,
    inspector_id INT,
    inspection_date DATETIME NOT NULL,
    result ENUM('pass', 'fail', 'rework') NOT NULL,
    defect_type VARCHAR(50),
    notes TEXT,
    FOREIGN KEY (production_order_id) REFERENCES production_orders(id),
    FOREIGN KEY (inspector_id) REFERENCES operators(id)
);

CREATE TABLE sensor_readings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    machine_id INT,
    reading_time DATETIME NOT NULL,
    temperature_c DECIMAL(5, 2) NOT NULL,
    vibration_mm_s DECIMAL(5, 2) NOT NULL,
    pressure_bar DECIMAL(5, 2) NOT NULL,
    rpm INT NOT NULL,
    FOREIGN KEY (machine_id) REFERENCES machines(id)
);

-- ----------------------------------------------------------------------------
-- Master data rows (explicit, curated -- IDs assigned 1..N by AUTO_INCREMENT)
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

WITH RECURSIVE seq AS (
    SELECT 1 AS s
    UNION ALL
    SELECT s + 1 FROM seq WHERE s < 80
),
order_base AS (
    SELECT
        s,
        CONCAT('PO-', LPAD(s, 5, '0')) AS order_number,
        1 + FLOOR(RAND() * 15) AS machine_id,
        1 + FLOOR(RAND() * 12) AS operator_id,
        ELT(1 + FLOOR(RAND() * 10),
            'Steel Bracket A12', 'Aluminum Housing X3', 'Gear Assembly G7', 'Valve Body V9',
            'Circuit Enclosure E4', 'Bearing Sleeve B2', 'Pump Casing P6', 'Motor Frame M1',
            'Chassis Rail R5', 'Sensor Mount S3'
        ) AS product_name,
        CAST(50 + FLOOR(RAND() * 450) AS UNSIGNED) AS quantity_ordered,
        ELT(1 + FLOOR(RAND() * 7),
            'scheduled', 'in_progress', 'completed', 'completed', 'completed', 'completed', 'cancelled'
        ) AS status,
        DATE_SUB(DATE_SUB(NOW(), INTERVAL FLOOR(RAND() * 90) DAY), INTERVAL FLOOR(RAND() * 24) HOUR) AS start_time
    FROM seq
),
order_with_qty AS (
    SELECT
        ob.*,
        CASE
            WHEN status = 'scheduled' THEN 0
            WHEN status = 'cancelled' THEN FLOOR(quantity_ordered * RAND() * 0.3)
            WHEN status = 'in_progress' THEN FLOOR(quantity_ordered * (0.3 + RAND() * 0.5))
            ELSE FLOOR(quantity_ordered * (0.85 + RAND() * 0.15))
        END AS quantity_produced
    FROM order_base ob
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
    FLOOR(quantity_produced * RAND() * 0.06) AS quantity_defective,
    status,
    start_time,
    CASE
        WHEN status IN ('completed', 'cancelled')
            THEN DATE_ADD(start_time, INTERVAL (2 + FLOOR(RAND() * 10)) HOUR)
        ELSE NULL
    END AS end_time
FROM order_with_qty;

-- ----------------------------------------------------------------------------
-- Maintenance logs -- 30 rows across all machines
-- ----------------------------------------------------------------------------

WITH RECURSIVE seq AS (
    SELECT 1 AS s
    UNION ALL
    SELECT s + 1 FROM seq WHERE s < 30
),
log_base AS (
    SELECT
        s,
        1 + FLOOR(RAND() * 15) AS machine_id,
        ELT(1 + FLOOR(RAND() * 5), 'preventive', 'preventive', 'corrective', 'corrective', 'emergency') AS maintenance_type,
        ELT(1 + FLOOR(RAND() * 5),
            'Maria Gonzalez', 'External Contractor - FixIt Industrial', 'James Whitfield',
            'Daniel Kim', 'External Contractor - PlantCare Services'
        ) AS performed_by,
        DATE_SUB(NOW(), INTERVAL FLOOR(RAND() * 120) DAY) AS started_at
    FROM seq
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
        WHEN 'preventive' THEN ROUND(80 + RAND() * 200, 2)
        WHEN 'corrective' THEN ROUND(200 + RAND() * 800, 2)
        ELSE ROUND(500 + RAND() * 2500, 2)
    END AS cost,
    CASE maintenance_type
        WHEN 'preventive' THEN 30 + FLOOR(RAND() * 60)
        WHEN 'corrective' THEN 60 + FLOOR(RAND() * 180)
        ELSE 120 + FLOOR(RAND() * 480)
    END AS downtime_minutes,
    started_at,
    DATE_ADD(started_at, INTERVAL (1 + FLOOR(RAND() * 8)) HOUR)
FROM log_base;

-- ----------------------------------------------------------------------------
-- Quality inspections -- 100 rows, mostly tied to completed production orders
-- ----------------------------------------------------------------------------

WITH RECURSIVE seq AS (
    SELECT 1 AS s
    UNION ALL
    SELECT s + 1 FROM seq WHERE s < 100
),
inspection_base AS (
    SELECT
        s,
        1 + FLOOR(RAND() * 80) AS production_order_id,
        1 + FLOOR(RAND() * 12) AS inspector_id,
        DATE_SUB(NOW(), INTERVAL FLOOR(RAND() * 90) DAY) AS inspection_date,
        ELT(1 + FLOOR(RAND() * 6), 'pass', 'pass', 'pass', 'pass', 'rework', 'fail') AS result
    FROM seq
)
INSERT INTO quality_inspections (production_order_id, inspector_id, inspection_date, result, defect_type, notes)
SELECT
    production_order_id,
    inspector_id,
    inspection_date,
    result,
    CASE
        WHEN result = 'pass' THEN NULL
        ELSE ELT(1 + FLOOR(RAND() * 5),
            'Dimensional out of tolerance', 'Surface finish defect', 'Material porosity',
            'Misalignment', 'Contamination'
        )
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

WITH RECURSIVE seq AS (
    SELECT 1 AS s
    UNION ALL
    SELECT s + 1 FROM seq WHERE s < 200
)
INSERT INTO sensor_readings (machine_id, reading_time, temperature_c, vibration_mm_s, pressure_bar, rpm)
SELECT
    1 + FLOOR(RAND() * 15) AS machine_id,
    DATE_SUB(NOW(), INTERVAL FLOOR(RAND() * 168) HOUR) AS reading_time,
    ROUND(45 + RAND() * 40, 2) AS temperature_c,
    ROUND(0.5 + RAND() * 4.5, 2) AS vibration_mm_s,
    ROUND(2 + RAND() * 8, 2) AS pressure_bar,
    CAST(800 + FLOOR(RAND() * 2400) AS UNSIGNED) AS rpm
FROM seq;
