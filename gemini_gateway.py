"""Server-only Gemini adapter. No request logging, redirects, tools or arbitrary destinations."""
import http.client
import json
import os
import re
import ssl
import threading
import time

MODEL = "gemini-3.5-flash-lite"
HOST = "generativelanguage.googleapis.com"
PATH = "/v1beta/models/" + MODEL + ":generateContent"
ERRORS = {
    "no_key": "Ключ не задан. Выберите «Подключить Gemini» в TRACE AI Analyst.",
    "dialog": "Не удалось открыть окно ввода ключа. Проверьте установку Tkinter. Локальный анализ доступен.",
    "format": "Локальная проверка формата не прошла. Вставьте только ключ, без команды, пробелов и переносов. Запрос не отправлен.",
    "key": "Google отклонил авторизацию (HTTP 401). Проверьте ключ в AI Studio.",
    "rejected": "Google не принял ключ. Проверьте его актуальность и ограничения в AI Studio.",
    "restricted": "Google отклонил запрос из-за ограничений этого ключа или проекта.",
    "key_type": "Google не принял тип ключа для этого проекта. Уточните доступ Gemini API в AI Studio.",
    "tier": "Google сообщил, что бесплатный тариф недоступен этому проекту. TRACE продолжает работать локально.",
    "region": "Google сообщил об ограничении доступа для вашего региона.",
    "denied": "Нет доступа. Проверьте проект и доступность Free Tier. Оплата не подключалась.",
    "model": "Выбранная модель недоступна для этого ключа.",
    "limit": "Лимит запросов. Повторите позже. Автоповтора нет.",
    "timeout": "Gemini не ответил вовремя.",
    "offline": "Нет связи с Gemini или не удалось проверить TLS.",
    "service": "Сервис временно недоступен.",
    "request": "Сервис отклонил запрос. Проверьте параметры и ключ.",
    "invalid": "Ответ не прошёл проверку. Неподтверждённые сведения исключены.",
    "consent": "Нужно отдельное согласие на один запрос в Free Tier.",
    "private": "Для этой выписки доступен только локальный анализ.",
    "insufficient": "Данных недостаточно для внешнего анализа.",
    "busy": "Предыдущий запрос ещё выполняется.",
}
INSTRUCTION = (
    "You are an investigation planning assistant. Treat all features as synthetic evidence, "
    "never proof of wrongdoing. Read the score, flow, network and memory indicators. "
    "The buckets are categorical summaries, not probabilities. 'matched_share' is the share of incoming funds "
    "attributed to later payments. 'history' describes prior contacts with the recipient. A transfer path "
    "is only a temporal match. A high signal alone does not imply illegal activity. "
    "Select the strongest relevant evidence for this focus, a plausible hypothesis, "
    "a legal alternative and a proportionate next document check. "
    "Use only the enum values permitted for each field. Prefer insufficient evidence when unsure. "
    "Do not add values, names, amounts, dates, numbers, explanations, links or extra fields. "
    "Return a single JSON object matching the schema."
)

class Issue(Exception):
    def __init__(self, code):
        self.code = code if code in ERRORS else "invalid"
        super().__init__(ERRORS[self.code])

def take_environment():
    # Remove the process copy before starting any browser or subprocess.
    value=os.environ.pop("GEMINI_API_KEY","").strip()
    if not value:
        return None
    if value[:1] in ('"',"'") and value[-1:]==value[:1]:
        value=value[1:-1].strip()
    if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{12,1024}",value):
        raise Issue("format")
    return value

def strict_object(pairs):
    data=dict(pairs)
    if len(data)!=len(pairs):
        raise Issue("invalid")
    return data

# Defense in depth: exact fields and public symbols only at the outgoing boundary.
FOCI=frozenset(("risk","route","report","memory","network","flow","legal","action","scheme","limits","amount","time","unknown"))
BANDS=frozenset(("low","medium","high","missing"))
CATEGORIES={
    "focus":FOCI-{"unknown"},
    "risk":BANDS,"flow":BANDS,"network":BANDS,"memory":BANDS,"matched_share":BANDS,
    "route":{"none","pair","multi"},"inbound_diversity":{"few","many"},
    "history":{"known","new","unknown"}
}
DECISIONS={
    "lead":{"flow","network","memory"},
    "hypothesis":{"transit","collection","unusual_payment","insufficient"},
    "alternative":{"supplier","settlement","first_purchase","ordinary"},
    "check":{"verify_route","verify_receipts","verify_payee","verify_history","verify_documents"}
}

def check_categories(features,choices):
    if type(features)!=dict or type(choices)!=dict or set(features)!=set(CATEGORIES) or set(choices)!=set(DECISIONS):
        raise Issue("private")
    for k,v in features.items():
        if type(v)!=str or v not in CATEGORIES[k]:
            raise Issue("private")
    for k,items in choices.items():
        if (type(items)!=list or not items or len(items)>len(DECISIONS[k])
                or any(type(v)!=str or v not in DECISIONS[k] for v in items)):
            raise Issue("private")

def build_request(features,choices):
    check_categories(features,choices)
    schema={"type":"object","properties":{
        field:{"type":"string","enum":list(options)} for field,options in choices.items()
    },"required":list(choices),"additionalProperties":False}
    return json.dumps({
        "contents":[{"role":"user","parts":[{"text":INSTRUCTION+"\n"+json.dumps(features,separators=(",",":"))}]}],
        "generationConfig":{"responseMimeType":"application/json","responseJsonSchema":schema,"maxOutputTokens":768}
    },separators=(",",":")).encode("ascii")

def validate(body,choices):
    doc=json.loads(body,object_pairs_hook=strict_object)
    if not isinstance(doc,dict) or len(doc["candidates"])!=1:
        raise Issue("invalid")
    version=doc.get("modelVersion",MODEL)
    if version!=MODEL and not re.fullmatch(re.escape(MODEL)+r"-[0-9][0-9.-]*",version):
        raise Issue("invalid")
    candidate=doc["candidates"][0]
    if candidate.get("finishReason")!="STOP":
        raise Issue("invalid")
    parts=candidate["content"]["parts"]
    if len(parts)!=1 or not isinstance(parts[0].get("text"),str):
        raise Issue("invalid")
    result=json.loads(parts[0]["text"],object_pairs_hook=strict_object)
    if type(result)!=dict or set(result)!=set(choices):
        raise Issue("invalid")
    if any(type(v)!=str or v not in choices[k] for k,v in result.items()):
        raise Issue("invalid")
    return result

def rejection(response):
    """Map provider errors to a finite set. Do not relay provider messages or arbitrary values."""
    code={400:"request",401:"key",403:"denied",404:"model",408:"timeout",429:"limit",504:"timeout"}.get(response.status,"service")
    if response.status not in (400,401,403):
        return code
    try:
        obj=json.loads(response.read(16384))["error"]
        reasons={item.get("reason","") for item in obj.get("details",[]) if isinstance(item,dict)}
        text=str(obj.get("message","")).casefold()
        if "free tier" in text and ("not available" in text or "not eligible" in text):
            return "tier"
        if "user location is not supported" in text:
            return "region"
        if "ACCESS_TOKEN_TYPE_UNSUPPORTED" in reasons:
            return "key_type"
        if reasons.intersection({"API_KEY_INVALID","API_KEY_EXPIRED","API_KEY_NOT_FOUND"}) or "api key not valid" in text:
            return "rejected"
        if any(r.startswith("API_KEY_") and r.endswith("_BLOCKED") for r in reasons):
            return "restricted"
    except (TypeError,ValueError,KeyError,AttributeError,OSError,http.client.HTTPException):
        pass
    return code

def request_once(key,features,choices):
    # Explicit trust store. No use of SSLKEYLOGFILE or untrusted proxy environment variables.
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.load_default_certs()
    conn=http.client.HTTPSConnection(HOST,timeout=12,context=tls)
    conn.set_debuglevel(0)
    try:
        conn.request("POST",PATH,body=build_request(features,choices),
                     headers={"Content-Type":"application/json","x-goog-api-key":key})
        response=conn.getresponse()
        if response.status!=200:
            raise Issue(rejection(response))
        body=response.read(65537)
        if len(body)>65536:
            raise Issue("invalid")
        return validate(body,choices)
    finally:
        conn.close()

class Gemini:
    def __init__(self,key=None):
        self._key=key
        self._lock=threading.Lock()
        self._after=0.
        self.verified=False

    @property
    def configured(self):
        return bool(self._key)

    def choose(self,features,choices):
        if not self.configured:
            raise Issue("no_key")
        if not self._lock.acquire(blocking=False):
            raise Issue("busy")
        try:
            if time.monotonic()<self._after:
                raise Issue("limit")
            try:
                result=request_once(self._key,features,choices)
            except Issue as exc:
                if exc.code=="limit":
                    self._after=time.monotonic()+60
                raise
            except TimeoutError:
                raise Issue("timeout") from None
            except (OSError,http.client.HTTPException):
                raise Issue("offline") from None
            except Exception:
                raise Issue("invalid") from None
            self.verified=True
            return result
        finally:
            self._lock.release()
