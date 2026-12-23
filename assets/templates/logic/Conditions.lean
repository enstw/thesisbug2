/-! 把每項假說的支持與推翻條件寫成是非題，窮舉所有情形。
以下是虛構的示範，請照稿件的字面改寫，不要順手補上稿件沒寫的條件。 -/

structure Verdict where
  support : Bool
  refute  : Bool

def cases : Nat → List (List Bool)
  | 0 => [[]]
  | n + 1 => (cases n).flatMap fun r => [false :: r, true :: r]

def report (name : String) (vars : List String) (f : List Bool → Verdict) : IO Unit := do
  let all := cases vars.length
  let row (w : List Bool) :=
    "、".intercalate ((vars.zip w).map fun (v, b) => (if b then "✓" else "✗") ++ v)
  let both := all.filter fun w => (f w).support && (f w).refute
  let neither := all.filter fun w => !(f w).support && !(f w).refute
  IO.println s!"{name}：{all.length} 種情形；同時支持又推翻 {both.length}；兩者皆非 {neither.length}"
  for w in both.take 3 do IO.println s!"  同時成立，例：{row w}"
  for w in neither.take 3 do IO.println s!"  兩者皆非，例：{row w}"

#eval report "H1" ["甲案成立", "乙案成立", "有廠商未受政策影響卻同樣改變"] fun
  | [a, b, r] => ⟨a && b, r⟩
  | _ => ⟨false, false⟩
