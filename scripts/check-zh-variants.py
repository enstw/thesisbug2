#!/usr/bin/env python3
# /// script
# requires-python = ">=3.9"
# dependencies = ["opencc-python-reimplemented"]
# ///
# -*- coding: utf-8 -*-
"""check-zh-variants — 簡繁與異體碼位的源頭檢查。

掃描 unit 目錄下作者寫的檔案，在「源頭」抓出兩類碼位問題，而不是事後從 PDF
文字層倒推：

  1. 異體／相容碼位（無條件檢查，零依賴）：視覺上與臺灣標準字形難以分辨、
     但碼位不同的字——内(≠內)、爲(≠為)、録(≠錄)、値(≠值)、硏(≠研)、
     緖(≠緒)……以及 Unicode 相容表意文字區（U+F900–FAFF、U+2F800–2FA1F）。
     這批字清單來自 ENSFont cmap 別名分析（2026-07-10）：字型會把它們畫成
     繁體字形，所以肉眼與 PDF 都看不出來，只有掃源碼位能抓到。
  2. 簡體字（可選，需 opencc）：逐字以 s2t 轉換比對，轉換後不同者即簡體
     專用字。經 `./fw check-zh-variants` 執行時由 uv 依檔頭宣告自動備妥 opencc；
     直接以 python3 執行而無 opencc 時，略過此層並提示。

範圍：<unit>/chapters/*.qmd、<unit>/*.qmd 與它們 include 進來的檔案，以及單元裡
其他的 .md（notes/ 的摘要與備援知識、points.md、storyboard.md、講義），因為 Model 與
投影片會取用這些內容，簡體字從哪一份進來都會一路傳到成品。不檢查：refs/ 逐字轉錄
（保留來源原文）、gpt-review/（外部模型報告照原樣保存）、PROGRESS.md、
DECISIONS.md、CHANGELOG.md（工作紀錄得引用原文）。

引文預設不豁免，但直接引用簡體原文（如中國官方文件的原句）時，用
`<!-- zh-src -->…<!-- /zh-src -->` 只包住引文本身：引號裡的字是證據，轉成繁體
等於改了被引的話。標記只跳過兩個標記之間的字，同一行其他文字照常檢查，
所以不會像整行豁免那樣放過段落裡混進來的簡體字；標記須在同一行內成對，
未閉合的開標記本身算一個問題，以免一個漏打的閉標記吞掉整行。

Exit code：發現未列白名單的問題碼位時為 1，否則 0。
"""
import sys
import re
from pathlib import Path as _P

sys.path.insert(0, str(_P(__file__).resolve().parent))
from _paths import prose_files, resolve_unit, usage_on_help  # noqa: E402
import unicodedata
from pathlib import Path

# 臺灣慣用而 s2t 會誤報的字。岳／余／温 常見於人名正字（著錄即作此形），
# 轉換後反而改錯人名，故列入白名單。占／划／征／峰／床／雇／采／咸／吃 是臺灣
# 標準字（占領、划算、征服、山峰、床位、雇主、風采、咸豐、吃飯），s2t 卻一律
# 轉成佔、劃、徵、峯、牀、僱、採、鹹、喫；范 是姓氏與譯名（范斯）；叁 是臺灣
# 論文的章節編號（壹、貳、叁）。這幾個字在筆記與講稿裡出現得多，不列入就會
# 淹沒真正的簡體字。
WHITELIST = set("台群准托游淀秘后里干岳余温占划征峰床雇采咸吃范叁")

# 行內豁免標記：該行刻意示範或討論簡體字形（如 ch4 引用體例補記
# 「采取强制措施」→「採取強制措施」的轉換範例）時，行尾加此註解
PRAGMA = "<!-- zh-source-ok -->"

# 行內引文豁免標記（見檔頭說明）：只跳過成對標記之間的字
SPAN_OPEN, SPAN_CLOSE = "<!-- zh-src -->", "<!-- /zh-src -->"
SPAN_RE = re.compile(re.escape(SPAN_OPEN) + r".*?" + re.escape(SPAN_CLOSE))


def strip_spans(line):
    """Remove exempt quote spans; return (remaining text, has_unclosed_open)."""
    rest = SPAN_RE.sub("", line)
    return rest, SPAN_OPEN in rest

# 異體／變體碼位 → 臺灣標準字（源自 ENSFont cmap 別名分析）
VARIANTS = {
    "内": "內", "爲": "為", "録": "錄", "値": "值", "硏": "研", "緖": "緒",
    "黄": "黃", "産": "產", "説": "說", "户": "戶", "戸": "戶", "温": "溫",
    "眞": "真", "吿": "告", "宫": "宮", "吕": "呂", "奥": "奧", "靑": "青",
    "兑": "兌", "册": "冊", "删": "刪", "别": "別", "匀": "勻", "卽": "即",
    "呑": "吞", "吴": "吳", "悦": "悅", "愼": "慎", "絶": "絕", "緑": "綠",
    "脱": "脫", "虚": "虛", "閲": "閱", "飮": "飲", "郷": "鄉", "鄕": "鄉",
    "带": "帶", "帯": "帶", "录": "錄", "彦": "彥", "禿": "禿", "税": "稅",
    "粤": "粵", "丢": "丟", "偸": "偷", "僞": "偽", "尙": "尚", "峰": "峰",
    "廐": "廄", "廏": "廄", "曁": "暨", "汚": "污", "涙": "淚", "煙": "煙",
    "眾": "眾", "衞": "衛", "鋭": "銳", "頼": "賴", "顔": "顏", "髙": "高",
}
VARIANTS = {k: v for k, v in VARIANTS.items() if k != v}


def compat_block(ch):
    cp = ord(ch)
    return 0xF900 <= cp <= 0xFAFF or 0x2F800 <= cp <= 0x2FA1F


def load_s2t():
    try:
        from opencc import OpenCC
        return OpenCC("s2t")
    except Exception:
        return None


def scan(root):
    files = prose_files(Path(root))
    cc = load_s2t()
    problems = []
    for f in files:
        text = f.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            if PRAGMA in line:
                continue
            line, unclosed = strip_spans(line)
            if unclosed:
                problems.append((f, lineno, "<", f"未閉合的 {SPAN_OPEN}（同一行內須有 {SPAN_CLOSE}）"))
                line = line.split(SPAN_OPEN, 1)[0]
            for ch in line:
                if ch in WHITELIST:
                    continue
                if ch in VARIANTS:
                    problems.append((f, lineno, ch, f"異體碼位 U+{ord(ch):04X}，臺灣標準作「{VARIANTS[ch]}」"))
                elif compat_block(ch):
                    name = unicodedata.name(ch, "?")
                    norm = unicodedata.normalize("NFC", unicodedata.normalize("NFKD", ch))
                    problems.append((f, lineno, ch, f"相容表意文字 U+{ord(ch):04X}（{name}），應作「{norm}」"))
                elif cc and "一" <= ch <= "鿿":
                    t = cc.convert(ch)
                    if t != ch and len(t) == 1:
                        problems.append((f, lineno, ch, f"疑似簡體 U+{ord(ch):04X}（s2t →「{t}」）"))
    return problems, cc is not None


def main():
    usage_on_help(__doc__)
    root = resolve_unit(sys.argv[1] if len(sys.argv) > 1 else None)
    problems, full = scan(root)
    if not full:
        print("[i] 未安裝 opencc — 僅執行異體／相容碼位檢查。完整簡體檢查請用：")
        print("    ./fw check-zh-variants <unit>   （由 uv 依檔頭宣告備妥 opencc）")
    if problems:
        for f, lineno, ch, msg in problems:
            print(f"{f}:{lineno}: 「{ch}」 {msg}")
        print(f"\nFAIL — {len(problems)} 處問題碼位")
        sys.exit(1)
    tier = "簡體＋異體＋相容碼位" if full else "異體＋相容碼位"
    print(f"OK — 源頭碼位檢查通過（{tier}）")


if __name__ == "__main__":
    main()
