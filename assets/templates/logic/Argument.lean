/-! 推論鏈。以下是虛構的示範，請換成這個單元自己的內容。

每個前提的說明都以標籤開頭：
  fact｜來源與頁碼（還沒有證據的寫「待查」）
  bridge｜用什麼方法檢驗｜斷：什麼情形下不成立
結論寫成 theorem，不可以用 sorry。 -/

axiom Case : Type
axiom Announced (c : Case) : Prop    -- 政策公布在先
axiom Changed (c : Case) : Prop      -- 廠商其後改變做法
axiom Caused (c : Case) : Prop       -- 改變出於政策
axiom Independent : Case → Case → Prop
axiom Mechanism : Prop               -- 假說所說的機制存在

axiom caseA : Case
axiom caseB : Case
axiom caseC : Case

/-- fact｜公報第 1 期，頁 2 -/
axiom a_announced : Announced caseA
/-- fact｜甲公司年報，頁 10 -/
axiom a_changed : Changed caseA
/-- fact｜公報第 3 期，頁 5 -/
axiom b_announced : Announced caseB
/-- fact｜乙公司自述（當事方） -/
axiom b_changed : Changed caseB
/-- fact｜待查：兩家公司的資料是否同源 -/
axiom ab_independent : Independent caseA caseB
/-- fact｜丙公司年報，頁 4 -/
axiom c_changed : Changed caseC

/-- bridge｜過程追蹤：先後順序與文件｜斷：公布之前就已改變，或另有原因 -/
axiom B1 : ∀ c, Announced c → Changed c → Caused c
/-- bridge｜多案例比較（歸納）｜斷：兩案同源 -/
axiom B2 : ∀ a b, Independent a b → Caused a → Caused b → Mechanism

theorem H1 : Mechanism :=
  B2 _ _ ab_independent (B1 _ a_announced a_changed) (B1 _ b_announced b_changed)
