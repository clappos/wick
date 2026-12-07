"""PDF and CSV exports, generated from validated stored data."""
from __future__ import annotations
import csv
import io
from datetime import datetime
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,KeepTogether
from .analytics import metrics,forecast,recommendations,money

DARK=colors.HexColor('#152039')
BLUE=colors.HexColor('#4770e8')
GRAY=colors.HexColor('#63718a')

def report_pdf(building,company_name,bills):
    stream=io.BytesIO()
    doc=SimpleDocTemplate(stream,pagesize=A4,rightMargin=42,leftMargin=42,topMargin=42,bottomMargin=42,title='Wick Report')
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name='ReportTitle',fontName='Helvetica-Bold',fontSize=20,leading=25,textColor=DARK,spaceAfter=8))
    styles.add(ParagraphStyle(name='ReportSection',fontName='Helvetica-Bold',fontSize=12,textColor=DARK,spaceBefore=14,spaceAfter=7))
    styles.add(ParagraphStyle(name='ReportNote',fontName='Helvetica',fontSize=8,leading=11,textColor=GRAY))
    body=[]
    body.append(Paragraph('Wick',styles['ReportTitle']))
    body.append(Paragraph(f"<b>{escape(building['name'])}</b> | {escape(company_name)}",styles['Normal']))
    body.append(Paragraph(f"Generated {datetime.now().strftime('%d %B %Y')} | Currency: CI$ | For decision support only",styles['ReportNote']))
    body.append(Spacer(1,12))
    m=metrics(bills,building)
    summary=[['Billing periods','Total energy','Total billed'],[str(m['count']),f"{m['total_kwh']:,.0f} kWh",money(m['total_cost'])]]
    summary_t=Table(summary,colWidths=[160,160,160])
    summary_t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eff3fb')),('TEXTCOLOR',(0,0),(-1,0),DARK),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('ALIGN',(0,0),(-1,-1),'CENTER'),('GRID',(0,0),(-1,-1),.4,colors.HexColor('#e0e7f0')),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),9)]))
    body.append(summary_t)
    projection=forecast(bills,building)
    body.append(Paragraph('Forecast',styles['ReportSection']))
    if projection:
        body.append(Paragraph(f"{escape(projection['month'])}: <b>{projection['kwh']:,.0f} kWh</b>; estimated bill <b>{money(projection['cost'])}</b>.",styles['Normal']))
        body.append(Paragraph(f"Method: {escape(projection['method'])}. Cost basis: {escape(projection['source'])}. Indicative usage range: {projection['low_kwh']:,.0f}–{projection['high_kwh']:,.0f} kWh. This is not a calibrated prediction interval.",styles['ReportNote']))
    else: body.append(Paragraph('At least 3 billing periods required for a forecast.',styles['Normal']))
    body.append(Paragraph('Bills analyzed',styles['ReportSection']))
    lines=[['Period ending','Usage (kWh)','Billed (CI$)','Demand (kW)']]
    for r in m['rows'][-12:]: lines.append([r['period_end'],f"{r['usage_kwh']:,.0f}",f"{r['total_kyd']:,.2f}",f"{r['demand_kw']:,.1f}" if r['demand_kw'] else '—'])
    if len(lines)==1: lines.append(['No bills yet','—','—','—'])
    t=Table(lines,colWidths=[120,120,120,120],repeatRows=1)
    t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),BLUE),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#dce3ee')),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f5f7fb')]),('FONTSIZE',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
    body.append(t)
    body.append(Paragraph('Recommendations and checks',styles['ReportSection']))
    for suggestion in recommendations(bills,building)[:7]:
        body.append(KeepTogether([Paragraph('<b>'+escape(suggestion['title'])+'</b>',styles['Normal']),Paragraph(escape(suggestion['detail']),styles['Normal']),Spacer(1,7)]))
    body.append(Spacer(1,15))
    body.append(Paragraph('Important: Estimates are based on supplied billing data and editable rate assumptions. Unverified savings scenarios are not guarantees. A monthly bill cannot identify which appliance consumed electricity. Always verify extracted figures and obtain engineering assessment before substantial building modifications.',styles['ReportNote']))
    doc.build(body)
    stream.seek(0)
    return stream.read()

def bills_csv(bills):
    output=io.StringIO()
    writer=csv.writer(output)
    cols=['period_start','period_end','usage_kwh','total_kyd','energy_charge','fuel_charge','other_charge','demand_kw','demand_charge','is_demo']
    writer.writerow(cols)
    for bill in bills: writer.writerow([bill[key] for key in cols])
    return output.getvalue().encode('utf-8-sig')
