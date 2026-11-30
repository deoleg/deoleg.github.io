#!/usr/bin/env python3
"""Забирает домашние задания и оценки детей из «Agenda electronică» (agenda.sime.md)
и сохраняет их зашифрованными в kids/data.json для страницы /kids/.

    AGENDA_USER=… AGENDA_PASS=… KIDS_TOKEN=… python3 scripts/kids_fetch.py

Запускается каждый час из .github/workflows/kids-homework.yml. Берёт со страницы дневника
только задания и оценки — адрес, телефон и даты рождения, которые там тоже есть, не трогает.
Файл перезаписывается, только если задания или оценки изменились, иначе коммита не будет.
"""
import base64, hashlib, hmac, html, http.cookiejar, json, os, re, sys
import urllib.parse, urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

BASE = "https://agenda.sime.md"
OUT = Path(__file__).resolve().parent.parent / "kids" / "data.json"
ITER = 310_000
KEEP_DAYS = 45      # сколько дней хранить прошлые задания
KEEP_GRADES = 80
NAMES = {"LEV": ("lev", "Лев"), "ARINA": ("arina", "Арина")}


# ── Шифрование (тот же формат, что расшифровывает страница через WebCrypto) ──

def _key(token: str, salt: bytes) -> bytes:
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(token.encode())


def encrypt(obj, token: str) -> dict:
    salt, iv = os.urandom(16), os.urandom(12)
    ct = AESGCM(_key(token, salt)).encrypt(iv, json.dumps(obj, ensure_ascii=False).encode(), None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "iter": ITER, "salt": b(salt), "iv": b(iv), "ct": b(ct)}


def decrypt(enc: dict, token: str):
    u = base64.b64decode
    return json.loads(AESGCM(_key(token, u(enc["salt"]))).decrypt(u(enc["iv"]), u(enc["ct"]), None))


def mac(obj, token: str) -> str:
    """Отпечаток содержимого без времени проверки: по нему видно, изменилось ли что-то."""
    body = json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()
    return hmac.new(token.encode(), body, hashlib.sha256).hexdigest()


# ── Дневник ──

class Agenda:
    def __init__(self):
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.op.addheaders = [("User-Agent", "Mozilla/5.0 (kids-homework)")]

    def get(self, path: str, data: dict = None) -> str:
        body = urllib.parse.urlencode(data).encode() if data else None
        with self.op.open(BASE + path, body, timeout=60) as r:
            return r.read().decode("utf-8")

    def login(self, user: str, password: str) -> str:
        """Вход родителя (P101_USER_TYPE=1). Возвращает главную страницу дневника."""
        public = html.unescape(self.get("/ords/f?p=main"))
        dialogs = [l.encode().decode("unicode_escape") for l in re.findall(r"apex\.theme42\.dialog\('(.*?)'", public)]
        page = self.get(next(d for d in dialogs if "p101_user_type=1" in d))

        val = lambda id_: html.unescape(re.search(r'value="([^"]*)"', re.search(r'<input[^>]*id="%s"[^>]*>' % id_, page).group(0)).group(1))
        ck = lambda n: html.unescape(re.search(r'data-for="%s" value="([^"]*)"' % n, page).group(1))
        items = [
            {"n": "P101_USER_TYPE", "v": val("P101_USER_TYPE"), "ck": ck("P101_USER_TYPE")},
            {"n": "P101_USER_TYPE_NAME", "v": val("P101_USER_TYPE_NAME"), "ck": ck("P101_USER_TYPE_NAME")},
            {"n": "P101_USERNAME", "v": user},
            {"n": "P101_PASSWORD", "v": password},
        ]
        p_json = {"pageItems": {"itemsToSubmit": items, "protected": val("pPageItemsProtected"),
                                "rowVersion": "", "formRegionChecksums": []}, "salt": val("pSalt")}
        action = html.unescape(re.search(r'<form[^>]*action="([^"]*)"', page).group(1))
        resp = self.get("/ords/" + action, {
            "p_flow_id": val("pFlowId"), "p_flow_step_id": val("pFlowStepId"), "p_instance": val("pInstance"),
            "p_page_submission_id": val("pPageSubmissionId"), "p_request": "LOGIN",
            "p_reload_on_submit": val("pReloadOnSubmit"), "p_json": json.dumps(p_json),
        })
        try:
            redirect = json.loads(resp)["redirectURL"]
        except (ValueError, KeyError):
            sys.exit("Вход не удался: дневник не вернул адрес перехода (неверный логин или пароль?)")
        target = re.search(r'atob\("([^"]+)"\)', redirect)
        if not target:
            sys.exit("Вход не удался: неожиданный ответ дневника")
        return self.get(base64.b64decode(target.group(1).replace("\\/", "/")).decode())


def item(page: str, name: str) -> str:
    m = re.search(r'<input[^>]*id="%s"[^>]*>' % name, page)
    v = m and re.search(r'value="([^"]*)"', m.group(0))
    return html.unescape(v.group(1)) if v else ""


def text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def iso(d: str) -> str:
    return datetime.strptime(d.strip(), "%d.%m.%Y").date().isoformat()


def parse_child(page: str) -> dict:
    homework = {}
    hw = item(page, "P1_HOMEWORK")
    # <b>01.12.2026</b><li><span>Предмет:</span> <span>Задание</span></li>…
    for m in re.finditer(r"<b>\s*(\d{2}\.\d{2}\.\d{4})\s*</b>(.*?)(?=<b>\s*\d{2}\.\d{2}\.\d{4}|$)", hw, re.S):
        tasks = []
        for li in re.findall(r"<li>(.*?)</li>", m.group(2), re.S):
            spans = [text(s) for s in re.findall(r"<span[^>]*>(.*?)</span>", li, re.S)]
            if len(spans) >= 2:
                tasks.append({"subject": spans[0].rstrip(":").strip(), "task": " ".join(spans[1:])})
            elif text(li):
                tasks.append({"subject": "", "task": text(li)})
        homework[iso(m.group(1))] = tasks

    grades = []
    for li in re.findall(r"<li>(.*?)</li>", item(page, "P1_LAST_3_EVAL_LIST"), re.S):
        get = lambda cls: text((re.search(r'class="%s"[^>]*>(.*?)</span>' % cls, li, re.S) or [None, ""])[1])
        if get("eval-date"):
            grades.append({"date": iso(get("eval-date")), "subject": get("eval-discipline").rstrip(":").strip(),
                           "grade": get("grade")})
    return {"class": item(page, "P1_CLASS_NAME").strip(), "homework": homework, "grades": grades}


def children(main: str) -> list:
    """[(ключ, имя, страница ребёнка)] — первая страница после входа уже открыта на одном из детей."""
    out = {}
    for href, full in re.findall(r'<a href="([^"]*user_eleve_id=[^"]*)"[^>]*>\s*([^<]+?)\s*</a>', main):
        key = full.split()[-1].upper()
        if key in NAMES:
            out[key] = html.unescape(href)
    return out


def merge(old: dict, new: dict) -> dict:
    cutoff = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
    hw = {d: t for d, t in (old.get("homework") or {}).items() if d >= cutoff}
    hw.update(new["homework"])          # задание на тот же день мог поправить учитель — берём свежее
    seen = {(g["date"], g["subject"], g["grade"]) for g in new["grades"]}
    grades = new["grades"] + [g for g in old.get("grades", []) if (g["date"], g["subject"], g["grade"]) not in seen]
    grades.sort(key=lambda g: g["date"], reverse=True)
    return {**new, "homework": dict(sorted(hw.items())), "grades": grades[:KEEP_GRADES]}


def main():
    token = os.environ["KIDS_TOKEN"]
    ag = Agenda()
    first = ag.login(os.environ["AGENDA_USER"], os.environ["AGENDA_PASS"])

    old = {}
    if OUT.exists():
        try:
            old = decrypt(json.loads(OUT.read_text(encoding="utf-8")), token)
        except Exception:
            print("Старый kids/data.json не расшифровался этим токеном — начинаю историю заново")

    kids = {}
    for key, href in children(first).items():
        slug, name = NAMES[key]
        page = ag.get(href)
        kids[slug] = {"name": name, **merge(old.get("kids", {}).get(slug, {}), parse_child(page))}
    if not kids:
        sys.exit("Не нашёл детей на странице дневника — разметка сайта изменилась?")

    content = {"kids": kids}
    if old.get("kids") is not None and mac({"kids": old["kids"]}, token) == mac(content, token):
        print("Заданий и оценок не прибавилось — файл не меняю")
        return
    content["updated"] = datetime.now(timezone.utc).isoformat(timespec="minutes")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(encrypt(content, token)) + "\n", encoding="utf-8")
    print("Обновлено:", {k: (v["class"], len(v["homework"]), len(v["grades"])) for k, v in kids.items()})


if __name__ == "__main__":
    main()
