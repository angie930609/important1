# -*- coding: utf-8 -*-
"""
土城醫院（長庚）兒童心智科 — 釋出名額偵測（GitHub Actions 雲端版）
"""

import html
import json
import os
import random
import re
import sys
import time
import urllib.request

# 只想等特定醫師就填名字，例如 ["郭政佑", "楊緯聖"]；空的代表全部都通知
ONLY_DOCTORS = []

BASE_URL = "https://register.cgmh.org.tw/Department_WEEK/V/V3600F"
PAGES = [BASE_URL] + [f"{BASE_URL}?WEEK={i}" for i in range(1, 5)]
STATE_FILE = "state.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

TOKEN = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
USER_ID = os.environ.get("LINE_USER_ID", "").strip()

SLOT_RE = re.compile(
    r"(?<![0-9A-Za-z])([0-9][0-9A-Z]{4})\s*([\u4e00-\u9fff]{2,4})\s*(?:[（(]\s*([^）)]{1,30}?)\s*[）)])?"
)
DATE_RE = re.compile(r"(\d{1,2})\s*[/月]\s*(\d{1,2})")
SESSION_NAME = {"1": "上午", "2": "下午", "3": "夜診"}
BLOCKED_WORDS = ("額滿", "停診", "休診", "暫停", "截止", "超過", "開放時間", "已過", "不開放")


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-TW"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def page_to_text(raw):
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</(td|th|tr|div|p|li|a|span)>", " \n ", raw)
    text = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    return re.sub(r"[ \t\r\f\v]+", " ", text)


def parse_slots(raw):
    text = page_to_text(raw)
    dates = [(m.start(), f"{int(m.group(1))}/{int(m.group(2))}") for m in DATE_RE.finditer(text)]
    slots = []
    for m in SLOT_RE.finditer(text):
        code, doctor, status = m.group(1), m.group(2), (m.group(3) or "").strip()
        date = ""
        for pos, d in dates:
            if pos < m.start():
                date = d
            else:
                break
        slots.append({"date": date, "session": SESSION_NAME.get(code[0], ""),
                      "code": code, "doctor": doctor, "status": status})
    return slots


def key(s):
    return f'{s["date"]}|{s["code"]}|{s["doctor"]}'


def line_push(text):
    if not (TOKEN and USER_ID):
        print("（未設定 LINE，略過推播）")
        return
    data = json.dumps({"to": USER_ID, "messages": [{"type": "text", "text": text[:4900]}]}).encode()
    req = urllib.request.Request(
        "https://api.line.me/v2/bot/message/push", data=data, method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {TOKEN}"})
    urllib.request.urlopen(req, timeout=20).read()
    print("已送出 LINE 推播")


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"alerted": [], "fail_count": 0, "fail_alerted": False}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1, sort_keys=True)


def main():
    if "--test" in sys.argv:
        line_push("✅ 測試成功：土城醫院兒童心智科名額偵測已連上你的 LINE")
        return

    state = load_state()
    slots, seen = [], set()
    for url in PAGES:
        try:
            for s in parse_slots(fetch(url)):
                if key(s) not in seen:
                    seen.add(key(s))
                    slots.append(s)
        except Exception as e:
            print(f"讀取失敗：{url} → {e}")
        time.sleep(random.uniform(1, 2.5))

    if not slots:
        state["fail_count"] = state.get("fail_count", 0) + 1
        print(f"沒讀到任何門診資料（連續第 {state['fail_count']} 次）")
        if state["fail_count"] >= 6 and not state.get("fail_alerted"):
            line_push("⚠️ 兒童心智科偵測程式已連續多次讀不到長庚門診表（可能網站改版或擋海外連線），"
                      "目前偵測可能失效，請自行上網確認。")
            state["fail_alerted"] = True
        save_state(state)
        return

    state["fail_count"], state["fail_alerted"] = 0, False
    open_slots = [s for s in slots
                  if not any(w in s["status"] for w in BLOCKED_WORDS)
                  and (not ONLY_DOCTORS or s["doctor"] in ONLY_DOCTORS)]
    print(f"共 {len(slots)} 診，可掛 {len(open_slots)} 診")
    for s in slots:
        print(f'  {s["date"]:>5} {s["session"]} {s["doctor"]}（{s["code"]}）{s["status"] or "可掛號"}')

    alerted = set(state.get("alerted", []))
    new = [s for s in open_slots if key(s) not in alerted]
    if new:
        lines = [f'・{s["date"]} {s["session"]} {s["doctor"]}醫師' for s in new]
        line_push("🔔 土城醫院 兒童心智科有名額了！\n" + "\n".join(lines) +
                  f"\n\n快去掛號 👉 {BASE_URL}\n（或用長庚 e指通 APP）")
    state["alerted"] = sorted(key(s) for s in open_slots)
    save_state(state)


if __name__ == "__main__":
    main()
