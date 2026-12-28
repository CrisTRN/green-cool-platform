"""Adaptor SAGA WEB cu export XML local și simulator. Nu efectuează apeluri externe."""
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from uuid import uuid4
from xml.etree import ElementTree as ET
from .operations import audit
from .store import Conflict, NotFound

def add(parent,name,value):
    ET.SubElement(parent,name).text=str(value)

def saga_xml(draft,lines,quote_id,customer_id):
    root=ET.Element("Facturi")
    invoice=ET.SubElement(root,"Factura")
    header=ET.SubElement(invoice,"Antet")
    s,c=draft.supplier,draft.customer
    fields={"FurnizorNume":s.name,"FurnizorCIF":s.tax_id,"FurnizorNrRegCom":s.registry,
            "FurnizorTara":s.country,"FurnizorLocalitate":s.city,"FurnizorJudet":s.county,
            "FurnizorAdresa":s.address,"GUID_cod_client":customer_id,"ClientNume":c.name,
            "ClientCIF":c.tax_id,"ClientNrRegCom":c.registry,"ClientTara":c.country,
            "ClientJudet":c.county,"ClientLocalitate":c.city,"ClientAdresa":c.address,
            "FacturaNumar":draft.reference,"FacturaData":draft.document_date.isoformat(),
            "FacturaScadenta":draft.due_date.isoformat(),"FacturaTaxareInversa":"Da" if draft.reverse_charge else "Nu",
            "FacturaTVAIncasare":"Da" if draft.vat_on_receipt else "Nu","FacturaMoneda":"RON"}
    for k,v in fields.items(): add(header,k,v)
    body=ET.SubElement(ET.SubElement(invoice,"Detalii"),"Continut")
    for n,line in enumerate(lines,1):
        row=ET.SubElement(body,"Linie")
        qty,price,discount,vat=(Decimal(str(line[k])) for k in ("quantity","unit_price","discount","vat"))
        net=(qty*price*(1-discount/100)).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
        # Prețul efectiv include reducerea. Valoarea este calculată pe linie.
        effective=net/qty
        tax=(net*vat/100).quantize(Decimal(".01"),rounding=ROUND_HALF_UP)
        for k,v in {"LinieNrCrt":n,"Descriere":line["description"],"UM":draft.unit,
                    "Cantitate":qty,"Pret":format(effective,".6f"),"Valoare":net,
                    "ProcTVA":vat,"TVA":tax}.items():
            add(row,k,v)
    add(invoice,"GUID_factura",quote_id)
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)

class Saga:
    def __init__(self,store):
        self.store=store

    @staticmethod
    def event(c,uid,action,actor):
        c.execute("INSERT INTO saga_events(id,transfer_id,action,actor_id) VALUES (%s,%s,%s,%s)",
                  (uuid4(),uid,action,actor))
        audit(c,"saga."+action,uid,actor)

    def prepare(self,p,actor):
        from psycopg.errors import UniqueViolation
        digest=sha256(p.model_dump_json().encode()).hexdigest()
        try:
            with self.store.connect() as c:
                c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,14))",(str(p.quote_id),))
                q=c.execute("""SELECT q.*,a.customer_id FROM quotes q JOIN jobs j ON j.id=q.job_id
                    JOIN appointments a ON a.id=j.appointment_id WHERE q.id=%s""",(p.quote_id,)).fetchone()
                if not q or q["kind"]!="final":
                    raise NotFound("Este necesar un deviz final existent.")
                old=c.execute("SELECT id,fingerprint FROM saga_transfers WHERE job_id=%s",(q["job_id"],)).fetchone()
                if old:
                    if old["fingerprint"]!=digest:
                        raise Conflict("Lucrarea are deja un transfer pregătit.")
                    return {"id":old["id"],"replayed":True}
                xml=saga_xml(p,q["snapshot"]["lines"],p.quote_id,q["customer_id"])
                uid=uuid4()
                c.execute("""INSERT INTO saga_transfers(id,source_id,job_id,reference,fingerprint,xml,sha256,status,created_by)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,'queued',%s)""",(uid,p.quote_id,q["job_id"],p.reference,digest,xml,
                    sha256(xml).hexdigest(),actor))
                self.event(c,uid,"prepared",actor)
                return {"id":uid,"replayed":False}
        except UniqueViolation as exc:
            raise Conflict("Referința sau lucrarea există deja.") from exc

    def simulate(self,uid,outcome,actor):
        with self.store.connect() as c:
            r=c.execute("SELECT * FROM saga_transfers WHERE id=%s FOR UPDATE",(uid,)).fetchone()
            if not r: raise NotFound("Transferul nu există.")
            if r["status"] in ("simulated","reconciled"):
                return {"status":r["status"],"external_id":r["external_id"]}
            if r["status"]=="review" or r["attempts"]>=5:
                raise Conflict("Transferul necesită verificare manuală.")
            status={"success":"simulated","failure":"failed","partial":"review"}[outcome]
            external="SIM-"+str(uid) if outcome=="success" else None
            c.execute("UPDATE saga_transfers SET status=%s,attempts=attempts+1,external_id=%s WHERE id=%s",(status,external,uid))
            self.event(c,uid,status,actor)
            return {"status":status,"external_id":external}

    def reconcile(self,uid,external,actor):
        with self.store.connect() as c:
            r=c.execute("SELECT status,external_id FROM saga_transfers WHERE id=%s FOR UPDATE",(uid,)).fetchone()
            if not r: raise NotFound("Transferul nu există.")
            if r["status"] not in ("simulated","reconciled") or r["external_id"]!=external:
                raise Conflict("Referința nu corespunde simulării.")
            if r["status"]!="reconciled":
                c.execute("UPDATE saga_transfers SET status='reconciled' WHERE id=%s",(uid,))
                self.event(c,uid,"reconciled",actor)
            return {"status":"reconciled"}

    def list(self):
        with self.store.connect() as c:
            return c.execute("""SELECT id,source_id,job_id,reference,status,attempts,external_id,sha256,created_at
                FROM saga_transfers ORDER BY created_at DESC""").fetchall()

    def xml(self,uid):
        with self.store.connect() as c:
            r=c.execute("SELECT xml,sha256,reference,created_at FROM saga_transfers WHERE id=%s",(uid,)).fetchone()
            if not r: raise NotFound("Transferul nu există.")
            data=bytes(r["xml"])
            if sha256(data).hexdigest()!=r["sha256"]: raise Conflict("Integritate invalidă.")
            return data

    def candidates(self):
        with self.store.connect() as c:
            return c.execute("""SELECT q.id,q.number,q.version,q.job_id,u.name AS customer
                FROM quotes q JOIN jobs j ON j.id=q.job_id JOIN appointments a ON a.id=j.appointment_id
                JOIN customers u ON u.id=a.customer_id WHERE q.kind='final'
                AND NOT EXISTS(SELECT 1 FROM saga_transfers t WHERE t.job_id=q.job_id)
                ORDER BY q.created_at DESC""").fetchall()

    def history(self,uid):
        with self.store.connect() as c:
            if not c.execute("SELECT 1 FROM saga_transfers WHERE id=%s",(uid,)).fetchone():
                raise NotFound("Transferul nu există.")
            return c.execute("SELECT action,actor_id,created_at FROM saga_events WHERE transfer_id=%s ORDER BY created_at,id",(uid,)).fetchall()

def customer_xml(p):
    root=ET.Element("Clienti")
    row=ET.SubElement(root,"Linie")
    for k,v in {"Denumire":p.name,"Cod_fiscal":p.tax_id,"Reg_com":p.registry,"Tara":p.country,
                "Judet":p.county,"Localitate":p.city,"Adresa":p.address}.items():
        add(row,k,v)
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)

    # Funcțiile de mai jos nu accesează serviciul extern.


def article_xml(rows,article_type,vat):
    root=ET.Element("Articole")
    for p in rows:
        row=ET.SubElement(root,"Linie")
        fields={"Cod":p["sku"],"Denumire":p["name"],"UM":p["unit"],"Tip":article_type,"TVA":vat,
                "Guid_cod":p["id"]}
        if p["sale_price"] is not None: fields["Pret"]=p["sale_price"]
        if p["barcode"]: fields["Cod_bare"]=p["barcode"]
        for k,v in fields.items(): add(row,k,v)
    return ET.tostring(root,encoding="utf-8",xml_declaration=True)
