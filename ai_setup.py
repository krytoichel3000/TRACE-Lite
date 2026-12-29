"""Local masked input and optional connection checks. Never pass secrets to the browser or command line."""
import getpass
import json
import os
import sys
import warnings
from pathlib import Path
from datetime import datetime,timezone
from gemini_gateway import Gemini,Issue,ERRORS,MODEL,take_environment
from ai_analyst import probes

def record(result):
    # Explicit diagnostic mode only. Store enum choices from artificial fixtures, never raw responses.
    target=Path(__file__).resolve().parent/".trace-private"
    try:
        target.mkdir(exist_ok=True)
        (target/"connection.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),"utf8")
    except OSError:
        print("Не удалось записать результат проверки.")

def private_prompt():
    """Windows-only local password control. No browser, subprocess or disk storage."""
    try:
        import tkinter as tk
        from tkinter import ttk
        root=tk.Tk()
    except Exception:
        return None
    answer=[]
    try:
        root.title("TRACE AI Analyst   ·   Google AI Studio")
        root.resizable(False,False)
        root.option_add("*Font",("Segoe UI",10))
        body=ttk.Frame(root,padding=22)
        body.pack(fill="both",expand=True)
        ttk.Label(body,text="Проверка Gemini",font=("Segoe UI",16,"bold")).pack(anchor="w")
        ttk.Label(body,text=MODEL+"    /    Default Gemini Project    /    Free Tier",
                  foreground="#006759").pack(anchor="w",pady=(3,14))
        ttk.Label(body,text="Вставьте только ключ Google AI Studio. Символы будут скрыты.\nКлюч хранится в памяти до закрытия TRACE.",justify="left").pack(anchor="w")
        field=ttk.Entry(body,width=51,show="●",exportselection=False,font=("Segoe UI",12))
        field.pack(fill="x",pady=(10,4))
        ttk.Label(body,text="Для вставки используйте Ctrl+V или Shift+Insert.",foreground="#415967").pack(anchor="w")
        ttk.Label(body,text="Google получит два искусственных примера без данных выписки.\nНа бесплатном тарифе Google может использовать запросы\nдля улучшения продуктов.",justify="left").pack(anchor="w",pady=(15,10))
        allowed=tk.BooleanVar(value=False)
        ttk.Checkbutton(body,text="Я проверил Free Tier без оплаты и разрешаю эти два запроса.",
                        variable=allowed).pack(anchor="w")
        hint=ttk.Label(body,text="",foreground="#992d2d")
        hint.pack(anchor="w",pady=(7,3))
        buttons=ttk.Frame(body)
        buttons.pack(fill="x")
        def finish(*args):
            if not allowed.get():
                hint.configure(text="Для проверки нужно разрешение. Можно продолжить локально.")
                return
            value=field.get().strip()
            if not value:
                hint.configure(text="Поле пустое. Вставьте ключ или выберите локальный режим.")
                return
            try:
                os.environ["GEMINI_API_KEY"]=value
                checked=take_environment()
            except (Issue,ValueError):
                field.delete(0,"end")
                hint.configure(text="Формат не распознан. Вставьте только ключ из AI Studio.")
                return
            finally:
                os.environ.pop("GEMINI_API_KEY",None)
            if checked:
                answer.append(checked)
                field.delete(0,"end");root.quit()
        ttk.Button(buttons,text="Только локально",command=root.quit).pack(side="left")
        ttk.Button(buttons,text="Проверить Gemini",command=finish).pack(side="right")
        root.bind("<Return>",finish);root.bind("<Escape>",lambda e:root.quit())
        root.protocol("WM_DELETE_WINDOW",root.quit)
        root.update_idletasks()
        left=max(0,(root.winfo_screenwidth()-root.winfo_reqwidth())//2)
        top=max(0,(root.winfo_screenheight()-root.winfo_reqheight())//2)
        root.geometry(f"+{left}+{top}");root.lift()
        field.focus_set();root.mainloop()
    finally:
        root.destroy()
    return answer[0] if answer else ""

def setup(interactive=False,diagnostic=False):
    os.environ.pop("GOOGLE_API_KEY",None)
    proof={"model":MODEL,"time":datetime.now(timezone.utc).isoformat(),"checks":[],"status":"local"}
    client=Gemini()
    def state(status):
        proof["status"]=status
        proof["updated"]=datetime.now(timezone.utc).isoformat()
        if diagnostic:
            record(proof)
    try:
        value=take_environment()
        client=Gemini(value)
        if not interactive or not sys.stdin.isatty() or not sys.stdout.isatty():
            return client
        print("\nTRACE AI Analyst   /   Google AI Studio   /   "+MODEL)
        print("Работа с выписками начинается локально. Внешний анализ выключен.")
        print("Убедитесь, что ключ относится к Default Gemini Project на Free Tier без оплаты.")
        print("TRACE не может проверить тариф по ключу и не подключает оплату.")
        print("После согласия в Google уйдут только два искусственных набора признаков.")
        print("Google может использовать содержимое бесплатных запросов для улучшения продуктов.")
        state("waiting")
        if not value:
            value=private_prompt() if os.name=="nt" else None
            if value is None:
                if sys.stdin is not sys.__stdin__:
                    state("skipped")
                    return client
                with warnings.catch_warnings():
                    warnings.simplefilter("error",getpass.GetPassWarning)
                    value=getpass.getpass("Вставьте ключ для скрытого ввода и проверки на Free Tier, либо Enter для пропуска > ").strip()
                os.environ["GEMINI_API_KEY"]=value
                value=take_environment()
            if not value:
                state("skipped")
                return client
            client=Gemini(value)
        else:
            # Never read an echoed line here, even when the key was already provided.
            with warnings.catch_warnings():
                warnings.simplefilter("error",getpass.GetPassWarning)
                choice=getpass.getpass("Ключ уже задан. Подтвердите Free Tier и разрешите проверку, введя 1 и Enter > ")
            if choice.strip()!="1":
                state("skipped")
                return client
        state("checking")
        print("Проверяем два синтетических примера через Gemini…",flush=True)
        for result in probes(client):
            proof["checks"].append(result)
            state("verified" if len(proof["checks"])==2 else "partial")
            print("Ответ получен и проверен — "+result["test"],flush=True)
    except (KeyboardInterrupt,EOFError,getpass.GetPassWarning):
        state("skipped")
        print("\nВвод прерван. TRACE продолжит работу локально.")
    except Issue as exc:
        state(exc.code)
        print(ERRORS[exc.code])
    except Exception:
        state("invalid")
        print("Проверка не завершена. Доступен локальный режим.")
    finally:
        os.environ.pop("GEMINI_API_KEY",None)
    return client
