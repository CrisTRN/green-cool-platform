import os
from uuid import uuid4
from hashlib import sha256
import secrets
from contextlib import nullcontext
from datetime import datetime, time, timedelta, timezone
from .models import BUCHAREST, end_at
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

    def create_booking(self, booking, actor=None, conn=None):
        identifier = uuid4()
        upload_token = secrets.token_urlsafe(32) if actor is None else None
        with (self.connect() if conn is None else nullcontext(conn)) as conn:
            if not conn.execute('SELECT code FROM services WHERE code=%s', (booking.service_code,)).fetchone():
                raise NotFound('Serviciul nu există.')
            customer_id = getattr(booking, "customer_id", None)
            if customer_id and not conn.execute("SELECT 1 FROM customers WHERE id=%s", (customer_id,)).fetchone():
                raise NotFound("Clientul nu există.")
            from psycopg.types.json import Jsonb
            details = {key: getattr(booking, key) for key in ("capacity_btu", "brand_model", "building_type",
                       "floor", "outdoor_access", "preferred_interval")}
            conn.execute('''INSERT INTO booking_requests
                (id,name,phone,city,address,service_code,quantity,preferred_date,notes,email,details,privacy_acknowledged_at,customer_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,CASE WHEN %s THEN now() END,%s)''',
                (identifier,booking.name,booking.phone,booking.city,booking.address,booking.service_code,
                 booking.quantity,booking.preferred_date,booking.notes,booking.email,Jsonb(details),
                 booking.privacy_acknowledged, customer_id))
            if upload_token:
                conn.execute("""INSERT INTO booking_upload_tokens(booking_id,token_hash,expires_at)
                    VALUES (%s,%s,now()+interval '30 minutes')""",
                    (identifier, sha256(upload_token.encode()).hexdigest()))
            self.audit(conn,'booking.created',identifier,actor or 'booking-form')
        result = {'id':identifier,'status':'pending'}
        if upload_token: result['upload_token'] = upload_token
        return result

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

    def confirm(self, booking_id, confirmation, actor, conn=None):
        from psycopg.errors import ExclusionViolation, UniqueViolation
        try:
            with (self.connect() if conn is None else nullcontext(conn)) as conn:
                conn.execute("SELECT pg_advisory_xact_lock(20930403)")
                booking=conn.execute('''SELECT b.*,s.duration_minutes FROM booking_requests b
                    JOIN services s ON s.code=b.service_code WHERE b.id=%s FOR UPDATE OF b''',(booking_id,)).fetchone()
                if not booking: raise NotFound('Solicitarea nu există.')
                if booking['status'] != 'pending': raise Conflict('Solicitarea nu mai este în așteptare.')
                if not conn.execute('SELECT 1 FROM teams WHERE id=%s AND active FOR SHARE',(confirmation.team_id,)).fetchone():
                    raise NotFound('Echipa nu există sau este inactivă.')
                customer_id, appointment_id = booking["customer_id"] or uuid4(), uuid4()
                # Nu unificăm automat clienți care împart un număr de telefon.
                if not booking["customer_id"]:
                    conn.execute('INSERT INTO customers (id,name,phone,email) VALUES (%s,%s,%s,%s)', (customer_id,booking['name'],booking['phone'],booking['email']))
                row=conn.execute('''INSERT INTO appointments (id,booking_id,customer_id,team_id,starts_at,ends_at)
                    VALUES (%s,%s,%s,%s,%s,%s) RETURNING *''',(appointment_id,booking_id,customer_id,confirmation.team_id,
                    confirmation.starts_at,end_at(confirmation.starts_at,booking['duration_minutes'],booking['quantity']))).fetchone()
                conn.execute("INSERT INTO jobs(id,appointment_id) VALUES (%s,%s)", (uuid4(), appointment_id))
                conn.execute("""INSERT INTO customer_addresses(id,customer_id,label,city,address)
                    SELECT %s,%s,%s,%s,%s WHERE NOT EXISTS
                    (SELECT 1 FROM customer_addresses WHERE customer_id=%s AND city=%s AND address=%s)""",
                    (uuid4(), customer_id, "Adresă inițială", booking["city"], booking["address"],
                     customer_id, booking["city"], booking["address"]))
                conn.execute("UPDATE booking_requests SET status='confirmed'  WHERE id=%s",(booking_id,))
                self.audit(conn,'booking.confirmed',booking_id,actor)
                return row
        except (ExclusionViolation,UniqueViolation) as exc:
            raise Conflict('Echipa are deja o programare în intervalul solicitat.') from exc

    def create_and_schedule(self, booking, confirmation, actor):
        # Solicitarea și programarea se salvează împreună sau se anulează împreună.
        with self.connect() as conn:
            created = self.create_booking(booking, actor, conn)
            appointment = self.confirm(created["id"], confirmation, actor, conn)
            return {"booking_id": created["id"], "appointment": appointment}

    def availability(self, day, service_code, quantity):
        today = datetime.now(BUCHAREST).date()
        if day < today or day > today + timedelta(days=366):
            raise ValueError("Alege o dată din următoarele 366 de zile.")
        start = datetime.combine(day, time(8), BUCHAREST)
        end = datetime.combine(day, time(18), BUCHAREST)
        with self.connect() as conn:
            service = conn.execute("SELECT duration_minutes FROM services WHERE code=%s", (service_code,)).fetchone()
            if not service: raise NotFound("Serviciul nu există.")
            teams = conn.execute("SELECT id,name FROM teams WHERE active ORDER BY name").fetchall()
            busy = conn.execute("""SELECT team_id,starts_at,ends_at FROM appointments
                WHERE status<>'cancelled' AND starts_at<%s AND ends_at>%s""", (end, start)).fetchall()
        duration = timedelta(minutes=service["duration_minutes"] * quantity)
        now = datetime.now(timezone.utc)
        slots = []
        cursor = start
        while cursor + duration <= end:
            finish = cursor.astimezone(timezone.utc) + duration
            if cursor.astimezone(timezone.utc) > now:
                for team in teams:
                    if not any(b["team_id"] == team["id"] and b["starts_at"] < finish
                               and b["ends_at"] > cursor for b in busy):
                        slots.append({"team_id": team["id"], "team_name": team["name"],
                                      "starts_local": cursor.strftime("%Y-%m-%dT%H:%M"),
                                      "ends_at": finish})
            cursor += timedelta(minutes=30)
        return {"duration_minutes": int(duration.total_seconds() // 60), "slots": slots}

    @staticmethod
    def audit(conn, action, identifier, actor):
        conn.execute('INSERT INTO audit_events (action,entity_id,actor) VALUES (%s,%s,%s)',(action,identifier,actor))
