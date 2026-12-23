---
name: logic-check
description: Checks the argument structure of a paper or thesis with Lean 4 through ./fw logic-check - what each conclusion rests on, steps the premises do not support, and support/refutation conditions that overlap or leave cases undecided. Use when hypotheses, their conditions or a conclusion are written or changed, or when the author asks 推論是否嚴謹 / 有沒有跳步 / 假說條件有沒有漏洞. An internal tool for the agent; the manuscript does not mention Lean. Optional, needs Lean installed.
---

# logic-check — 用 Lean 檢查推論結構

## Lean 的角色

Lean 是給 AI 用的內部驗證工具。社會科學的推論和數學一樣是一條鏈，差別在
鏈上的 **bridge**（從證據跨到主張的那一步）不是由數學推導擔保，而是由
社會科學的方法論擔保：過程追蹤、多案例比較、內容分析、統計推論。因此分工是：

| 誰 | 負責什麼 |
| :--- | :--- |
| Lean | 前提推不推得出結論；結論用到哪些前提；條件有沒有衝突或漏掉的情形 |
| 方法論與文獻 | 每一個 bridge 站不站得住 |
| 引用稽核（`source-kit`） | 每一個 fact 有沒有來源支持 |
| 作者 | 假說、條件與判定要怎麼改 |

用 Lean 而不讓模型自己讀過就算，是因為模型寫的推論由同一個模型檢查，會漏掉同一個
跳步；Lean 不接受沒有寫出來的前提。

Lean **不檢查**三件事，回報時要講清楚，因為「檢查通過」很容易被讀成「論點成立」：

- 前提是否為真。假的前提照樣推得出結論。
- 中文譯成 Lean 有沒有走樣。
- 證據有多強。bridge 可能被日後的證據推翻，強弱也不同，Lean 只看有或沒有；
  一條鏈的強度不會超過其中最弱的 bridge。

**稿件、附錄與簡報不提 Lean，也不寫「經 Lean 證明」**，因為讀者會以為經驗結論
得到了數學證明。發現的問題改成一般的學術文字寫進稿件：補上缺的前提、寫明判定條件、
標出哪一步是作者的推論。課程或期刊要求揭露 AI 協助時照常揭露。

## 什麼時候用

- 假說、支持與推翻的條件寫定或修改之後，資料蒐集或檢驗之前。
- 結論章寫完，要核對每個主張用到哪些前提。
- 審稿意見指出跳步，或作者問推論嚴不嚴謹。

敘述性的報告、導讀與沒有假說的作業不需要。條件還在變動時先不要寫，因為每改一次
就要重譯一次。沒有安裝 Lean 時指令回報「沒有檢查」與安裝方法（約 3.3 GB），其他工作
不受影響；要不要安裝由作者決定。

## 步驟

1. `./fw logic-check <unit> --init` 在 `<unit>/logic/` 放一份可以執行的虛構示範，
   把內容換成這個單元的。
1. **`Argument.lean`：推論鏈。** 每個前提是一條 `axiom`，說明以標籤開頭：
   - `fact｜來源與頁碼`。當事方的自述照實註明；還沒有證據的寫「待查」。
   - `bridge｜檢驗的方法｜斷：不成立的情形`。每個 bridge 有自己的目標、方法與失敗
     條件，才能一個一個檢驗；寫不出失敗條件的 bridge，稿件裡通常也沒有交代。
   - 結論是 `theorem`，不用 `sorry`。
1. **`Conditions.lean`：支持與推翻的條件。** 照稿件的字面譯成是非題並窮舉。不要順手
   補上稿件沒寫的條件，因為要找的正是字面的漏洞。
1. **`Rejected*.lean`：應該被擋下的跳步。** 至少寫一個稿件明確排除的案例，確認前提
   沒有寫得太寬、什麼都推得出來。
1. `./fw logic-check <unit>`。
1. **核對譯文。** 請沒看過稿件的隔離讀者把 Lean 譯回中文，再與稿件逐句比對；沒有隔離的
   讀者時，把對照列給作者看，並說明還沒有獨立核對。
1. 用白話向作者回報，不貼 Lean 程式碼：哪個結論少了哪個前提、哪兩個條件會同時成立、
   哪種情形沒有判定。每項附建議的改法，**由作者決定**；同意後以 `safe-edit` 改稿，
   決定記進 `DECISIONS.md`。
1. 稿件的假說、條件或結論再改時，同一次修改也更新 `logic/`，否則檢查的是舊論點。

## 怎麼讀結果

- **同時支持又推翻**：稿件要寫明以哪一個為準。
- **兩者皆非**：稿件要寫明怎麼判定，例如部分支持或未定。這種情形很常見，不一定是錯。
- **待查的前提**：結論目前靠它撐著，列入待辦或研究限制。
- **同一個前提出現在多個 bridge 之下**：可以分開檢驗，不等於彼此獨立；該前提一倒，
  幾個結論一起倒。
- **沒有結論用到的前提**：可能是多餘的材料，也可能是漏寫了一步。

## 不做的事

篇章的銜接（**flow-check**）、引用支不支持主張（**source-kit**、**cite-check**）、
論點有沒有說服力（**gpt-review**）。
