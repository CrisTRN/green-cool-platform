"""Exporturi cu coloane explicite și autorizare per raport."""
import csv
from io import BytesIO, StringIO
from xml.sax.saxutils import escape
from .store import NotFound

# SQL-urile sunt constante, fără identificatori furnizați de client.
REPORTS={
 "customers":("customers.export","SELECT name,phone,kind,email,created_at FROM customers WHERE created_at>=%s AND created_at<%s ORDER BY created_at"),
 "appointments":("appointments.read","""SELECT a.id,t.name AS team,a.starts_at,a.ends_at,a.status FROM appointments a
    JOIN teams t ON t.id=a.team_id WHERE a.starts_at>=%s AND a.starts_at<%s ORDER BY a.starts_at"""),
 "jobs":("jobs.read","""SELECT j.id,j.status,a.starts_at,t.name AS team,b.service_code FROM jobs j
    JOIN appointments a ON a.id=j.appointment_id JOIN teams t ON t.id=a.team_id
    JOIN booking_requests b ON b.id=a.booking_id WHERE a.starts_at>=%s AND a.starts_at<%s ORDER BY a.starts_at"""),
 "productivity":("times.read","""SELECT u.display_name,w.kind,count(*) AS intervals,
    sum(extract(epoch FROM (coalesce(x.ends_at,w.ended_at)-coalesce(x.starts_at,w.started_at))))/3600 AS hours
    FROM work_intervals w JOIN crm_users u ON u.id=w.user_id LEFT JOIN LATERAL
    (SELECT starts_at,ends_at FROM work_corrections WHERE interval_id=w.id ORDER BY created_at DESC,id DESC LIMIT 1) x ON true
    WHERE coalesce(x.starts_at,w.started_at)>=%s AND coalesce(x.starts_at,w.started_at)<%s
    AND coalesce(x.ends_at,w.ended_at) IS NOT NULL GROUP BY u.display_name,w.kind"""),
 "times":("times.read","""SELECT u.display_name,w.job_id,w.kind,coalesce(x.starts_at,w.started_at) AS started_at,
    coalesce(x.ends_at,w.ended_at) AS ended_at FROM work_intervals w JOIN crm_users u ON u.id=w.user_id
    LEFT JOIN LATERAL (SELECT starts_at,ends_at FROM work_corrections WHERE interval_id=w.id
    ORDER BY created_at DESC,id DESC LIMIT 1) x ON true WHERE coalesce(x.starts_at,w.started_at)>=%s
    AND coalesce(x.starts_at,w.started_at)<%s ORDER BY started_at"""),
 "materials":("stock.read","""SELECT v.job_id,p.sku,v.kind,e.location,e.physical,v.created_at FROM stock_events v
    JOIN stock_entries e ON e.event_id=v.id JOIN products p ON p.id=v.product_id
    WHERE v.kind IN ('consume','return') AND v.created_at>=%s AND v.created_at<%s ORDER BY v.created_at"""),
 "stock":("stock.read","""SELECT p.sku,p.name,e.location,sum(e.physical) AS physical,sum(e.reserved) AS reserved
    FROM stock_entries e JOIN stock_events v ON v.id=e.event_id JOIN products p ON p.id=v.product_id
    WHERE v.created_at>=%s AND v.created_at<%s GROUP BY p.sku,p.name,e.location ORDER BY p.sku"""),
 "inventory":("stock.read","""SELECT p.sku,e.location,e.physical,v.reason,v.created_at FROM stock_events v
    JOIN stock_entries e ON e.event_id=v.id JOIN products p ON p.id=v.product_id
    WHERE v.kind IN ('count','adjust_in','adjust_out') AND v.created_at>=%s AND v.created_at<%s ORDER BY v.created_at"""),
 "purchases":("purchases.read","""SELECT o.reference,s.name AS supplier,o.status,o.created_at FROM purchase_orders o
    JOIN suppliers s ON s.id=o.supplier_id WHERE o.created_at>=%s AND o.created_at<%s ORDER BY o.created_at"""),
 "suppliers":("purchases.read","""SELECT DISTINCT s.name,o.reference,o.created_at FROM suppliers s JOIN purchase_orders o
    ON o.supplier_id=s.id WHERE o.created_at>=%s AND o.created_at<%s ORDER BY o.created_at"""),
 "quotes":("quotes.read","""SELECT number,version,kind,job_id,created_at FROM quotes WHERE kind<>'internal'
    AND created_at>=%s AND created_at<%s ORDER BY created_at"""),
 "fleet":("fleet.read","""SELECT vehicle_code,kind,occurred_on,expires_on,odometer,quantity FROM vehicle_records
    WHERE occurred_on>=%s::date AND occurred_on<%s::date ORDER BY occurred_on"""),
 "journeys":("fleet.read","""SELECT number,vehicle_code,starts_at,ends_at,odometer_start,odometer_end,approved_at
    FROM journeys WHERE starts_at>=%s AND starts_at<%s ORDER BY starts_at"""),
 "fuel":("fleet.read","""SELECT vehicle_code,occurred_on,quantity,odometer FROM vehicle_records WHERE kind='fuel'
    AND occurred_on>=%s::date AND occurred_on<%s::date ORDER BY occurred_on"""),
 "tools":("tools.read","""SELECT t.inventory_code,e.kind,e.user_id,e.vehicle_code,e.location,e.created_at FROM tool_events e
    JOIN tools t ON t.id=e.tool_id WHERE e.created_at>=%s AND e.created_at<%s ORDER BY e.created_at"""),
 "warranties":("equipment.read","""SELECT id,equipment_id,job_id,kind,starts_on,ends_on FROM warranties
    WHERE starts_on>=%s::date AND starts_on<%s::date ORDER BY starts_on"""),
 "contracts":("contracts.read","""SELECT reference,customer_id,starts_on,ends_on FROM service_contracts
    WHERE starts_on>=%s::date AND starts_on<%s::date ORDER BY starts_on"""),
 "partners":("partners.read","""SELECT p.name,c.reference,c.starts_on,c.ends_on FROM partner_contracts c JOIN partners p
    ON p.id=c.partner_id WHERE c.starts_on>=%s::date AND c.starts_on<%s::date ORDER BY c.starts_on"""),
 "billing":("billing.manage","""SELECT reference,job_id,status,external_id,created_at FROM saga_transfers
    WHERE created_at>=%s AND created_at<%s ORDER BY created_at"""),
 "audit":("audit.read","""SELECT action,entity_id,actor,created_at FROM audit_events
    WHERE created_at>=%s AND created_at<%s ORDER BY created_at""")
}

def export(store,kind,start,end,format,user):
    from .access import permits
    from fastapi import HTTPException
    if kind=="profitability":
        if not permits(user,"profit.read"): raise HTTPException(403,"Acces interzis.")
        from .profitability import Profitability
        rows=Profitability(store).report(start,end,"job")
        headers=["id","customer","service","team","partner","revenue","estimated","materials","labor",
                 "transport","subcontract","other","actual","margin","margin_percent","incomplete"]
        if len(rows)>5000: raise HTTPException(422,"Restrânge intervalul.")
    else:
        if kind not in REPORTS: raise NotFound("Raport inexistent.")
        permission,query=REPORTS[kind]
        if not permits(user,permission): raise HTTPException(403,"Acces interzis.")
        with store.connect() as c:
            cursor=c.execute(query+" LIMIT 5001",(start,end))
            headers=[col.name for col in cursor.description]
            rows=cursor.fetchall()
        if len(rows)>5000: raise HTTPException(422,"Restrânge intervalul la maximum 5.000 rânduri.")
    values=[[str(r[k]) if r.get(k) is not None else "" for k in headers] for r in rows]
    if format=="csv":
        out=StringIO(newline="")
        def safe(v): return "'"+v if v.lstrip().startswith(("=","+","-","@","\t","\r")) else v
        csv.writer(out).writerows([[safe(v) for v in row] for row in [headers]+values])
        return ("\ufeff"+out.getvalue()).encode(),"text/csv; charset=utf-8"
    out=BytesIO()
    if format=="xlsx":
        from openpyxl import Workbook
        wb=Workbook()
        for row in [headers]+values:
            wb.active.append(row)
            for cell in wb.active[wb.active.max_row]: cell.data_type="s"
        wb.save(out)
        return out.getvalue(),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.pagesizes import A4
    from .documents import register_font
    register_font()
    style=ParagraphStyle("report",fontName="GreenMontserrat",fontSize=9,leading=13)
    def para(s): return Paragraph(escape(str(s)),style)
    story=[para("GREEN COOL · Raport DEV · "+kind),para(str(start)+" – "+str(end)),Spacer(1,12)]
    for row in values:
        story.append(para(" · ".join(k+" "+v for k,v in zip(headers,row))))
        story.append(Spacer(1,6))
    SimpleDocTemplate(out,pagesize=A4).build(story)
    return out.getvalue(),"application/pdf"
