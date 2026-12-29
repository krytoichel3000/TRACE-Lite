"""CSV boundary. Preserve row order and source records only for the life of this request."""
from collections import Counter
from datetime import datetime,timezone
from decimal import Decimal
import csv,io,re
import numpy as np
from legacy11 import LIMIT_BYTES

REQUIRED=('transaction_id','timestamp','sender_account','receiver_account','amount')
BASIC=REQUIRED+('channel','city','sender_account_age_days')
FIELDS={
    'device':('device_id','device'),'ip':('ip_address','ip'),'geo':('city','geo','country','location'),
    'channel':('channel',),'category':('category','merchant_category','mcc'),
    'kind':('transaction_type','type','kind','purpose'),'currency':('currency',)}
EMPTY={'','null','none','nan','n/a','na','unknown','нет данных','-1'}
CLOCK=datetime(1970,1,1)
def cell(v):
    v=str(v or '').strip()
    return '' if v.casefold() in EMPTY else v
def bad_id(v):
    return len(v)>256 or v.startswith(('=','+','-','@')) or any(ord(c)<32 or ord(c)==127 for c in v)
def money(v,zero=False):
    if re.fullmatch(r'[0-9]{1,16}(?:\.[0-9]{1,8})?',v):
        d=Decimal(v)
        if zero or d>0:return d
    return None
def timestamp(v):
    if not re.fullmatch(r'\d{4}-\d\d-\d\d[ T]\d\d:\d\d(?::\d\d)?(?:Z|[+-]\d\d:\d\d)?',v):return ''
    try:
        dt=datetime.fromisoformat(v)
        if dt.tzinfo:dt=dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.isoformat(sep=' ') if dt>=CLOCK else ''
    except (OverflowError,ValueError):return ''
def sanitized(v):
    v=str(v)
    return "'"+v if v.lstrip().startswith(('=','+','-','@')) or ('\t' in v or '\r' in v or '\n' in v) else v
def csv_text(header,records):
    out=io.StringIO(newline='');writer=csv.writer(out,lineterminator='\n')
    writer.writerow(header)
    for row in records:writer.writerow([sanitized(v) for v in row])
    return out.getvalue()
def parse(raw,tolerant=False):
    if not raw or len(raw)>LIMIT_BYTES:raise ValueError('Загрузите непустой CSV размером до 12 МБ.')
    try:text=raw.decode('utf-8-sig')
    except UnicodeError:raise ValueError('Сохраните CSV в UTF-8.') from None
    if '\0' in text:raise ValueError('В CSV обнаружен нулевой байт. Проверьте кодировку.')
    reader=csv.reader(io.StringIO(text,newline=''),strict=True)
    try:
        header=next(reader,[])
        if not header or any(not k.strip() for k in header):raise ValueError('Нужна строка с названиями колонок.')
        if len(set(header))!=len(header):raise ValueError('В заголовке повторяется колонка.')
        required=[k for k in REQUIRED if k not in header]
        if required and not tolerant:raise ValueError('Отсутствуют колонки '+', '.join(required)+'. Для просмотра доступен режим неполных данных.')
        if len(required)==len(REQUIRED):raise ValueError('В файле нет ни одной распознаваемой колонки операции.')
        strange=[col for col in header if ('currency' in col.lower() or 'валют' in col.lower()) and col!='currency']
        if strange:raise ValueError('Разделите валюты по выпискам. Для одной валюты используйте колонку currency.')
        records=[]
        for row in reader:
            if not row:continue
            records.append((reader.line_num,row,dict(zip(header,row))))
            if len(records)>25000:raise ValueError('Для интерактивного графа доступно до 25 000 строк. Файл не был обрезан.')
    except csv.Error as e:raise ValueError('Проверьте кавычки и разделители около строки '+str(reader.line_num)+'.') from e
    if not records:raise ValueError('После заголовка нужна хотя бы одна операция.')
    ids=Counter(cell(r.get('transaction_id')) for _,_,r in records)
    units={cell(r.get('currency')).upper() for _,_,r in records} if 'currency' in header else set()
    multi=len(units-{''})>1
    if multi and not tolerant:raise ValueError('Разделите разные валюты по отдельным файлам.')
    rows=[];warnings=[];rejected=[];timed=False;blank=False
    for line,orig,source in records:
        faults=[]
        invalid_shape=len(orig)!=len(header)
        if invalid_shape:faults.append('Число значений отличается от заголовка')
        vals={k:cell(source.get(k)) for k in BASIC}
        tid=vals['transaction_id']
        quarantine=invalid_shape
        for col in ('transaction_id','sender_account','receiver_account'):
            v=vals[col]
            if not v:
                faults.append('Нет '+col)
            elif v!=source[col] or bad_id(v):
                faults.append('Некорректный '+col)
                if col!='transaction_id':vals[col]=''
            else:continue
            if col=='transaction_id':quarantine=True
        if tid and ids[tid]>1:
            quarantine=True;faults.append('Повтор transaction_id')
        stamp=timestamp(vals['timestamp'])
        if not stamp:faults.append('Нет корректного времени timestamp')
        else:
            aware=bool(re.search(r'Z$|[+-]\d\d:\d\d$',vals['timestamp']))
            timed|=aware;blank|=not aware
        vals['timestamp']=stamp
        value=money(vals['amount'])
        if value is None:faults.append('Нужна положительная amount с точкой и до 8 знаков после неё')
        unit=cell(source.get('currency')).upper()
        if multi or ('currency' in header and not unit):
            faults.append('Денежный анализ требует единой известной валюты');value=None
        age=vals['sender_account_age_days']
        if age and not re.fullmatch(r'[0-9]{1,9}',age):
            faults.append('Не указан корректный возраст счёта');vals['sender_account_age_days']=''
        opt={k:next((cell(source.get(key)) for key in fields if cell(source.get(key))), '') for k,fields in FIELDS.items()}
        bal=cell(source.get('balance_before')) or cell(source.get('balance'))
        balance=money(bal,True)
        if bal and balance is None:faults.append('Недостоверный баланс исключён')
        if not tolerant and faults:raise ValueError(f'Строка {line}. '+'. '.join(faults)+'.')
        if quarantine:
            for col in BASIC[1:]:vals[col]=''
            value=balance=None;opt={k:'' for k in opt};rejected.append(line)
        vals['amount']=str(value) if value is not None else ''
        vals['city']=opt['geo'];opt['currency']=unit if not quarantine else ''
        rows.append(dict(**vals,optional=opt,balance=balance,line=line,faults=faults,quarantine=quarantine))
    if timed and blank:raise ValueError('Укажите один часовой пояс для всех меток или снимите смещения у всех строк.')
    if timed:warnings.append('Время приведено к UTC.')
    if multi:warnings.append('Разные валюты. Денежные суммы не объединялись, доступна структура связей.')
    if rejected:warnings.append(f'Строк вне расчёта из-за ID или числа полей — {len(rejected)}.')
    if required:warnings.append('Отсутствуют колонки '+', '.join(required)+'.')
    clean=not any(r['faults'] for r in rows)
    unit=next(iter(units)) if len(units)==1 else ''
    return dict(raw=raw,source=records,rows=rows,warnings=warnings,clean=clean,unit=unit,mixed=multi,header=header)
def frame(rows):
    keys={}
    def account(v):return keys.setdefault(v,len(keys)) if v else -1
    s=np.array([account(r['sender_account']) for r in rows],'i4')
    r=np.array([account(q['receiver_account']) for q in rows],'i4')
    x=dict(s=s,r=r,t=np.array([int((datetime.fromisoformat(v['timestamp'])-CLOCK).total_seconds()) if v['timestamp'] else -1 for v in rows],'i8'),
        a=np.array([float(v['amount']) if v['amount'] else np.nan for v in rows]),
        balance=np.array([float(v['balance']) if v['balance'] is not None else np.nan for v in rows]))
    # An observed recipient is the only available personal profile when the sender is absent.
    x['owner']=np.where(s>=0,s,r)
    x['peer']=np.where(s>=0,r,s)
    x['inbound']=((s<0)&(r>=0)).astype('i1')
    x['balance'][x['inbound']==1]=np.nan
    for col in FIELDS:
        values={}
        data=[v['optional'][col] for v in rows]
        if col in ('geo','kind','currency','channel','category'):data=[a.casefold() for a in data]
        x[col]=np.array([values.setdefault(a,len(values)) if a else -1 for a in data],'i4')
    return x
def clean_csv(rows):
    # Only named contest features reach its frozen scoring routine.
    return csv_text(BASIC,([r[k] for k in BASIC] for r in rows)).encode('utf8')
