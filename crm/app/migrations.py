"""Migrații incrementale, în tranzacție, serializate prin advisory lock."""

MIGRATIONS = [(1, """
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE TABLE services (
    code text PRIMARY KEY, name text NOT NULL,
    duration_minutes integer NOT NULL CHECK(duration_minutes > 0),
    price_ron numeric(10,2) CHECK(price_ron >= 0)
);
INSERT INTO services VALUES
 ('AC_9_12', 'Montaj AC 9.000–12.000 BTU', 180, 750),
 ('AC_18', 'Montaj AC 18.000 BTU', 210, 900),
 ('AC_24', 'Montaj AC 24.000 BTU', 240, 1000),
 ('SERVICE', 'Service / constatare', 60, NULL),
 ('IGIENIZARE', 'Igienizare AC', 60, NULL);
CREATE TABLE teams (
    id uuid PRIMARY KEY, name text NOT NULL UNIQUE,
    active boolean NOT NULL DEFAULT true
);
CREATE TABLE customers (
    id uuid PRIMARY KEY, name text NOT NULL, phone text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE booking_requests (
    id uuid PRIMARY KEY, name text NOT NULL, phone text NOT NULL,
    city text NOT NULL, address text NOT NULL, service_code text NOT NULL REFERENCES services(code),
    quantity integer NOT NULL CHECK(quantity BETWEEN 1 AND 10),
    preferred_date date NOT NULL, notes text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','confirmed','rejected')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE appointments (
    id uuid PRIMARY KEY, booking_id uuid NOT NULL UNIQUE REFERENCES booking_requests(id),
    customer_id uuid NOT NULL REFERENCES customers(id), team_id uuid NOT NULL REFERENCES teams(id),
    starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL,
    status text NOT NULL DEFAULT 'confirmed' CHECK(status IN ('confirmed','cancelled','completed')),
    CHECK(starts_at < ends_at),
    EXCLUDE USING gist (team_id WITH =, tstzrange(starts_at, ends_at, '[)') WITH &&)
      WHERE (status <> 'cancelled')
);
CREATE TABLE audit_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    action text NOT NULL, entity_id uuid NOT NULL, actor text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
"""), (2, """
CREATE TABLE crm_users (
    id uuid PRIMARY KEY,
    username text NOT NULL UNIQUE CHECK(username ~ '^[a-z0-9][a-z0-9_.-]{2,63}$'),
    display_name text NOT NULL CHECK(length(trim(display_name)) BETWEEN 1 AND 150),
    password_hash text NOT NULL,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE crm_user_roles (
    user_id uuid NOT NULL REFERENCES crm_users(id),
    role text NOT NULL CHECK(role IN ('admin','dispatcher','technician','warehouse','accountant')),
    PRIMARY KEY(user_id,role)
);
CREATE TABLE crm_sessions (
    token_hash bytea PRIMARY KEY CHECK(octet_length(token_hash)=32),
    user_id uuid NOT NULL REFERENCES crm_users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    CHECK(expires_at > created_at)
);
CREATE INDEX crm_sessions_user_idx ON crm_sessions(user_id);
CREATE TABLE appointment_assignees (
    appointment_id uuid NOT NULL REFERENCES appointments(id),
    user_id uuid NOT NULL REFERENCES crm_users(id),
    PRIMARY KEY(appointment_id,user_id)
);
"""), (3, """
ALTER TABLE crm_user_roles DROP CONSTRAINT crm_user_roles_role_check;
ALTER TABLE crm_user_roles ADD CONSTRAINT crm_user_roles_role_check
  CHECK(role IN ('admin','manager','dispatcher','technician','warehouse','accountant'));
CREATE TABLE crm_auth_limits (
    key text PRIMARY KEY,
    failures integer NOT NULL CHECK(failures > 0),
    window_start timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX crm_auth_limits_window_idx ON crm_auth_limits(window_start);
"""), (4, """
ALTER TABLE customers ADD COLUMN kind text NOT NULL DEFAULT 'unknown'
  CHECK(kind IN ('unknown','person','company'));
ALTER TABLE customers ADD COLUMN email text;
ALTER TABLE customers ADD COLUMN internal_notes text NOT NULL DEFAULT '';
CREATE TABLE customer_addresses (
  id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES customers(id),
  label text NOT NULL, city text NOT NULL, address text NOT NULL
);
CREATE TABLE customer_contacts (
  id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES customers(id),
  name text NOT NULL, phone text NOT NULL, email text
);
INSERT INTO customer_addresses(id,customer_id,label,city,address)
  SELECT a.id,a.customer_id,'Adresă inițială',b.city,b.address
  FROM appointments a JOIN booking_requests b ON b.id=a.booking_id;
CREATE TABLE jobs (
  id uuid PRIMARY KEY, appointment_id uuid NOT NULL UNIQUE REFERENCES appointments(id),
  status text NOT NULL DEFAULT 'confirmed' CHECK(status IN
    ('confirmed','assigned','in_progress','technical_complete','admin_verified','billed','closed','cancelled')),
  technical_notes text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO jobs(id,appointment_id,status)
  SELECT id,id,CASE WHEN status='cancelled' THEN 'cancelled'
    WHEN status='completed' THEN 'technical_complete' ELSE 'confirmed' END FROM appointments;
CREATE TABLE service_requirements (
  service_code text NOT NULL REFERENCES services(code), code text NOT NULL,
  kind text NOT NULL CHECK(kind IN ('checklist','photo','document')),
  PRIMARY KEY(service_code,code,kind)
);
CREATE TABLE job_evidence (
  job_id uuid NOT NULL REFERENCES jobs(id), code text NOT NULL,
  kind text NOT NULL CHECK(kind IN ('checklist','photo','document')),
  author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(job_id,code,kind)
);
CREATE INDEX jobs_status_idx ON jobs(status);
"""), (5, """
ALTER TABLE booking_requests ADD COLUMN email text;
ALTER TABLE booking_requests ADD COLUMN details jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE booking_requests ADD COLUMN privacy_acknowledged_at timestamptz;
CREATE TABLE public_request_limits (
  key text PRIMARY KEY, attempts integer NOT NULL CHECK(attempts>0),
  window_start timestamptz NOT NULL DEFAULT now()
);
"""), (6, """
CREATE TABLE stock_locations (
  code text PRIMARY KEY, name text NOT NULL, active boolean NOT NULL DEFAULT true
);
INSERT INTO stock_locations(code,name) VALUES
 ('DEP-01','Depozit central'),('AUTO-01','Gestiune autoutilitară 1'),('AUTO-02','Gestiune autoutilitară 2');
CREATE TABLE products (
  id uuid PRIMARY KEY, sku text NOT NULL UNIQUE, name text NOT NULL, category text NOT NULL DEFAULT '',
  unit text NOT NULL, barcode text UNIQUE, serialized boolean NOT NULL DEFAULT false,
  minimum numeric(18,3) NOT NULL DEFAULT 0 CHECK(minimum>=0),
  sale_price numeric(18,2) CHECK(sale_price>=0), vat numeric(5,2) CHECK(vat BETWEEN 0 AND 100),
  active boolean NOT NULL DEFAULT true
);
CREATE TABLE suppliers (
  id uuid PRIMARY KEY, name text NOT NULL, contact text NOT NULL DEFAULT '',
  terms text NOT NULL DEFAULT '', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE supplier_products (
  supplier_id uuid NOT NULL REFERENCES suppliers(id), product_id uuid NOT NULL REFERENCES products(id),
  supplier_code text NOT NULL DEFAULT '', PRIMARY KEY(supplier_id,product_id)
);
CREATE TABLE purchase_orders (
  id uuid PRIMARY KEY, supplier_id uuid NOT NULL REFERENCES suppliers(id),
  reference text NOT NULL UNIQUE, expected_date date,
  status text NOT NULL DEFAULT 'open' CHECK(status IN ('open','partial','received')),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE purchase_lines (
  id uuid PRIMARY KEY, order_id uuid NOT NULL REFERENCES purchase_orders(id),
  product_id uuid NOT NULL REFERENCES products(id), quantity numeric(18,3) NOT NULL CHECK(quantity>0),
  unit_cost numeric(18,2) CHECK(unit_cost>=0)
);
CREATE TABLE stock_serials (
  id uuid PRIMARY KEY, product_id uuid NOT NULL REFERENCES products(id), serial text NOT NULL,
  UNIQUE(product_id,serial)
);
CREATE TABLE stock_events (
  id uuid PRIMARY KEY, request_key uuid NOT NULL UNIQUE, fingerprint text NOT NULL,
  kind text NOT NULL CHECK(kind IN ('receive','transfer','reserve','release','consume','return','adjust_in','adjust_out','count','supplier_return')),
  product_id uuid NOT NULL REFERENCES products(id), job_id uuid REFERENCES jobs(id),
  serial_id uuid REFERENCES stock_serials(id), purchase_line_id uuid REFERENCES purchase_lines(id), unit_cost numeric(18,2) CHECK(unit_cost>=0),
  reason text NOT NULL DEFAULT '', actor_id uuid NOT NULL REFERENCES crm_users(id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE stock_entries (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_id uuid NOT NULL REFERENCES stock_events(id), location text NOT NULL REFERENCES stock_locations(code),
  physical numeric(18,3) NOT NULL, reserved numeric(18,3) NOT NULL,
  CHECK(physical<>0 OR reserved<>0)
);
CREATE INDEX stock_events_product_idx ON stock_events(product_id,job_id,serial_id);
CREATE INDEX stock_entries_location_idx ON stock_entries(location,event_id);
CREATE FUNCTION reject_stock_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Registrul de stoc este imuabil'; END $$;
CREATE TRIGGER stock_events_immutable BEFORE UPDATE OR DELETE ON stock_events
  FOR EACH ROW EXECUTE FUNCTION reject_stock_mutation();
CREATE TRIGGER stock_entries_immutable BEFORE UPDATE OR DELETE ON stock_entries
  FOR EACH ROW EXECUTE FUNCTION reject_stock_mutation();
"""), (7, """
CREATE TABLE document_settings (
  kind text PRIMARY KEY, prefix text NOT NULL UNIQUE
);
INSERT INTO document_settings(kind,prefix) VALUES
 ('offer','DEV-OF'),('estimate','DEV-EST'),('final','DEV-FIN'),('internal','DEV-INT'),
 ('work_order','DEV-OL'),('installation','DEV-MON'),('reception','DEV-REC'),
 ('commissioning','DEV-PIF'),('intervention','DEV-INTV'),('service','DEV-SRV'),
 ('cleaning','DEV-IG');
CREATE TABLE document_counters (
  kind text NOT NULL, year integer NOT NULL, value bigint NOT NULL CHECK(value>0), PRIMARY KEY(kind,year)
);
CREATE TABLE quote_templates (
  id uuid PRIMARY KEY, name text NOT NULL, kind text NOT NULL CHECK(kind IN ('offer','estimate','final','internal')),
  lines jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE quotes (
  id uuid PRIMARY KEY, group_id uuid NOT NULL, version integer NOT NULL CHECK(version>0),
  number text NOT NULL, job_id uuid NOT NULL REFERENCES jobs(id),
  kind text NOT NULL CHECK(kind IN ('offer','estimate','final','internal')),
  valid_until date, notes text NOT NULL DEFAULT '', snapshot jsonb NOT NULL,
  author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(group_id,version)
);
CREATE TABLE quote_lines (
  quote_id uuid NOT NULL REFERENCES quotes(id), position integer NOT NULL, description text NOT NULL,
  quantity numeric(18,3) NOT NULL CHECK(quantity>0), unit_price numeric(18,2) NOT NULL CHECK(unit_price>=0),
  vat numeric(5,2) NOT NULL CHECK(vat BETWEEN 0 AND 100),
  discount numeric(5,2) NOT NULL CHECK(discount BETWEEN 0 AND 100),
  unit_cost numeric(18,2) CHECK(unit_cost>=0), PRIMARY KEY(quote_id,position)
);
CREATE TABLE quote_acceptances (
  quote_id uuid PRIMARY KEY REFERENCES quotes(id), actor_id uuid NOT NULL REFERENCES crm_users(id),
  signature jsonb, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE generated_documents (
  id uuid PRIMARY KEY, number text NOT NULL UNIQUE, kind text NOT NULL,
  job_id uuid NOT NULL REFERENCES jobs(id), quote_id uuid REFERENCES quotes(id),
  internal boolean NOT NULL DEFAULT false, snapshot jsonb NOT NULL, pdf bytea NOT NULL,
  sha256 text NOT NULL, signed boolean NOT NULL DEFAULT false,
  author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION reject_document_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Documentul emis este imuabil'; END $$;
CREATE TRIGGER quotes_immutable BEFORE UPDATE OR DELETE ON quotes
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TRIGGER quote_lines_immutable BEFORE UPDATE OR DELETE ON quote_lines
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TRIGGER quote_acceptances_immutable BEFORE UPDATE OR DELETE ON quote_acceptances
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TRIGGER generated_documents_immutable BEFORE UPDATE OR DELETE ON generated_documents
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
"""), (8, """
CREATE TABLE work_intervals (
  id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES crm_users(id), job_id uuid NOT NULL REFERENCES jobs(id),
  kind text NOT NULL CHECK(kind IN ('travel','work','pause')), started_at timestamptz NOT NULL DEFAULT now(),
  ended_at timestamptz, CHECK(ended_at IS NULL OR ended_at>=started_at)
);
CREATE UNIQUE INDEX one_active_interval_per_user ON work_intervals(user_id) WHERE ended_at IS NULL;
CREATE TABLE work_clock_events (
  request_key uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES crm_users(id),
  job_id uuid NOT NULL REFERENCES jobs(id), action text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE job_signatures (
  id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES jobs(id),
  kind text NOT NULL CHECK(kind IN ('client','technician')), strokes jsonb NOT NULL,
  author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(job_id,kind)
);
CREATE TRIGGER job_signatures_immutable BEFORE UPDATE OR DELETE ON job_signatures
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
"""), (9, """
CREATE TABLE job_photos (
  id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES jobs(id), category text NOT NULL,
  author_id uuid NOT NULL REFERENCES crm_users(id), original bytea NOT NULL, preview bytea NOT NULL,
  media_type text NOT NULL, width integer NOT NULL, height integer NOT NULL, sha256 text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(job_id,category,sha256)
);
CREATE TRIGGER job_photos_immutable BEFORE UPDATE OR DELETE ON job_photos
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
"""), (10, """
CREATE TABLE partners (
  id uuid PRIMARY KEY, name text NOT NULL, contact text NOT NULL DEFAULT '',
  payment_terms text NOT NULL DEFAULT '', technical_terms text NOT NULL DEFAULT ''
);
CREATE TABLE partner_contracts (
  id uuid PRIMARY KEY, partner_id uuid NOT NULL REFERENCES partners(id), reference text NOT NULL,
  starts_on date, ends_on date, notes text NOT NULL DEFAULT '', CHECK(ends_on IS NULL OR starts_on IS NULL OR ends_on>=starts_on)
);
CREATE TABLE partner_rates (
  partner_id uuid NOT NULL REFERENCES partners(id), service_code text NOT NULL REFERENCES services(code),
  rate numeric(18,2) NOT NULL CHECK(rate>=0), PRIMARY KEY(partner_id,service_code)
);
CREATE TABLE job_commercial (
  job_id uuid PRIMARY KEY REFERENCES jobs(id), partner_id uuid NOT NULL REFERENCES partners(id),
  order_reference text NOT NULL DEFAULT ''
);
CREATE TABLE partner_requirements (
  partner_id uuid NOT NULL REFERENCES partners(id), service_code text NOT NULL REFERENCES services(code),
  kind text NOT NULL CHECK(kind IN ('checklist','photo','document')), code text NOT NULL,
  PRIMARY KEY(partner_id,service_code,kind,code)
);
CREATE TABLE partner_export_kinds (
  partner_id uuid NOT NULL REFERENCES partners(id), kind text NOT NULL, PRIMARY KEY(partner_id,kind)
);
CREATE TABLE partner_template_files (
  id uuid PRIMARY KEY, partner_id uuid NOT NULL REFERENCES partners(id), format text NOT NULL
    CHECK(format IN ('docx','xlsx','pdf')), content bytea NOT NULL, sha256 text NOT NULL,
  author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE partner_templates (
  id uuid PRIMARY KEY, file_id uuid NOT NULL REFERENCES partner_template_files(id), name text NOT NULL,
  code text NOT NULL, group_id uuid NOT NULL, version integer NOT NULL CHECK(version>0), UNIQUE(group_id,version),
  mode text NOT NULL CHECK(mode IN ('tokens','form','position')), mapping jsonb NOT NULL,
  author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE partner_outputs (
  id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES jobs(id), template_id uuid NOT NULL REFERENCES partner_templates(id),
  format text NOT NULL, content bytea NOT NULL, sha256 text NOT NULL, author_id uuid NOT NULL REFERENCES crm_users(id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER partner_files_immutable BEFORE UPDATE OR DELETE ON partner_template_files
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TRIGGER partner_templates_immutable BEFORE UPDATE OR DELETE ON partner_templates
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TRIGGER partner_outputs_immutable BEFORE UPDATE OR DELETE ON partner_outputs
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
"""), (11, """
CREATE TABLE booking_upload_tokens (
  booking_id uuid PRIMARY KEY REFERENCES booking_requests(id), token_hash text NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL
);
CREATE TABLE booking_photos (
  id uuid PRIMARY KEY, booking_id uuid NOT NULL REFERENCES booking_requests(id),
  original bytea NOT NULL, preview bytea NOT NULL, media_type text NOT NULL,
  width integer NOT NULL, height integer NOT NULL, sha256 text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(booking_id,sha256)
);
CREATE TRIGGER booking_photos_immutable BEFORE UPDATE OR DELETE ON booking_photos
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
"""), (12, """
CREATE TABLE vehicles (
  code text PRIMARY KEY, stock_location text UNIQUE REFERENCES stock_locations(code),
  plate text UNIQUE, vin text UNIQUE, make text NOT NULL DEFAULT '', model text NOT NULL DEFAULT '',
  active boolean NOT NULL DEFAULT true
);
INSERT INTO vehicles(code,stock_location) VALUES ('AUTO-01','AUTO-01'),('AUTO-02','AUTO-02');
ALTER TABLE appointments ADD COLUMN vehicle_code text REFERENCES vehicles(code);
ALTER TABLE appointments ADD CONSTRAINT vehicle_schedule_no_overlap
  EXCLUDE USING gist (vehicle_code WITH =, tstzrange(starts_at,ends_at,'[)') WITH &&)
  WHERE (vehicle_code IS NOT NULL AND status<>'cancelled');
CREATE TABLE vehicle_records (
  id uuid PRIMARY KEY, vehicle_code text NOT NULL REFERENCES vehicles(code),
  kind text NOT NULL CHECK(kind IN ('rca','casco','itp','rovinieta','fuel','service','repair','tires','document')),
  occurred_on date NOT NULL, expires_on date, odometer numeric(12,1), quantity numeric(12,3),
  cost numeric(18,2), notes text NOT NULL DEFAULT '', author_id uuid NOT NULL REFERENCES crm_users(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK(odometer IS NULL OR odometer>=0), CHECK(quantity IS NULL OR quantity>=0), CHECK(cost IS NULL OR cost>=0)
);
CREATE TABLE journeys (
  id uuid PRIMARY KEY, number text NOT NULL UNIQUE, vehicle_code text NOT NULL REFERENCES vehicles(code),
  driver_id uuid NOT NULL REFERENCES crm_users(id), starts_at timestamptz NOT NULL, ends_at timestamptz,
  odometer_start numeric(12,1) NOT NULL CHECK(odometer_start>=0),
  odometer_end numeric(12,1), gps_distance numeric(12,3),
  departure text NOT NULL DEFAULT '', arrival text NOT NULL DEFAULT '', route text NOT NULL DEFAULT '',
  purpose text NOT NULL DEFAULT '', notes text NOT NULL DEFAULT '',
  approved_by uuid REFERENCES crm_users(id), approved_at timestamptz,
  CHECK(ends_at IS NULL OR ends_at>starts_at), CHECK(odometer_end IS NULL OR odometer_end>=odometer_start),
  CHECK(gps_distance IS NULL OR gps_distance>=0),
  EXCLUDE USING gist (vehicle_code WITH =, tstzrange(starts_at,ends_at,'[)') WITH &&),
  EXCLUDE USING gist (driver_id WITH =, tstzrange(starts_at,ends_at,'[)') WITH &&)
);
INSERT INTO document_settings(kind,prefix) VALUES ('journey','DEV-FP');
CREATE TABLE journey_documents (
  id uuid PRIMARY KEY, journey_id uuid NOT NULL UNIQUE REFERENCES journeys(id),
  pdf bytea NOT NULL, sha256 text NOT NULL, author_id uuid NOT NULL REFERENCES crm_users(id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER journey_documents_immutable BEFORE UPDATE OR DELETE ON journey_documents
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TABLE journey_jobs (
  journey_id uuid NOT NULL REFERENCES journeys(id), job_id uuid NOT NULL REFERENCES jobs(id),
  PRIMARY KEY(journey_id,job_id)
);
CREATE TABLE employee_profiles (
  user_id uuid PRIMARY KEY REFERENCES crm_users(id), hourly_cost numeric(18,2) CHECK(hourly_cost>=0),
  skills text NOT NULL DEFAULT ''
);
CREATE TABLE team_members (
  team_id uuid NOT NULL REFERENCES teams(id), user_id uuid NOT NULL REFERENCES crm_users(id),
  PRIMARY KEY(team_id,user_id)
);
CREATE TABLE employee_absences (
  id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES crm_users(id), starts_at timestamptz NOT NULL,
  ends_at timestamptz NOT NULL, reason text NOT NULL, author_id uuid NOT NULL REFERENCES crm_users(id),
  CHECK(ends_at>starts_at),
  EXCLUDE USING gist (user_id WITH =, tstzrange(starts_at,ends_at,'[)') WITH &&)
);
CREATE TABLE work_corrections (
  id uuid PRIMARY KEY, interval_id uuid NOT NULL REFERENCES work_intervals(id),
  starts_at timestamptz NOT NULL, ends_at timestamptz NOT NULL, reason text NOT NULL,
  author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now(),
  CHECK(ends_at>starts_at)
);
CREATE TABLE tools (
  id uuid PRIMARY KEY, inventory_code text NOT NULL UNIQUE, serial text, make text NOT NULL DEFAULT '',
  model text NOT NULL DEFAULT '', purchased_on date, value numeric(18,2) CHECK(value>=0),
  warranty_until date, location text NOT NULL DEFAULT '', condition text NOT NULL DEFAULT ''
);
CREATE TABLE tool_events (
  id uuid PRIMARY KEY, tool_id uuid NOT NULL REFERENCES tools(id), kind text NOT NULL
    CHECK(kind IN ('assign','return','inspection','calibration','repair','maintenance','location')),
  user_id uuid REFERENCES crm_users(id), vehicle_code text REFERENCES vehicles(code),
  location text NOT NULL DEFAULT '', notes text NOT NULL DEFAULT '', author_id uuid NOT NULL REFERENCES crm_users(id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER tool_events_immutable BEFORE UPDATE OR DELETE ON tool_events
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TRIGGER work_corrections_immutable BEFORE UPDATE OR DELETE ON work_corrections
  FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
""")]


MIGRATIONS += [(13, """
INSERT INTO customer_addresses(id,customer_id,label,city,address)
 SELECT a.id,a.customer_id,'Adresă inițială',b.city,b.address FROM appointments a
 JOIN booking_requests b ON b.id=a.booking_id WHERE NOT EXISTS
 (SELECT 1 FROM customer_addresses x WHERE x.customer_id=a.customer_id AND x.city=b.city AND x.address=b.address)
 ON CONFLICT(id) DO NOTHING;
CREATE TABLE customer_equipment (
 id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES customers(id),
 address_id uuid NOT NULL REFERENCES customer_addresses(id), kind text NOT NULL,
 manufacturer text NOT NULL DEFAULT '', model text NOT NULL DEFAULT '', capacity text NOT NULL DEFAULT '',
 indoor_serial text, outdoor_serial text, installed_on date, technician_id uuid REFERENCES crm_users(id),
 supplier_id uuid REFERENCES suppliers(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE equipment_jobs (
 equipment_id uuid NOT NULL REFERENCES customer_equipment(id), job_id uuid NOT NULL REFERENCES jobs(id),
 PRIMARY KEY(equipment_id,job_id)
);
CREATE TABLE warranties (
 id uuid PRIMARY KEY, equipment_id uuid REFERENCES customer_equipment(id), job_id uuid REFERENCES jobs(id),
 kind text NOT NULL CHECK(kind IN ('equipment','installation','supplier')), starts_on date NOT NULL,
 ends_on date NOT NULL, conditions text NOT NULL, CHECK(ends_on>=starts_on),
 CHECK(equipment_id IS NOT NULL OR job_id IS NOT NULL)
);
CREATE TABLE warranty_claims (
 id uuid PRIMARY KEY, warranty_id uuid NOT NULL REFERENCES warranties(id), job_id uuid REFERENCES jobs(id),
 notes text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(), author_id uuid NOT NULL REFERENCES crm_users(id)
);
CREATE TABLE service_contracts (
 id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES customers(id), reference text NOT NULL UNIQUE,
 starts_on date NOT NULL, ends_on date NOT NULL, terms text NOT NULL, CHECK(ends_on>=starts_on)
);
CREATE TABLE maintenance_plans (
 id uuid PRIMARY KEY, contract_id uuid NOT NULL REFERENCES service_contracts(id),
 equipment_id uuid NOT NULL REFERENCES customer_equipment(id), service_code text NOT NULL REFERENCES services(code),
 interval_days integer NOT NULL CHECK(interval_days BETWEEN 1 AND 3650), next_due date NOT NULL,
 rate numeric(18,2) CHECK(rate>=0), active boolean NOT NULL DEFAULT true, UNIQUE(contract_id,equipment_id,service_code)
);
CREATE TABLE maintenance_requests (
 plan_id uuid NOT NULL REFERENCES maintenance_plans(id), due_on date NOT NULL,
 booking_id uuid NOT NULL UNIQUE REFERENCES booking_requests(id), PRIMARY KEY(plan_id,due_on)
);
CREATE TABLE service_files (
 id uuid PRIMARY KEY, equipment_id uuid REFERENCES customer_equipment(id), warranty_id uuid REFERENCES warranties(id),
 contract_id uuid REFERENCES service_contracts(id), name text NOT NULL, media text NOT NULL,
 content bytea NOT NULL, sha256 text NOT NULL, author_id uuid NOT NULL REFERENCES crm_users(id),
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(num_nonnulls(equipment_id,warranty_id,contract_id)=1)
);
CREATE TABLE warranty_certificates (
 id uuid PRIMARY KEY, warranty_id uuid NOT NULL REFERENCES warranties(id), pdf bytea NOT NULL,
 sha256 text NOT NULL, author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE job_direct_costs (
 id uuid PRIMARY KEY, job_id uuid NOT NULL REFERENCES jobs(id), kind text NOT NULL
 CHECK(kind IN ('subcontract','other','transport')), amount numeric(18,2) NOT NULL CHECK(amount>=0),
 reason text NOT NULL, author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE work_intervals ADD COLUMN hourly_cost_snapshot numeric(18,2);
ALTER TABLE vehicles ADD COLUMN cost_per_km numeric(18,2) CHECK(cost_per_km>=0);
ALTER TABLE journeys ADD COLUMN cost_per_km_snapshot numeric(18,2);
INSERT INTO document_settings(kind,prefix) VALUES ('warranty','DEV-GAR');
CREATE TRIGGER service_files_immutable BEFORE UPDATE OR DELETE ON service_files
 FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TRIGGER warranty_certificates_immutable BEFORE UPDATE OR DELETE ON warranty_certificates
 FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TRIGGER job_direct_costs_immutable BEFORE UPDATE OR DELETE ON job_direct_costs
 FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
CREATE TRIGGER warranty_claims_immutable BEFORE UPDATE OR DELETE ON warranty_claims
 FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
""")]


MIGRATIONS += [(14, """
CREATE TABLE saga_transfers (
 id uuid PRIMARY KEY, source_id uuid NOT NULL UNIQUE REFERENCES quotes(id),
 job_id uuid NOT NULL UNIQUE REFERENCES jobs(id), reference text NOT NULL UNIQUE,
 fingerprint text NOT NULL, xml bytea NOT NULL, sha256 text NOT NULL,
 status text NOT NULL CHECK(status IN ('queued','simulated','failed','review','reconciled')),
 attempts integer NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 5), external_id text,
 created_by uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE saga_events (
 id uuid PRIMARY KEY, transfer_id uuid NOT NULL REFERENCES saga_transfers(id), action text NOT NULL,
 actor_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TRIGGER saga_events_immutable BEFORE UPDATE OR DELETE ON saga_events
 FOR EACH ROW EXECUTE FUNCTION reject_document_mutation();
""")]


MIGRATIONS += [(15, """
CREATE TABLE gps_sessions (
 id uuid PRIMARY KEY, journey_id uuid NOT NULL UNIQUE REFERENCES journeys(id),
 user_id uuid NOT NULL REFERENCES crm_users(id), started_at timestamptz NOT NULL DEFAULT now(),
 stopped_at timestamptz, consent_at timestamptz NOT NULL DEFAULT now(),
 CHECK(stopped_at IS NULL OR stopped_at>=started_at)
);
CREATE TABLE gps_points (
 id uuid PRIMARY KEY, session_id uuid NOT NULL REFERENCES gps_sessions(id),
 recorded_at timestamptz NOT NULL, latitude numeric(9,6) NOT NULL CHECK(latitude BETWEEN -90 AND 90),
 longitude numeric(9,6) NOT NULL CHECK(longitude BETWEEN -180 AND 180),
 accuracy numeric(8,2) NOT NULL CHECK(accuracy BETWEEN 0 AND 100), fingerprint text NOT NULL,
 received_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX gps_points_session_time ON gps_points(session_id,recorded_at);
""")]


MIGRATIONS += [(16, """
CREATE TABLE route_proposals (
 id uuid PRIMARY KEY, payload jsonb NOT NULL, plan jsonb NOT NULL,
 status text NOT NULL CHECK(status IN ('draft','applied')), author_id uuid NOT NULL REFERENCES crm_users(id),
 applied_by uuid REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE notifications (
 id uuid PRIMARY KEY, event_key text NOT NULL UNIQUE, kind text NOT NULL, entity_id uuid,
 permission text NOT NULL, message text NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE notifications ADD COLUMN recipient_id uuid REFERENCES crm_users(id);
CREATE FUNCTION notify_operations() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE k text; perm text; msg text; entity uuid; recipient uuid;
BEGIN
 IF TG_TABLE_NAME='booking_requests' THEN
   IF TG_OP='INSERT' THEN k='booking'; perm='bookings.read'; msg='Solicitare nouă'; entity=NEW.id; END IF;
 ELSIF TG_TABLE_NAME='appointments' THEN
   IF TG_OP='INSERT' THEN k='appointment'; perm='appointments.read'; msg='Programare confirmată'; entity=NEW.id;
   ELSIF NEW.starts_at IS DISTINCT FROM OLD.starts_at OR NEW.team_id IS DISTINCT FROM OLD.team_id THEN
     k='rescheduled'; perm='appointments.read'; msg='Programare modificată'; entity=NEW.id; END IF;
 ELSIF TG_TABLE_NAME='appointment_assignees' THEN
   k='assigned'; perm='jobs.assigned'; msg='Lucrare alocată'; entity=NEW.appointment_id; recipient=NEW.user_id;
 ELSIF TG_TABLE_NAME='jobs' THEN
   IF NEW.status IS DISTINCT FROM OLD.status AND NEW.status='technical_complete' THEN
     k='verification'; perm='jobs.verify'; msg='Lucrare de verificat'; entity=NEW.id; END IF;
 ELSIF TG_TABLE_NAME='saga_transfers' THEN
   IF NEW.status IS DISTINCT FROM OLD.status AND NEW.status IN ('failed','review') THEN
     k='integration'; perm='billing.manage'; msg='Transfer SAGA necesită verificare'; entity=NEW.id; END IF;
 END IF;
 IF k IS NOT NULL THEN
   INSERT INTO notifications(id,event_key,kind,entity_id,permission,message,recipient_id)
    VALUES (gen_random_uuid(),k||':'||entity::text||':'||coalesce(recipient::text,'all')||':'||txid_current()::text,k,entity,perm,msg,recipient)
    ON CONFLICT(event_key) DO NOTHING;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER notify_booking AFTER INSERT ON booking_requests FOR EACH ROW EXECUTE FUNCTION notify_operations();
CREATE TRIGGER notify_appointment AFTER INSERT OR UPDATE ON appointments FOR EACH ROW EXECUTE FUNCTION notify_operations();
CREATE TRIGGER notify_assignment AFTER INSERT ON appointment_assignees FOR EACH ROW EXECUTE FUNCTION notify_operations();
CREATE TRIGGER notify_job AFTER UPDATE ON jobs FOR EACH ROW EXECUTE FUNCTION notify_operations();
CREATE TRIGGER notify_saga AFTER UPDATE ON saga_transfers FOR EACH ROW EXECUTE FUNCTION notify_operations();
CREATE TABLE notification_reads (
 notification_id uuid NOT NULL REFERENCES notifications(id), user_id uuid NOT NULL REFERENCES crm_users(id),
 read_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(notification_id,user_id)
);
CREATE TABLE notification_simulations (
 id uuid PRIMARY KEY, notification_id uuid NOT NULL REFERENCES notifications(id), channel text NOT NULL
 CHECK(channel IN ('email','sms','push')), author_id uuid NOT NULL REFERENCES crm_users(id),
 created_at timestamptz NOT NULL DEFAULT now()
);
""")]


MIGRATIONS += [(17, """
CREATE TABLE user_mfa (
 user_id uuid PRIMARY KEY REFERENCES crm_users(id), secret bytea NOT NULL, active boolean NOT NULL DEFAULT false,
 pending_until timestamptz, last_counter bigint NOT NULL DEFAULT -1
);
CREATE TABLE mfa_recovery (
 user_id uuid NOT NULL REFERENCES crm_users(id), digest text NOT NULL, used_at timestamptz,
 PRIMARY KEY(user_id,digest)
);
""")]


MIGRATIONS += [(18, """
CREATE TABLE privacy_requests (
 id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES customers(id),
 kind text NOT NULL CHECK(kind IN ('access','deletion','correction')),
 status text NOT NULL CHECK(status IN ('review','completed')), notes text NOT NULL,
 resolution text, author_id uuid NOT NULL REFERENCES crm_users(id), created_at timestamptz NOT NULL DEFAULT now(),
 resolved_at timestamptz
);
""")]

MIGRATIONS += [(19, """
ALTER TABLE booking_requests ADD COLUMN customer_id uuid REFERENCES customers(id);
CREATE INDEX booking_requests_customer_idx ON booking_requests(customer_id);
""")]


def migrate(conn):
    conn.execute('SELECT pg_advisory_xact_lock(20930401)')
    conn.execute('CREATE TABLE IF NOT EXISTS schema_migrations (version integer PRIMARY KEY)')
    applied = {r['version'] for r in conn.execute('SELECT version FROM schema_migrations')}
    for number, sql in MIGRATIONS:
        if number not in applied:
            conn.execute(sql)
            conn.execute('INSERT INTO schema_migrations (version) VALUES (%s)', (number,))
