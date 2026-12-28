"""Fotografii private validate și copii fără metadate pentru previzualizare."""
from hashlib import sha256
from io import BytesIO
from uuid import uuid4
import warnings

from PIL import Image, UnidentifiedImageError
from psycopg.errors import UniqueViolation

from .access import permits
from .fieldwork import Fieldwork
from .operations import audit
from .store import Conflict, NotFound

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 30_000_000


def validate_image(data, media_type):
    formats = {"image/jpeg": "JPEG", "image/png": "PNG"}
    if media_type not in formats or not data or len(data) > MAX_BYTES:
        raise ValueError("Sunt permise imagini JPEG sau PNG de maximum 8 MB.")
    if (media_type=="image/jpeg" and not data.startswith(b"\xff\xd8\xff")) or (
        media_type=="image/png" and not data.startswith(b"\x89PNG\r\n\x1a\n")):
        raise ValueError("Semnătură de fișier invalidă.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data),formats=["JPEG","PNG"]) as image:
                if image.format != formats[media_type] or image.width * image.height > MAX_PIXELS:
                    raise ValueError("Format sau dimensiuni nepermise.")
                image.verify()
            with Image.open(BytesIO(data),formats=["JPEG","PNG"]) as image:
                width, height = image.size
                image.load()
                image.thumbnail((1600, 1600))
                preview = BytesIO()
                image.convert("RGB").save(preview, format="JPEG", quality=85, optimize=True)
                return width, height, preview.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("Imagine invalidă.") from exc


class Photos:
    def __init__(self, store):
        self.store = store

    def add(self, job, category, media_type, data, user):
        width, height, preview = validate_image(data, media_type)
        try:
            with self.store.connect() as conn:
                row = Fieldwork.assigned(conn, job, user)
                existing=conn.execute("SELECT id,author_id FROM job_photos WHERE job_id=%s AND category=%s AND sha256=%s",
                                      (job,category,sha256(data).hexdigest())).fetchone()
                if existing and existing["author_id"]==user.user_id:
                    return {"id":existing["id"],"replayed":True}
                if row["status"] != "in_progress":
                    raise Conflict("Fotografia necesită o lucrare în execuție.")
                uid = uuid4()
                conn.execute("""INSERT INTO job_photos(id,job_id,category,author_id,original,preview,media_type,width,height,sha256)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (uid, job, category, user.user_id,
                    data, preview, media_type, width, height, sha256(data).hexdigest()))
                conn.execute("""INSERT INTO job_evidence(job_id,code,kind,author_id) VALUES (%s,%s,'photo',%s)
                    ON CONFLICT DO NOTHING""", (job, category, user.user_id))
                audit(conn, "job.photo_added", uid, user.user_id)
                return {"id": uid}
        except UniqueViolation as exc:
            raise Conflict("Fotografia există deja în această categorie.") from exc

    @staticmethod
    def allowed(conn, job, user):
        if permits(user, "jobs.read"):
            return
        if not permits(user, "jobs.assigned") or not conn.execute("""SELECT 1 FROM jobs j
            JOIN appointment_assignees a ON a.appointment_id=j.appointment_id WHERE j.id=%s AND a.user_id=%s""",
            (job, user.user_id)).fetchone():
            raise NotFound("Lucrarea nu există sau nu este alocată.")

    def list(self, job, user):
        with self.store.connect() as conn:
            self.allowed(conn, job, user)
            return conn.execute("""SELECT id,category,author_id,width,height,sha256,created_at FROM job_photos
                WHERE job_id=%s ORDER BY created_at""", (job,)).fetchall()

    def download(self, uid, user, original=False):
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM job_photos WHERE id=%s", (uid,)).fetchone()
            if not row:
                raise NotFound("Fotografia nu există.")
            self.allowed(conn, row["job_id"], user)
            if original:
                return row["media_type"], bytes(row["original"])
            return "image/jpeg", bytes(row["preview"])

    def booking_add(self, booking, token, media, data):
        import re
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token or ""):
            raise NotFound("Încărcarea nu este disponibilă.")
        with self.store.connect() as conn:
            valid = conn.execute("""SELECT 1 FROM booking_upload_tokens t JOIN booking_requests b ON b.id=t.booking_id
                WHERE b.id=%s AND b.status='pending' AND t.token_hash=%s AND t.expires_at>now()""",
                (booking, sha256(token.encode()).hexdigest())).fetchone()
            if not valid:
                raise NotFound("Încărcarea nu este disponibilă.")
        width, height, preview = validate_image(data, media)
        digest = sha256(data).hexdigest()
        with self.store.connect() as conn:
            row = conn.execute("""SELECT b.id FROM booking_requests b JOIN booking_upload_tokens t ON t.booking_id=b.id
                WHERE b.id=%s AND b.status='pending' AND t.token_hash=%s AND t.expires_at>now() FOR UPDATE OF b""",
                (booking, sha256(token.encode()).hexdigest())).fetchone()
            if not row:
                raise NotFound("Încărcarea nu este disponibilă.")
            old = conn.execute("SELECT id FROM booking_photos WHERE booking_id=%s AND sha256=%s",
                               (booking, digest)).fetchone()
            if old:
                return {"id": old["id"], "replayed": True}
            count = conn.execute("SELECT count(*) AS n FROM booking_photos WHERE booking_id=%s", (booking,)).fetchone()["n"]
            if count >= 5:
                raise Conflict("Limita de fotografii pentru solicitare a fost atinsă.")
            uid = uuid4()
            conn.execute("""INSERT INTO booking_photos(id,booking_id,original,preview,media_type,width,height,sha256)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", (uid, booking, data, preview, media, width, height, digest))
            audit(conn, "booking.photo_added", booking, "booking-form")
            return {"id": uid, "replayed": False}

    def booking_list(self, booking):
        with self.store.connect() as conn:
            return conn.execute("""SELECT id,width,height,created_at FROM booking_photos
                WHERE booking_id=%s ORDER BY created_at""", (booking,)).fetchall()

    def booking_preview(self, uid):
        with self.store.connect() as conn:
            row = conn.execute("SELECT preview FROM booking_photos WHERE id=%s", (uid,)).fetchone()
            if not row:
                raise NotFound("Fotografia nu există.")
            return bytes(row["preview"])
