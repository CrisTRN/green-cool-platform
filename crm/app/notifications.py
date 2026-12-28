"""Notificări interne și simulări locale pentru canale externe."""
from uuid import uuid4
from .access import GRANTS, permits
from .operations import audit
from .store import NotFound

class Notifications:
    def __init__(self,store): self.store=store

    def list(self,user):
        permissions={p for r in user.roles for p in GRANTS.get(r,())}
        with self.store.connect() as c:
            return c.execute("""SELECT n.id,n.kind,n.entity_id,n.message,n.created_at,
                EXISTS(SELECT 1 FROM notification_reads r WHERE r.notification_id=n.id AND r.user_id=%s) AS read
                FROM notifications n WHERE n.permission=ANY(%s) AND (n.recipient_id IS NULL OR n.recipient_id=%s)
                ORDER BY n.created_at DESC LIMIT 200""",(user.user_id,list(permissions),user.user_id)).fetchall()

    @staticmethod
    def allowed(c,uid,user):
        n=c.execute("SELECT * FROM notifications WHERE id=%s",(uid,)).fetchone()
        if not n or not permits(user,n["permission"]) or (n["recipient_id"] and n["recipient_id"]!=user.user_id):
            raise NotFound("Notificarea nu există.")
        return n

    def read(self,uid,user):
        with self.store.connect() as c:
            self.allowed(c,uid,user)
            c.execute("INSERT INTO notification_reads VALUES (%s,%s,now()) ON CONFLICT DO NOTHING",(uid,user.user_id))

    def simulate(self,uid,channel,user):
        with self.store.connect() as c:
            self.allowed(c,uid,user)
            c.execute("INSERT INTO notification_simulations(id,notification_id,channel,author_id) VALUES (%s,%s,%s,%s)",
                      (uuid4(),uid,channel,user.user_id))
            audit(c,"notification.simulated",uid,user.user_id)

    def scan(self):
        with self.store.connect() as c:
            rows=c.execute("""SELECT 'warranty' AS kind,id,ends_on::text AS due,'equipment.read' AS permission FROM warranties
                WHERE ends_on<=current_date+30 UNION ALL SELECT 'contract',id,ends_on::text,'contracts.read'
                FROM service_contracts WHERE ends_on<=current_date+30 UNION ALL
                SELECT 'vehicle',id,expires_on::text,'fleet.read' FROM vehicle_records WHERE expires_on<=current_date+30
                UNION ALL SELECT 'stock',p.id,'low','stock.read' FROM products p WHERE p.active AND p.minimum>0 AND
                (SELECT coalesce(sum(e.physical-e.reserved),0) FROM stock_entries e JOIN stock_events v ON v.id=e.event_id
                 WHERE v.product_id=p.id)<p.minimum""").fetchall()
            count=0
            for r in rows:
                key=r["kind"]+":"+str(r["id"])+":"+r["due"]
                cur=c.execute("""INSERT INTO notifications(id,event_key,kind,entity_id,permission,message)
                    VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(event_key) DO NOTHING""",
                    (uuid4(),key,r["kind"],r["id"],r["permission"],"Stoc minim" if r["kind"]=="stock" else "Expirare · "+r["due"]))
                count+=cur.rowcount
            return count
