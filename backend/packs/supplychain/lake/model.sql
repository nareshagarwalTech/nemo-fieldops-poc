-- Silver and gold tables of Exception Desk. This exact text runs on DuckDB and on Databricks SQL.
-- Input: bronze_events (one row per message, payload kept as text), bronze_lines (one row per document line),
-- and ref_* tables with the master data. Every gold row has an evidence_id that an agent can cite.

-- The event log delivers at least once, so silver keeps one copy of each event.
CREATE OR REPLACE TABLE silver_events AS
SELECT event_id, topic, tenant_id, event_ts, payload
FROM bronze_events
QUALIFY row_number() OVER (PARTITION BY event_id ORDER BY event_ts) = 1;

CREATE OR REPLACE TABLE silver_lines AS
SELECT event_id, line_no, line
FROM bronze_lines
QUALIFY row_number() OVER (PARTITION BY event_id, line_no ORDER BY line) = 1;

CREATE OR REPLACE TABLE silver_orders AS
SELECT event_id, tenant_id, event_ts,
  get_json_object(payload, '$.order_id') AS order_id,
  get_json_object(payload, '$.customer_id') AS customer_id,
  get_json_object(payload, '$.contract_id') AS contract_id,
  get_json_object(payload, '$.dc_id') AS dc_id,
  CAST(get_json_object(payload, '$.order_date') AS DATE) AS order_date,
  CAST(get_json_object(payload, '$.ship_date') AS DATE) AS ship_date,
  CAST(get_json_object(payload, '$.delivery_date') AS DATE) AS delivery_date,
  get_json_object(payload, '$.note') AS note
FROM silver_events WHERE topic = 'desk.orders';

CREATE OR REPLACE TABLE gold_order_lines AS
SELECT concat('orders:', o.order_id, '#', CAST(l.line_no AS STRING)) AS evidence_id,
  o.tenant_id, o.event_ts, o.order_id, o.customer_id, c.name AS customer_name, o.contract_id, o.dc_id,
  o.order_date, o.ship_date, o.delivery_date, CAST(date_trunc('week', o.ship_date) AS DATE) AS ship_week, o.note,
  l.line_no,
  get_json_object(l.line, '$.sku') AS sku,
  CAST(get_json_object(l.line, '$.qty') AS INT) AS qty,
  CAST(get_json_object(l.line, '$.unit_price') AS DECIMAL(12, 2)) AS unit_price
FROM silver_orders o
JOIN silver_lines l ON l.event_id = o.event_id
JOIN ref_customers c ON c.customer_id = o.customer_id;

CREATE OR REPLACE TABLE gold_shipment_lines AS
SELECT concat('shipments:', get_json_object(e.payload, '$.shipment_id')) AS evidence_id,
  e.tenant_id, e.event_ts,
  get_json_object(e.payload, '$.shipment_id') AS shipment_id,
  get_json_object(e.payload, '$.order_id') AS order_id,
  get_json_object(e.payload, '$.carrier_id') AS carrier_id,
  CAST(get_json_object(e.payload, '$.eta') AS DATE) AS first_eta,
  l.line_no,
  get_json_object(l.line, '$.sku') AS sku,
  CAST(get_json_object(l.line, '$.qty') AS INT) AS qty_shipped
FROM silver_events e JOIN silver_lines l ON l.event_id = e.event_id
WHERE e.topic = 'desk.ship_notices';

CREATE OR REPLACE TABLE gold_carrier_updates AS
SELECT concat('carrier_updates:', event_id) AS evidence_id, event_id, tenant_id, event_ts,
  get_json_object(payload, '$.shipment_id') AS shipment_id,
  get_json_object(payload, '$.order_id') AS order_id,
  get_json_object(payload, '$.status') AS status,
  CAST(get_json_object(payload, '$.eta') AS DATE) AS eta,
  get_json_object(payload, '$.reason') AS reason,
  get_json_object(payload, '$.note') AS note
FROM silver_events WHERE topic = 'desk.carrier_updates';

CREATE OR REPLACE TABLE gold_delivery_lines AS
SELECT u.evidence_id, u.tenant_id, u.event_ts, u.shipment_id, u.order_id, l.line_no,
  get_json_object(l.line, '$.sku') AS sku,
  CAST(get_json_object(l.line, '$.qty') AS INT) AS qty_received
FROM gold_carrier_updates u JOIN silver_lines l ON l.event_id = u.event_id
WHERE u.status = 'delivered';

CREATE OR REPLACE TABLE gold_invoices AS
SELECT concat(CASE WHEN get_json_object(payload, '$.kind') = 'credit' THEN 'credits:' ELSE 'invoices:' END,
    get_json_object(payload, '$.invoice_id')) AS evidence_id,
  tenant_id, event_ts,
  get_json_object(payload, '$.invoice_id') AS invoice_id,
  get_json_object(payload, '$.order_id') AS order_id,
  get_json_object(payload, '$.kind') AS kind,
  CAST(get_json_object(payload, '$.amount') AS DECIMAL(12, 2)) AS amount
FROM silver_events WHERE topic = 'desk.invoices';

CREATE OR REPLACE TABLE gold_payments AS
SELECT concat('payments:', get_json_object(payload, '$.payment_id')) AS evidence_id, tenant_id, event_ts,
  get_json_object(payload, '$.payment_id') AS payment_id,
  get_json_object(payload, '$.invoice_id') AS invoice_id,
  get_json_object(payload, '$.order_id') AS order_id,
  CAST(get_json_object(payload, '$.amount') AS DECIMAL(12, 2)) AS amount,
  get_json_object(payload, '$.reason') AS reason,
  get_json_object(payload, '$.claimed_sku') AS claimed_sku,
  CAST(get_json_object(payload, '$.claimed_qty') AS INT) AS claimed_qty,
  get_json_object(payload, '$.note') AS note
FROM silver_events WHERE topic = 'desk.payments';

CREATE OR REPLACE TABLE gold_inventory AS
SELECT concat('inventory:', get_json_object(e.payload, '$.dc_id'), '|', get_json_object(l.line, '$.sku'), '|',
    get_json_object(e.payload, '$.week_start')) AS evidence_id,
  e.tenant_id, e.event_ts,
  get_json_object(e.payload, '$.dc_id') AS dc_id,
  CAST(get_json_object(e.payload, '$.week_start') AS DATE) AS week_start,
  get_json_object(l.line, '$.sku') AS sku,
  CAST(get_json_object(l.line, '$.on_hand') AS INT) AS on_hand,
  CAST(get_json_object(l.line, '$.forecast') AS INT) AS forecast,
  CAST(get_json_object(l.line, '$.inbound_late') AS INT) AS inbound_late,
  CAST(get_json_object(l.line, '$.damaged') AS INT) AS damaged
FROM silver_events e JOIN silver_lines l ON l.event_id = e.event_id
WHERE e.topic = 'desk.inventory';

CREATE OR REPLACE TABLE gold_contract_terms AS
SELECT concat('contracts:', k.contract_id) AS evidence_id, k.tenant_id, k.contract_id, k.customer_id,
  c.name AS customer_name,
  CAST(k.priority AS INT) AS priority,
  CAST(k.fill_rate_min AS DECIMAL(6, 4)) AS fill_rate_min,
  CAST(k.grace_days AS INT) AS grace_days,
  CAST(k.late_pct_per_day AS DECIMAL(6, 2)) AS late_pct_per_day,
  CAST(k.late_cap_pct AS DECIMAL(6, 2)) AS late_cap_pct,
  CAST(k.claim_window_days AS INT) AS claim_window_days
FROM ref_contracts k JOIN ref_customers c ON c.customer_id = k.customer_id;

CREATE OR REPLACE TABLE gold_contract_prices AS
SELECT concat('contract_prices:', contract_id, '|', sku, '|', CAST(valid_from AS STRING)) AS evidence_id,
  tenant_id, contract_id, sku, CAST(unit_price AS DECIMAL(12, 2)) AS unit_price,
  CAST(valid_from AS DATE) AS valid_from, CAST(valid_to AS DATE) AS valid_to
FROM ref_contract_prices;

CREATE OR REPLACE TABLE gold_promotions AS
SELECT concat('promotions:', promo_id) AS evidence_id, tenant_id, promo_id, sku,
  CAST(week_start AS DATE) AS week_start, CAST(discount_pct AS DECIMAL(6, 2)) AS discount_pct
FROM ref_promotions;

CREATE OR REPLACE TABLE gold_transfer_lanes AS
SELECT concat('transfer_lanes:', from_dc, '|', to_dc) AS evidence_id, tenant_id, from_dc, to_dc,
  CAST(transfer_per_case AS DECIMAL(8, 2)) AS transfer_per_case
FROM ref_transfer_lanes;

CREATE OR REPLACE TABLE gold_carriers AS
SELECT concat('carriers:', carrier_id) AS evidence_id, carrier_id, name,
  CAST(expedite_per_case AS DECIMAL(8, 2)) AS expedite_per_case
FROM ref_carriers;

-- One row per payment, with the invoice it should point at. Lets a data expectation check the link without a subquery.
CREATE OR REPLACE TABLE gold_payment_links AS
SELECT p.payment_id, i.invoice_id AS found_invoice_id
FROM gold_payments p
LEFT JOIN gold_invoices i ON i.invoice_id = p.invoice_id AND i.kind = 'invoice';
