"""Evidence builder. Values for display always come from the local TRACE result."""
from datetime import datetime
from decimal import Decimal, localcontext, ROUND_HALF_UP
import hashlib
from gemini_gateway import Issue, ERRORS, MODEL, FOCI

DEMO_SHA="f57d66c7ef8f2e77e64d79e9f879df2b64f2c5d379cda4788beb7a5a9ce6ef98"
HYPOTHESES={
    "transit":"Возможно, счета использованы как промежуточные звенья для перенаправления средств. Сопоставление по времени и сумме не устанавливает происхождение денег.",
    "collection":"Возможен сбор поступлений от разных отправителей на одном счёте. Для вывода о координации нужны независимые подтверждения.",
    "unusual_payment":"Возможен нетипичный платёж новому получателю. Следует проверить основание и подтверждение клиента.",
    "insufficient":"Данных недостаточно, чтобы выделить конкретную схему. Сам балл не устанавливает нарушение."
}
LEGAL={
    "supplier":"Поступление и следующая выплата могут относиться к расчётам с поставщиками.",
    "settlement":"Разные отправители могут оплачивать товары или услуги одному продавцу.",
    "first_purchase":"Возможна первая покупка у нового поставщика или перевод знакомому вне доступной истории.",
    "ordinary":"Возможен обычный платёж по договору. Выписка не подтверждает назначение и не раскрывает все обстоятельства."
}
ACTIONS={
    "verify_route":"Сверьте основания соседних переводов и доступные остатки посредников. Проверьте, могли ли выплаты финансироваться из других поступлений.",
    "verify_receipts":"Сопоставьте поступления с документами получателя и проверьте, есть ли общее назначение платежей.",
    "verify_payee":"Сверьте реквизиты получателя, поручение и подтверждение платежа по установленной процедуре.",
    "verify_history":"Сравните сумму и получателя с более длинной историей отправителя.",
    "verify_documents":"Запросите основание платежа и сопоставьте его с документами обеих сторон."
}
LABELS={"flow":"Flow","network":"Network","memory":"Memory","score":"Оценка TRACE"}
DISCLAIMER="Решение принимает аналитик. Балл отражает приоритет проверки и не доказывает нарушение."
LIMIT="Неизвестны назначение платежей и полная история за пределами выписки. Связь переводов предположительна."
MISSING="Для этой строки недостаточно проверенных данных. Уточните ID, стороны, время и сумму в выписке."

def money(value):
    return format(Decimal(value),",f").replace(",","\u202f").replace(".",",")

def lag(seconds):
    hours,rest=divmod(seconds,3600)
    minutes,sec=divmod(rest,60)
    return (f"{hours} ч " if hours else "")+(f"{minutes:02d} мин " if hours else f"{minutes} мин ")+f"{sec:02d} с"

def moment(row):
    return datetime.fromisoformat(row["timestamp"])

def path_for(data,index,preferred=None):
    rows=data["rows"]
    def follows(i,j):
        a,b=rows[i],rows[j]
        return a["full"] and b["full"] and a["receiver_account"]==b["sender_account"] and moment(a)<moment(b)
    paths=data["paths"]
    if preferred is not None and 0<=preferred<len(paths):
        path=paths[preferred]
        if index in path and len(path)>1 and all(follows(i,j) for i,j in zip(path,path[1:])):
            return path
    # Follow the same strongest links as ui.js trail() unless a chain was explicitly selected.
    p=[index]
    for _ in range(6):
        up=next((l for l in rows[p[0]]["links"] if l["direction"]=="in" and follows(l["index"],p[0])),None)
        down=next((l for l in rows[p[-1]]["links"] if l["direction"]=="out" and follows(p[-1],l["index"])),None)
        if not up and not down:
            break
        if up and (not down or up["amount"]>=down["amount"]):
            p.insert(0,up["index"])
        else:
            p.append(down["index"])
    return p

def route_record(data,path):
    rows=[data["rows"][i] for i in path]
    items=[]
    for j,r in enumerate(rows):
        step={k:r[k] for k in ("transaction_id","sender_account","receiver_account","timestamp","amount")}
        step["seconds"]=int((moment(r)-moment(rows[j-1])).total_seconds()) if j else None
        items.append(step)
    if len(items)==1:
        return [],"По доступным связям продолжение не установлено."
    duration=int((moment(rows[-1])-moment(rows[0])).total_seconds())
    with localcontext() as ctx:
        ctx.prec=55
        ratio=(Decimal(rows[1]["amount"])*100/Decimal(rows[0]["amount"])).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
    summary=(f"От {items[0]['transaction_id']} до {items[1]['transaction_id']} прошло {lag(items[1]['seconds'])}. "
             f"Сумма второго перевода составляет {money(format(ratio,'.2f'))}% первого. ")
    if len(items)>2:
        summary+=f"Весь маршрут занял {lag(duration)}. "
    summary+="Переходы предполагаются по выписке. Источник средств не установлен."
    return items,summary

def bucket(score):
    if score is None:
        return "missing"
    return "high" if score>=70 else "medium" if score>=40 else "low"

def evidence(data,index,focus,preferred=None):
    rows=data["rows"]
    if type(index)!=int or not 0<=index<len(rows) or focus not in FOCI:
        raise ValueError("Проверьте выбранную операцию и вопрос.")
    r=rows[index]
    if not r["full"] or r["risk_score"] is None or r["faults"]:
        return None
    path=path_for(data,index,preferred)
    steps,summary=route_record(data,path)
    # All exact numbers stay on the user's computer.
    a,b=r["sender_account"],r["receiver_account"]
    inflows={x["sender_account"] for x in rows if x["full"] and x["receiver_account"]==b}
    outflows={x["receiver_account"] for x in rows if x["full"] and x["sender_account"]==a}
    earlier=[x for x in rows if x["full"] and x["sender_account"]==a and moment(x)<moment(r)]
    seen=any(x["receiver_account"]==b for x in earlier)
    history=("В более ранних исходящих переводах этот получатель уже встречался." if seen else
             "В более ранних исходящих переводах этот получатель не встречался." if earlier else
             "До этой операции у отправителя нет доступной истории исходящих платежей.")
    parts=r["contribution"]
    def expert(key):
        text=f"{LABELS[key]} · {money(str(r[key]))} из 100."
        if LABELS[key] in parts:
            text+=f" Вклад группы в расчёт до округления {format(parts[LABELS[key]],'+.2f').replace('.',',')} балла."
        return text
    facts={
        "score":f"Балл {r['risk_score']}/100, уровень — {r['level']}. {a} → {b}, сумма {money(r['amount'])}, время {r['timestamp']}.",
        "flow":expert("flow")+f" С последующими выплатами сопоставлено {money(str(r['after']))}% поступления."+
               (" По времени и сторонам прослеживается возможный маршрут." if steps else " Связанная цепочка не установлена."),
        "network":expert("network")+f" Разных отправителей у получателя — {len(inflows)}. Разных получателей у отправителя — {len(outflows)}.",
        "memory":expert("memory")+f" Более ранних исходящих переводов в выписке — {len(earlier)}. "+history,
    }
    comparison="Нет предыдущих исходящих платежей для сравнения суммы."
    if earlier:
        values=sorted(Decimal(x["amount"]) for x in earlier)
        mid=len(values)//2
        with localcontext() as ctx:
            ctx.prec=55
            median=(values[mid]+values[~mid])/2
            factor=(Decimal(r["amount"])/median).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
        baseline="Единственный предыдущий платёж" if len(values)==1 else "Медиана предыдущих исходящих сумм"
        comparison=f"{baseline} — {money(median)}. Отношение текущей суммы к этой величине — {money(factor)}."
        if len(values)<3:
            comparison+=" Истории мало для вывода об обычной сумме."
    facts["memory"]+=" "+comparison
    facts["amount"]=f"Сумма перевода — {money(r['amount'])}. "+comparison
    # Lead with a direct answer to the question. The full measurements remain in the details.
    brief={
        "memory":history+" "+comparison,
        "time":f"Время выбранного перевода — {r['timestamp']}. "+summary,
        "network":f"У получателя {b} разных отправителей — {len(inflows)}. "
                  f"У отправителя {a} разных получателей — {len(outflows)}. Подсчёт за всю выписку.",
        "flow":f"С последующими выплатами сопоставлено {money(str(r['after']))}% поступления. "
               "Оценка Flow основана на времени переводов и доступных суммах."
    }
    options={"hypothesis":[],"alternative":[],"check":[]}
    parties={id_ for step in steps for id_ in (step["sender_account"],step["receiver_account"])}
    if steps and len(parties)>=3 and a!=b:
        if r["risk_score"]>=40:
            options["hypothesis"].append("transit")
        options["alternative"].append("supplier")
        options["check"].append("verify_route")
    if len(inflows)>=5:
        if r["risk_score"]>=40:
            options["hypothesis"].append("collection")
        options["alternative"].append("settlement")
        options["check"].append("verify_receipts")
    if earlier and not seen and a!=b:
        if r["risk_score"]>=40 and len(earlier)>=3:
            options["hypothesis"].append("unusual_payment")
        options["alternative"].append("first_purchase")
        options["check"].append("verify_payee")
    if earlier:
        options["check"].append("verify_history")
    options["hypothesis"].append("insufficient")
    options["alternative"].append("ordinary")
    options["check"].append("verify_documents")
    priority=sorted(("flow","network","memory"),key=lambda k:parts.get(LABELS[k],0.),reverse=True)
    if focus in priority:
        priority.remove(focus);priority.insert(0,focus)
    elif focus in ("time","route") and steps:
        priority.remove("flow");priority.insert(0,"flow")
    options["lead"]=priority
    # Only closed sets of categories, never free input, identifiers or exact amounts.
    external={"focus":focus,"risk":bucket(r["risk_score"]),"flow":bucket(r["flow"]),
              "network":bucket(r["network"]),"memory":bucket(r["memory"]),
              "matched_share":bucket(r["after"]),"route":"multi" if len(steps)>2 else "pair" if steps else "none",
              "inbound_diversity":"many" if len(inflows)>=5 else "few",
              "history":"known" if seen else "new" if earlier else "unknown"}
    return dict(facts=facts,brief=brief,options=options,features=external,steps=steps,summary=summary,
                reasons=list(r["reasons"]),id=r["transaction_id"],risk=r["risk_score"],focus=focus)

def render(ev,choice,source="local",notice=""):
    if set(choice)!=set(ev["options"]) or any(v not in ev["options"][k] for k,v in choice.items()):
        raise Issue("invalid")
    facts=ev["facts"]
    focus=ev["focus"]
    lead=choice["lead"]
    hypothesis=HYPOTHESES[choice["hypothesis"]]
    legal=LEGAL[choice["alternative"]]
    action=ACTIONS[choice["check"]]
    first={"risk":facts["score"],"scheme":hypothesis,"legal":legal,"action":action,
           "time":ev["summary"],"route":ev["summary"],"limits":LIMIT,
           "amount":facts["amount"],"report":"Заключение по доступной выписке. "+facts["score"],
           "unknown":"Данных для ответа на этот вопрос недостаточно. Уточните вопрос о суммах, времени, причинах, связях или проверке."}
    answer=ev["brief"].get(focus,first.get(focus,facts.get(focus,facts[lead])))
    order=[lead]+[k for k in ev["options"]["lead"] if k!=lead]
    return dict(source=source,notice=notice,id=ev["id"],risk=ev["risk"],focus=focus,
                answer=answer,score=facts["score"],reasons=ev["reasons"],lead=LABELS[lead],
                facts=[facts[k] for k in order],steps=ev["steps"],summary=ev["summary"],
                hypothesis=hypothesis,alternative=legal,check=action,limits=LIMIT,decision=DISCLAIMER)

def investigate(data,index,focus,client,*,external=False,consent=False,raw=None,preferred=None):
    ev=evidence(data,index,focus,preferred)
    if not ev:
        return dict(source="local",notice=MISSING,answer=MISSING,decision=DISCLAIMER,insufficient=True)
    choices={k:v[0] for k,v in ev["options"].items()}
    next_step={"memory":"verify_history","amount":"verify_history","network":"verify_receipts",
               "flow":"verify_route","route":"verify_route","time":"verify_route"}.get(focus)
    if next_step in ev["options"]["check"]:
        choices["check"]=next_step
    note=""
    if external:
        try:
            if not consent:
                raise Issue("consent")
            if not raw or hashlib.sha256(raw).hexdigest()!=DEMO_SHA:
                raise Issue("private")
            if focus=="unknown":
                raise Issue("insufficient")
            result=client.choose(ev["features"],ev["options"])
            return render(ev,result,"gemini","Gemini выбрал, с чего начать, какую гипотезу и альтернативу рассмотреть и что проверить. Числа и текст собраны локально.")
        except Issue as exc:
            note=ERRORS[exc.code]+" Показан локальный разбор."
    return render(ev,choices,notice=note)

def probes(client,count=2,analyze=None):
    """Only built-in synthetic profiles. A valid STOP and strict schema are mandatory."""
    from analysis12 import assess
    header="transaction_id,timestamp,sender_account,receiver_account,amount\n"
    examples=[
        ("route",0,[("A","B",800),("B","C",780),("C","D",750),("D","E",720)]),
        ("network",5,[("A","G",110),("B","G",130),("C","G",150),("D","G",140),("E","G",120),("F","G",135)])]
    for focus,index,rows in examples[:count]:
        raw=header+"".join(f"EX{i},2026-01-01 10:{i*4:02d}:00,{a},{b},{v}\n" for i,(a,b,v) in enumerate(rows))
        ev=evidence((analyze or assess)(raw.encode()),index,focus)
        if not ev:
            raise Issue("insufficient")
        selected=client.choose(ev["features"],ev["options"])
        yield {"model":MODEL,"test":focus,"status":"verified","result":selected}
