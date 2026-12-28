import os
from uuid import uuid4
from hashlib import sha256
import secrets
from .models import end_at
from .migrations import migrate

class NotFound(Exception): pass
class Conflict(Exception): pass

class PostgresStore:
    def connect(self):
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(host=os.environ['DB_HOST'], dbname=os.environ['DB_NAME'],
            user=os.environ['DB_USER'], password=os.environ.get('DB_PASSWORD', ''),
            port=int(os.environ.get('DB_PORT', '5432')),
            connect_timeout=5, row_factory=dict_row)

    def initialize(self):
        with self.connect() as conn:
            migrate(conn)

    def health(self):
        with self.connect() as conn:
            conn.execute('SELECT 1').fetchone()

    def allow_public_request(self, source):
        key = sha256(("booking:" + source).encode()).hexdigest()
        with self.connect() as conn:
            row = conn.execute("""INSERT INTO public_request_limits(key,attempts) VALUES (%s,1)
                ON CONFLICT(key) DO UPDATE SET
                attempts=CASE WHEN public_request_limits.window_start <= now()-interval '15 minutes'
                  THEN 1 ELSE public_request_limits.attempts+1 END,
                window_start=CASE WHEN public_request_limits.window_start <= now()-interval '15 minutes'
                  THEN now() ELSE public_request_limits.window_start END RETURNING attempts""", (key,)).fetchone()
            return row["attempts"] <= 20

    def services(self):
        with self.connect() as conn:
            return conn.execute('SELECT * FROM services ORDER BY code').fetchall()

    def teams(self):
        with self.connect() as conn:
            return conn.execute('SELECT * FROM teams ORDER BY name').fetchall()

    def create_team(self, name, actor):
        from psycopg.errors import UniqueViolation
        identifier = uuid4()
        try:
            with self.connect() as conn:
                row = conn.execute('INSERT INTO teams (id,name) VALUES (%s,%s) RETURNING *', (identifier,name)).fetchone()
                self.audit(conn,'team.created',identifier,actor)
                return row
        except UniqueViolation as exc:
            raise Conflict('Există deja o echipă cu acest nume.') from exc

    def create_booking(self, booking):
        identifier = uuid4()
        upload_token = secrets.token_urlsafe(32)
        with self.connect() as conn:
            if not conn.execute('SELECT code FROM services WHERE code=%s', (booking.service_code,)).fetchone():
                raise NotFound('Serviciul nu există.')
            from psycopg.types.json import Jsonb
            details = {key: getattr(booking, key) for key in ("capacity_btu", "brand_model", "building_type",
                       "floor", "outdoor_access", "preferred_interval")}
            conn.execute('''INSERT INTO booking_requests
                (id,name,phone,city,address,service_code,quantity,preferred_date,notes,email,details,privacy_acknowledged_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN now() END)''',
                (identifier,booking.name,booking.phone,booking.city,booking.address,booking.service_code,
                 booking.quantity,booking.preferred_date,booking.notes,booking.email,Jsonb(details),
                 booking.privacy_acknowledged))
            conn.execute("""INSERT INTO booking_upload_tokens(booking_id,token_hash,expires_at)
                VALUES (%s,%s,now()+interval '30 minutes')""",
                (identifier, sha256(upload_token.encode()).hexdigest()))
            self.audit(conn,'booking.created',identifier,'booking-form')
        return {'id':identifier,'status':'pending','upload_token':upload_token}

    def bookings(self):
        with self.connect() as conn:
            return conn.execute('''SELECT b.*,s.name AS service_name,s.duration_minutes,s.price_ron FROM booking_requests b
                JOIN services s ON s.code=b.service_code ORDER BY b.created_at DESC LIMIT 200''').fetchall()

    def customers(self):
        with self.connect() as conn:
            return conn.execute('SELECT * FROM customers ORDER BY created_at DESC LIMIT 200').fetchall()

    def appointments(self):
        with self.connect() as conn:
            return conn.execute('''SELECT a.*,b.name AS customer_name,b.city,b.address,b.phone,s.name AS service_name,t.name AS team_name
                FROM appointments a JOIN booking_requests b ON a.booking_id=b.id
                JOIN services s ON b.service_code=s.code JOIN teams t ON a.team_id=t.id
                ORDER BY starts_at LIMIT 500''').fetchall()

    def confirm(self, booking_id, confirmation, actor):
        from psycopg.errors import ExclusionViolation, UniqueViolation
        try:
            with self.connect() as conn:
                conn.execute("SELECT pg_advisory_xact_lock(20930403)")
                booking=conn.execute('''SELECT b.*,s.duration_minutes FROM booking_requests b
                    JOIN services s ON s.code=b.service_code WHERE b.id=%s FOR UPDATE OF b''',(booking_id,)).fetchone()
                if not booking: raise NotFound('Solicitarea nu există.')
                if booking['status'] != 'pending': raise Conflict('Solicitarea nu mai este în așteptare.')
                if not conn.execute('SELECT 1 FROM teams WHERE id=%s AND active FOR SHARE',(confirmation.team_id,)).fetchone():
                    raise NotFound('Echipa nu există sau este inactivă.')
                customer_id, appointment_id = uuid4(), uuid4()
                # Nu unificăm automat clienți care împart un număr de telefon.
                conn.execute('INSERT INTO customers (id,name,phone,email) VALUES (%s,%s,%s,%s)', (customer_id,booking['name'],booking['phone'],booking['email']))
                conn.execute('''INSERT INTO customer_addresses(id,customer_id,label,city,address)
                    VALUES (%s,%s,'Adresă inițială',%s,%s)''',(uuid4(),customer_id,booking['city'],booking['address']))
                row=conn.execute('''INSERT INTO appointments (id,booking_id,customer_id,team_id,starts_at,ends_at)
                    VALUES (%s,%s,%s,%s,%s,%s) RETURNING *''',(appointment_id,booking_id,customer_id,confirmation.team_id,
                    confirmation.starts_at,end_at(confirmation.starts_at,booking['duration_minutes'],booking['quantity']))).fetchone()
                conn.execute("INSERT INTO jobs(id,appointment_id) VALUES (%s,%s)", (uuid4(), appointment_id))
                conn.execute("INSERT INTO customer_addresses(id,customer_id,label,city,address) VALUES (%s,%s,%s,%s,%s)",
                             (uuid4(), customer_id, "Adresă inițială", booking["city"], booking["address"]))
                conn.execute("UPDATE booking_requests SET status='confirmed'  WHERE id=%s",(booking_id,))
                self.audit(conn,'booking.confirmed',booking_id,actor)
                return row
        except (ExclusionViolation,UniqueViolation) as exc:
            raise Conflict('Echipa are deja o programare în intervalul solicitat.') from exc

    @staticmethod
    def audit(conn, action, identifier, actor):
        conn.execute('INSERT INTO audit_events (action,entity_id,actor) VALUES (%s,%s,%s)',(action,identifier,actor))
